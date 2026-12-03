import json
import re
import time
import xml.etree.ElementTree as ET
from urllib.parse import urlparse, urlsplit, parse_qsl, urlencode
from flask import jsonify, request
from app import app, lock, wake, db, text

last_manual = [0.0]
MAX_IMPORT = 300
MAX_PROFILES = 500
CODE_RE = re.compile(r'^[A-Za-z0-9_-]{8,40}$')
ALLOWED = {
    'theme': {'auto', 'hell', 'dunkel', 'schwarz', 'sepia', 'nord', 'solarized', 'ozean', 'wald', 'rose', 'kontrast', 'aurora', 'neon', 'mocha', 'sunset', 'glas'},
    'font': {'system', 'serif', 'mono', 'rund'},
    'size': {'s', 'm', 'l', 'xl'},
    'layout': {'standard', 'kompakt', 'text'},
    'radius': {'rund', 'eckig'},
    'readmode': {'grau', 'aus'},
    'view': {'grid', 'liste', 'kompakt', 'text'},
    'cols': {'auto', '1', '2', '3', '4'},
}

with db() as _c:
    _c.execute('CREATE TABLE IF NOT EXISTS prefs(code TEXT PRIMARY KEY, data TEXT NOT NULL, updated REAL)')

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

@app.route('/api/prefs/<code>', methods=['GET', 'PUT'])
def prefs(code):
    if not CODE_RE.match(code):
        raise ValueError('Ungültiger Profil-Code (8-40 Zeichen: A-Z a-z 0-9 _ -)')
    if request.method == 'GET':
        with db() as c:
            r = c.execute('SELECT data FROM prefs WHERE code=?', (code,)).fetchone()
        if not r:
            return jsonify(error='Profil nicht gefunden'), 404
        return jsonify(json.loads(r['data']))
    request.max_content_length = 2048
    d = request.get_json(silent=True) or {}
    clean = {k: v for k, v in d.items() if k in ALLOWED and isinstance(v, str) and v in ALLOWED[k]}
    if not clean:
        raise ValueError('Keine gültigen Einstellungen')
    with db() as c:
        exists = c.execute('SELECT 1 FROM prefs WHERE code=?', (code,)).fetchone()
        if not exists and c.execute('SELECT COUNT(*) FROM prefs').fetchone()[0] >= MAX_PROFILES:
            raise ValueError('Profil-Limit erreicht')
        c.execute('INSERT INTO prefs(code,data,updated) VALUES(?,?,?) ON CONFLICT(code) DO UPDATE SET data=excluded.data,updated=excluded.updated', (code, json.dumps(clean), time.time()))
    return jsonify(ok=True)

def norm_url(u):
    u = str(u or '').strip()
    try:
        p = urlsplit(u)
        host = (p.hostname or '').lower()
    except ValueError:
        return u.lower()
    if host.startswith('www.'):
        host = host[4:]
    q = sorted((k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not (k.lower().startswith('utm_') or k.lower() in ('fbclid', 'gclid')))
    return host + p.path.rstrip('/') + ('?' + urlencode(q) if q else '')

def dup_groups(c):
    rows = c.execute('SELECT f.id,f.name,f.url,f.category,f.enabled,f.last_success,f.error,(SELECT COUNT(*) FROM articles a WHERE a.feed_id=f.id) AS articles FROM feeds f').fetchall()
    groups = {}
    for r in rows:
        groups.setdefault(norm_url(r['url']), []).append(dict(r))
    out = []
    for key, items in groups.items():
        if len(items) < 2:
            continue
        items.sort(key=lambda f: (f['enabled'] or 0, f['url'].startswith('https://'), f['last_success'] or 0, f['articles'], -f['id']), reverse=True)
        for i, f in enumerate(items):
            f['keep'] = i == 0
        out.append({'key': key, 'feeds': items})
    return out

@app.before_request
def block_similar_feed():
    if request.method == 'POST' and request.path == '/api/admin/feeds':
        d = request.get_json(silent=True) or {}
        n = norm_url(d.get('url', ''))
        with db() as c:
            for r in c.execute('SELECT name,url FROM feeds'):
                if norm_url(r['url']) == n:
                    return jsonify(error='Ähnliche Quelle existiert bereits: %s (%s)' % (r['name'], r['url'])), 400

@app.get('/api/admin/feeds/duplicates')
def feed_duplicates():
    with db() as c:
        groups = dup_groups(c)
    return jsonify(groups=groups, remove_count=sum(len(g['feeds']) - 1 for g in groups))

@app.post('/api/admin/feeds/duplicates/merge')
def merge_duplicates():
    merged = moved = 0
    with db() as c:
        for g in dup_groups(c):
            keep = g['feeds'][0]['id']
            for f in g['feeds'][1:]:
                moved += c.execute('UPDATE articles SET feed_id=? WHERE feed_id=?', (keep, f['id'])).rowcount
                c.execute('DELETE FROM feeds WHERE id=?', (f['id'],))
                merged += 1
    return jsonify(ok=True, merged=merged, moved=moved)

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
    with db() as c:
        known = {norm_url(r['url']) for r in c.execute('SELECT url FROM feeds')}
        for name, url, cat in rows:
            url = str(url or '').strip()
            if not valid_url(url):
                invalid.append(url[:80] or '(leer)')
                continue
            n = norm_url(url)
            if n in known:
                dup += 1
                continue
            name = text(name)[:100] or urlparse(url).hostname
            cat = text(cat)[:50] or default
            cur = c.execute('INSERT OR IGNORE INTO feeds(name,url,category) VALUES(?,?,?)', (name, url, cat))
            if cur.rowcount:
                added += 1
                known.add(n)
            else:
                dup += 1
    if added:
        wake.set()
    return jsonify(ok=True, added=added, duplicates=dup, invalid_count=len(invalid), invalid=invalid[:5])
