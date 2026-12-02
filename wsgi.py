import json
import time
import xml.etree.ElementTree as ET
from urllib.parse import urlparse
from flask import jsonify, request
from app import app, lock, wake, db, text

last_manual = [0.0]
MAX_IMPORT = 300

@app.post('/api/refresh')
def public_refresh():
    if lock.locked():
        return jsonify(ok=True, refreshing=True)
    left = 60 - (time.time() - last_manual[0])
    if left > 0:
        return jsonify(ok=True, refreshing=False, wait=int(left) + 1)
    last_manual[0] = time.time()
    wake.set()
    return jsonify(ok=True, refreshing=True)

def pick(d, *keys):
    for k in keys:
        v = d.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ''

def from_json(raw):
    data = json.loads(raw)
    out = []
    def add(item, cat=''):
        if isinstance(item, str):
            out.append(('', item, cat))
        elif isinstance(item, dict):
            out.append((pick(item, 'name', 'title', 'text'), pick(item, 'url', 'xmlUrl', 'feed', 'link'), pick(item, 'category', 'kategorie', 'group') or cat))
    if isinstance(data, list):
        for i in data:
            add(i)
    elif isinstance(data, dict):
        lst = next((data[k] for k in ('feeds', 'sources', 'items') if isinstance(data.get(k), list)), None)
        if lst is not None:
            for i in lst:
                add(i)
        else:
            for cat, items in data.items():
                if isinstance(items, list):
                    for i in items:
                        add(i, str(cat))
    return out

def local(tag):
    return str(tag).rsplit('}', 1)[-1].lower()

def from_xml(raw):
    up = raw.upper()
    if '<!DOCTYPE' in up or '<!ENTITY' in up:
        raise ValueError('DOCTYPE/ENTITY im XML nicht erlaubt')
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError('XML ungültig: ' + str(exc))
    out = []
    def walk(el, cat):
        tag = local(el.tag)
        attrs = {k.lower(): v for k, v in el.attrib.items()}
        sub = cat
        if tag == 'outline' and attrs.get('xmlurl'):
            out.append((attrs.get('title') or attrs.get('text') or '', attrs['xmlurl'], cat))
        elif tag in ('feed', 'source') and any(local(c.tag) in ('url', 'xmlurl') for c in el):
            kids = {local(c.tag): (c.text or '').strip() for c in el}
            out.append((kids.get('name') or kids.get('title') or '', kids.get('url') or kids.get('xmlurl') or '', kids.get('category') or cat))
            return
        elif tag == 'outline':
            sub = attrs.get('title') or attrs.get('text') or cat
        for c in el:
            walk(c, sub)
    walk(root, '')
    return out

def valid_url(url):
    try:
        p = urlparse(url)
        return len(url) <= 500 and p.scheme in ('http', 'https') and bool(p.hostname) and not p.username and not p.password and p.port in (None, 80, 443)
    except ValueError:
        return False

@app.post('/api/admin/feeds/import')
def import_feeds():
    request.max_content_length = 1048576
    d = request.get_json(silent=True) or {}
    raw = str(d.get('content', '')).lstrip('\ufeff').strip()
    if not raw:
        raise ValueError('Kein Inhalt zum Importieren')
    default = text(d.get('category', ''))[:50] or 'Nachrichten'
    try:
        rows = from_xml(raw) if raw.startswith('<') else from_json(raw)
    except RecursionError:
        raise ValueError('Struktur zu tief verschachtelt')
    if not rows:
        raise ValueError('Keine Feeds gefunden (erwartet: JSON-Liste oder "feeds"-Objekt bzw. OPML/XML mit xmlUrl)')
    if len(rows) > MAX_IMPORT:
        raise ValueError('Zu viele Einträge (max. %d pro Import)' % MAX_IMPORT)
    added = dup = 0
    invalid = []
    seen = set()
    with db() as c:
        for name, url, cat in rows:
            url = str(url or '').strip()
            if not valid_url(url):
                invalid.append(url[:80] or '(leer)')
                continue
            if url in seen:
                dup += 1
                continue
            seen.add(url)
            name = text(name)[:100] or urlparse(url).hostname
            cat = text(cat)[:50] or default
            cur = c.execute('INSERT OR IGNORE INTO feeds(name,url,category) VALUES(?,?,?)', (name, url, cat))
            if cur.rowcount:
                added += 1
            else:
                dup += 1
    if added:
        wake.set()
    return jsonify(ok=True, added=added, duplicates=dup, invalid_count=len(invalid), invalid=invalid[:5])
