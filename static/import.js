(()=>{const EX=JSON.stringify({feeds:[{name:'Beispiel Quelle',url:'https://example.com/feed.xml',category:'Nachrichten'},{name:'Zweite Quelle',url:'https://example.org/rss',category:'Technologie'}]},null,2);
$('#importFile').onchange=async e=>{let f=e.target.files[0];if(f)$('#importText').value=await f.text()};
$('#importExample').onclick=()=>{$('#importText').value=EX};
$('#import').onsubmit=e=>{e.preventDefault();action(async()=>{$('#adminInfo').textContent='Import läuft …';let r=await api('admin/feeds/import','POST',{content:$('#importText').value,category:$('#import').elements.category.value});$('#adminInfo').textContent=`Import: ${r.added} neu, ${r.duplicates} bereits vorhanden, ${r.invalid_count} ungültig${r.invalid_count?' ('+r.invalid.join('; ')+')':''}.`;if(r.added){$('#importText').value='';$('#importFile').value='';await panel();page=0;await load()}})};
let h=el('h3','Doppelte Quellen'),row=el('div'),find=el('button','Doppelte suchen'),merge=el('button','Duplikate zusammenführen'),box=el('div');row.className='row';merge.hidden=true;row.append(find,merge);
$('#feedlist').previousElementSibling.before(h,row,box);
function render(r){box.replaceChildren();if(!r.groups.length){merge.hidden=true;$('#adminInfo').textContent='Keine doppelten Quellen gefunden.';return}for(let g of r.groups){let d=el('div');d.className='feed';d.append(el('strong',g.key));for(let f of g.feeds)d.append(el('small',(f.keep?'✔ behalten: ':'✖ zusammenführen: ')+f.name+' · '+f.category+' · '+f.url+' · '+f.articles+' Artikel'+(f.enabled?'':' · deaktiviert')+(f.error?' · Abruffehler':'')));box.append(d)}merge.hidden=false;$('#adminInfo').textContent=`${r.groups.length} Gruppe(n), ${r.remove_count} Quelle(n) werden zusammengeführt. Artikel wandern zur behaltenen Quelle.`}
find.onclick=()=>action(async()=>{render(await api('admin/feeds/duplicates'))});
merge.onclick=()=>{if(confirm('Doppelte Quellen jetzt zusammenführen? Die mit ✖ markierten Quellen werden entfernt, ihre Artikel bleiben erhalten.'))action(async()=>{let r=await api('admin/feeds/duplicates/merge','POST',{});box.replaceChildren();merge.hidden=true;await panel();page=0;await load();$('#adminInfo').textContent=`${r.merged} Quelle(n) zusammengeführt, ${r.moved} Artikel übernommen.`})};
const KEYS=['theme','font','size','layout','radius','readmode'],ok=c=>/^[A-Za-z0-9_-]{8,40}$/.test(c);let code=localStorage.getItem('profile')||'',pt;
const VIEWS={grid:['standard','▦ Grid'],liste:['standard','☰ Liste'],kompakt:['kompakt','≡ Kompakt'],text:['text','¶ Nur Text']},COLS=['auto','1','2','3','4'];
const curView=()=>{let v=localStorage.getItem('view');if(VIEWS[v])return v;let l=localStorage.getItem('layout');return l==='kompakt'||l==='text'?l:'grid'};
const curCols=()=>{let c=localStorage.getItem('cols');return COLS.includes(c)?c:'auto'};
let vh=el('h3','Ansicht'),vr=el('div'),ch=el('small','Spalten (gelten für Grid und Nur Text)'),cr=el('div');vr.className='seg';cr.className='seg';
const vb=Object.entries(VIEWS).map(([k,v])=>{let b=el('button',v[1]);b.type='button';b.dataset.v=k;vr.append(b);return b});
const cb=COLS.map(c=>{let b=el('button',c==='auto'?'Auto':c);b.type='button';b.dataset.c=c;cr.append(b);return b});
function applyView(){let r=document.documentElement,v=curView(),c=curCols();r.dataset.view=v;r.dataset.cols=c;for(let b of vb)b.classList.toggle('on',b.dataset.v===v);for(let b of cb)b.classList.toggle('on',b.dataset.c===c)}
let ph=el('h3','Profil'),pl=el('label','Profil-Code (optional, für geräteübergreifende Design-Einstellungen)'),pi=el('input'),pr=el('div'),pn=el('button','Neuer Code'),ps=el('button','Speichern'),pg=el('button','Laden'),pm=el('small','Ohne Code gelten die Einstellungen nur in diesem Browser und werden dort automatisch gespeichert.');
pi.value=code;pi.maxLength=40;pi.autocomplete='off';pi.placeholder='Code erzeugen oder bestehenden eingeben';pl.append(pi);pr.className='row';pr.append(pn,ps,pg);
$('#layout').closest('label').hidden=true;
document.querySelector('.opts').after(vh,vr,ch,cr,ph,pl,pr,pm);
const say=t=>{pm.textContent=t};const snap=()=>({...Object.fromEntries(KEYS.map(k=>[k,$('#'+k).value])),view:curView(),cols:curCols()});
const save=()=>api('prefs/'+code,'PUT',snap()).then(()=>say('Gespeichert für Profil '+code)).catch(e=>say(e.message));
function push(){if(!ok(code))return;clearTimeout(pt);pt=setTimeout(save,600)}
async function pull(quiet){try{let d=await api('prefs/'+code);for(let k of [...KEYS,'view','cols'])if(typeof d[k]==='string')localStorage.setItem(k,d[k]);applyTheme();applyView();say('Profil '+code+' geladen')}catch(e){if(!quiet)say(e.message)}}
for(let b of vb)b.onclick=()=>{let k=b.dataset.v;localStorage.setItem('view',k);localStorage.setItem('layout',VIEWS[k][0]);applyTheme();applyView();push()};
for(let b of cb)b.onclick=()=>{localStorage.setItem('cols',b.dataset.c);applyView();push()};
pn.onclick=()=>{let a=new Uint8Array(12);crypto.getRandomValues(a);code=[...a].map(x=>'abcdefghjkmnpqrstuvwxyz23456789'[x%31]).join('');pi.value=code;localStorage.setItem('profile',code);save()};
ps.onclick=()=>{let c=pi.value.trim();if(!ok(c))return say('Code: 8-40 Zeichen A-Z a-z 0-9 _ -');code=c;localStorage.setItem('profile',code);save()};
pg.onclick=()=>{let c=pi.value.trim();if(!ok(c))return say('Code: 8-40 Zeichen A-Z a-z 0-9 _ -');code=c;localStorage.setItem('profile',code);pull(false)};
for(let k of KEYS)$('#'+k).addEventListener('change',push);for(let b of ['#bigger','#smaller'])$(b).addEventListener('click',()=>setTimeout(push,0));
applyView();if(ok(code))pull(true);})();
