import base64, json, os, sqlite3, secrets, hashlib, hmac, html, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
from http.cookies import SimpleCookie
from pathlib import Path
ROOT=Path(__file__).parent
DB=ROOT/'afrijob.sqlite3'
def db():
 c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; return c
with db() as c:
 c.executescript('''CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE,password TEXT,role TEXT,name TEXT,until INTEGER DEFAULT 0); CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,uid INTEGER,expires INTEGER); CREATE TABLE IF NOT EXISTS profiles(uid INTEGER PRIMARY KEY,city TEXT,job TEXT,cv TEXT,visible INTEGER); CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY,uid INTEGER,title TEXT,city TEXT,description TEXT); CREATE TABLE IF NOT EXISTS requests(id INTEGER PRIMARY KEY,uid INTEGER,kind TEXT,details TEXT,status TEXT DEFAULT 'pending'); CREATE TABLE IF NOT EXISTS applications(job INTEGER,uid INTEGER,PRIMARY KEY(job,uid));''')
with db() as c:
 for table,col,typ in [('users','plan',"TEXT DEFAULT '10000'"),('requests','approved_at','INTEGER DEFAULT 0')]:
  if col not in [r[1] for r in c.execute('PRAGMA table_info('+table+')')]: c.execute('ALTER TABLE '+table+' ADD COLUMN '+col+' '+typ)
 c.execute('CREATE TABLE IF NOT EXISTS ads(id INTEGER PRIMARY KEY, uid INTEGER, content TEXT, expires INTEGER)')
with db() as c:
 c.execute('CREATE TABLE IF NOT EXISTS cv_files(uid INTEGER PRIMARY KEY, filename TEXT, data BLOB)')
 c.execute('CREATE TABLE IF NOT EXISTS usage(uid INTEGER, period INTEGER, candidate INTEGER, PRIMARY KEY(uid,period,candidate))')
 for table,col,typ in [('users','period','INTEGER DEFAULT 0'),('jobs','created','INTEGER DEFAULT 0')]:
  if col not in [r[1] for r in c.execute('PRAGMA table_info('+table+')')]: c.execute('ALTER TABLE '+table+' ADD COLUMN '+col+' '+typ)
def password(p,s=None):
 s=s or secrets.token_hex(16); return s+':'+hashlib.scrypt(p.encode(),salt=bytes.fromhex(s),n=16384,r=8,p=1).hex()
if os.getenv('ADMIN_PASSWORD'):
 with db() as c: c.execute('INSERT OR IGNORE INTO users(email,password,role,name) VALUES(?,?,?,?)',(os.getenv('ADMIN_EMAIL','admin@example.com'),password(os.environ['ADMIN_PASSWORD']),'admin','Administration'))
def e(s): return html.escape(str(s or ''),quote=True)
class App(BaseHTTPRequestHandler):
 def do_GET(self): self.run(False)
 def do_POST(self): self.run(True)
 def run(self,post):
  u=urlparse(self.path); q=parse_qs(u.query); lang='en' if q.get('lang',['fr'])[0]=='en' else 'fr'; en=lang=='en'; tr=lambda a,b:b if en else a
  if u.path=='/style.css':
   self.send_response(200); self.send_header('Content-Type','text/css'); self.end_headers(); self.wfile.write((ROOT/'style.css').read_bytes()); return
  cookies=SimpleCookie(self.headers.get('Cookie','')); token=cookies['session'].value if 'session' in cookies else ''; csrf=cookies['csrf'].value if 'csrf' in cookies else secrets.token_hex(24)
  c=db(); me=c.execute('SELECT users.* FROM users JOIN sessions ON users.id=sessions.uid WHERE token=? AND expires>?',(token,time.time())).fetchone(); active=me and me['role']=='employer' and me['until']>time.time(); msg=''; newtoken=None
  if not post and u.path=='/cv':
   try:
    uid=int(q.get('uid',['0'])[0]); assert me
    if me['id']!=uid:
     assert active and c.execute('SELECT 1 FROM profiles WHERE uid=? AND visible=1',(uid,)).fetchone()
     period=int(time.time())//2592000; limit={'10000':50,'25000':250,'50000':100000}.get(me['plan'],50)
     c.execute('BEGIN IMMEDIATE')
     assert c.execute('SELECT 1 FROM usage WHERE uid=? AND period=? AND candidate=?',(me['id'],period,uid)).fetchone() or c.execute('SELECT count(*) FROM usage WHERE uid=? AND period=?',(me['id'],period)).fetchone()[0]<limit
     c.execute('INSERT OR IGNORE INTO usage VALUES(?,?,?)',(me['id'],period,uid))
    r=c.execute('SELECT * FROM cv_files WHERE uid=?',(uid,)).fetchone(); assert r; c.commit()
    self.send_response(200); self.send_header('Content-Type','application/octet-stream'); self.send_header('Content-Disposition','attachment; filename="cv.pdf"'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(r['data'])
   except Exception: c.rollback(); self.send_error(403)
   finally: c.close()
   return
  def form(action,body): return f'<form method="post" action="/{action}?lang={lang}"><input type="hidden" name="csrf" value="{e(csrf)}">{body}</form>'
  def inp(n,label,typ='text'): return f'<label>{label}<input required name="{n}" type="{typ}"></label>'
  def btn(a): return f'<button>{a}</button>'
  def link(path,label): return f'<a href="/{path}?lang={lang}">{label}</a>'
  if post:
   try:
    size=int(self.headers.get('Content-Length',0)); assert 0<size<4500000
    d={k:v[0] for k,v in parse_qs(self.rfile.read(size).decode()).items()}; assert hmac.compare_digest(d.get('csrf',''),csrf) and 'csrf' in cookies
    p=u.path
    if p=='/register':
     assert d['role'] in ('candidate','employer') and len(d['password'])>=10
     c.execute('INSERT INTO users(email,password,role,name) VALUES(?,?,?,?)',(d['email'].lower(),password(d['password']),d['role'],d['name'])); msg=tr('Compte créé. Connectez-vous.','Account created. Sign in.')
    elif p=='/login':
     r=c.execute('SELECT * FROM users WHERE email=?',(d['email'].lower(),)).fetchone(); assert r and hmac.compare_digest(r['password'],password(d['password'],r['password'].split(':')[0])); newtoken=secrets.token_hex(32); c.execute('INSERT INTO sessions VALUES(?,?,?)',(newtoken,r['id'],time.time()+86400)); me=r
    elif p=='/logout': c.execute('DELETE FROM sessions WHERE token=?',(token,)); newtoken=''; me=None
    elif p=='/profile' and me and me['role']=='candidate': c.execute('INSERT OR REPLACE INTO profiles VALUES(?,?,?,?,?)',(me['id'],d['city'],d['job'],d['cv'],int(d.get('visible')=='yes')))
    elif p=='/upload' and me and me['role']=='candidate':
     data=base64.b64decode(d['filedata'],validate=True); assert data.startswith(b'%PDF-') and len(data)<=3000000
     c.execute('INSERT OR REPLACE INTO cv_files VALUES(?,?,?)',(me['id'],'cv.pdf',data))
    elif p=='/remove_cv' and me and me['role']=='candidate': c.execute('DELETE FROM cv_files WHERE uid=?',(me['id'],))
    elif p=='/publish' and active:
     limit={'10000':2,'25000':10,'50000':30}.get(me['plan'],2); assert c.execute('SELECT count(*) FROM jobs WHERE uid=? AND created>=?',(me['id'],int(time.time())-2592000)).fetchone()[0]<limit
     c.execute('INSERT INTO jobs(uid,title,city,description,created) VALUES(?,?,?,?,?)',(me['id'],d['title'],d['city'],d['description'],int(time.time())))
    elif p=='/apply' and me and me['role']=='candidate':
     assert c.execute('SELECT id FROM jobs WHERE id=?',(d['job'],)).fetchone(); c.execute('INSERT OR IGNORE INTO applications VALUES(?,?)',(d['job'],me['id']))
    elif p=='/request' and me and me['role']=='employer':
     assert d['kind'] in ('10000','25000','50000','ad'); c.execute('INSERT INTO requests(uid,kind,details) VALUES(?,?,?)',(me['id'],d['kind'],d.get('details','')))
    elif p=='/approve' and me and me['role']=='admin':
     r=c.execute("SELECT * FROM requests WHERE id=? AND status='pending'",(d['id'],)).fetchone(); assert r; c.execute("UPDATE requests SET status='approved',approved_at=? WHERE id=?",(int(time.time()),r['id']));
     if r['kind']!='ad': c.execute('UPDATE users SET until=max(until,?)+2592000,plan=? WHERE id=?',(int(time.time()),r['kind'],r['uid']))
     else: c.execute('INSERT INTO ads(uid,content,expires) VALUES(?,?,?)',(r['uid'],r['details'],int(time.time())+604800))
    else: raise ValueError()
    c.commit(); msg=msg or tr('Opération enregistrée.','Saved successfully.')
   except Exception: c.rollback(); msg=tr('Opération refusée ou données invalides.','Request rejected or invalid data.')
  active=me and me['role']=='employer' and me['until']>time.time()
  b=f'<section class="hero"><small>TOGO · WEST AFRICA</small><h1>{tr("Votre avenir professionnel commence ici.","Your career starts here.")}</h1><p>{tr("Déposez votre CV gratuitement. Recrutez les meilleurs talents.","Post your CV for free. Recruit great talent.")}</p>{link("jobs",tr("Voir les offres","Browse jobs"))}</section>'
  if not me:
   b+='<div class="grid"><section><h2>'+tr('Inscription gratuite','Create account')+'</h2>'+form('register',inp('name',tr('Nom / entreprise','Name / company'))+inp('email','Email','email')+inp('password',tr('Mot de passe (10 caractères minimum)','Password (10 characters minimum)'),'password')+f'<select name="role"><option value="candidate">{tr("Candidat","Candidate")}</option><option value="employer">{tr("Employeur","Employer")}</option></select>'+btn(tr('Créer un compte','Register')))+'</section><section><h2>'+tr('Connexion','Sign in')+'</h2>'+form('login',inp('email','Email','email')+inp('password',tr('Mot de passe','Password'),'password')+btn(tr('Connexion','Sign in')))+'</section></div>'
  else:
   b+=f'<section><h2>{e(me["name"])}</h2>'+form('logout',btn(tr('Déconnexion','Sign out')))+'</section>'
   if me['role']=='candidate':
    r=c.execute('SELECT * FROM profiles WHERE uid=?',(me['id'],)).fetchone(); val=lambda k:e(r[k]) if r else ''
    b+='<section><h2>CV</h2>'+form('profile',f'<label>{tr("Ville","City")}<input name="city" value="{val("city")}" required></label><label>{tr("Métier","Occupation")}<input name="job" value="{val("job")}" required></label><textarea name="cv" required placeholder="CV / Experience">{val("cv")}</textarea><label><input type="checkbox" name="visible" value="yes" {"checked" if r and r["visible"] else ""}>{tr("Autoriser les recruteurs abonnés à consulter mon CV","Allow subscribed recruiters to view my CV")}</label>'+btn(tr('Enregistrer','Save')))+'</section>'
    b+='<section><h2>'+tr('Déposer un CV PDF','Upload a PDF resume')+'</h2>'+form('upload','<input type="file" accept="application/pdf" id="cvfile" required><input type="hidden" name="filedata" id="filedata"><button id="uploadbtn" disabled>'+tr('Envoyer le PDF','Upload PDF')+'</button><script>document.getElementById("cvfile").onchange=async function(){let f=this.files[0], b=document.getElementById("uploadbtn");b.disabled=true;if(!f||f.size>3000000)return;let r=new FileReader();r.onload=()=>{document.getElementById("filedata").value=r.result.split(",")[1];b.disabled=false};r.readAsDataURL(f)}</script>')
    if c.execute('SELECT 1 FROM cv_files WHERE uid=?',(me['id'],)).fetchone(): b+=f'<a href="/cv?uid={me["id"]}">PDF</a>'+form('remove_cv',btn(tr('Supprimer le fichier','Delete file')))
    b+='</section>'
   if me['role']=='employer':
    b+='<section><h2>'+tr('Abonnements mensuels','Monthly subscriptions')+'</h2><p>'+tr('Actif' if active else 'Inactif','Active' if active else 'Inactive')+'</p>'+form('request','<select name="kind"><option value="10000">Essentiel — 10 000 FCFA</option><option value="25000">Business — 25 000 FCFA</option><option value="50000">Premium — 50 000 FCFA</option><option value="ad">'+tr('Publicité sur devis','Advertising quote')+'</option></select><textarea name="details" placeholder="Details / Référence de paiement"></textarea>'+btn(tr('Envoyer la demande','Submit request')))+'</section>'
    if active:
     b+='<section><h2>'+tr('Publier une offre','Post a job')+'</h2>'+form('publish',inp('title',tr('Titre','Title'))+inp('city',tr('Ville','City'))+'<textarea required name="description"></textarea>'+btn(tr('Publier','Publish')))+'</section><section><h2>'+tr('CVthèque','Talent database')+'</h2>'
     b+=f'<form method="get"><input type="hidden" name="lang" value="{lang}"><input name="job" placeholder="Métier / Occupation" value="{e(q.get("job",[""])[0])}"><input name="city" placeholder="Ville / City" value="{e(q.get("city",[""])[0])}"><button>Rechercher / Search</button></form>'
     for r in c.execute('SELECT profiles.*,users.name,users.email FROM profiles JOIN users ON users.id=profiles.uid WHERE visible=1 AND job LIKE ? AND city LIKE ? LIMIT ?',('%'+q.get('job',[''])[0]+'%','%'+q.get('city',[''])[0]+'%',{'10000':50,'25000':250,'50000':100000}.get(me['plan'],50))): b+=f'<article><b>{e(r["job"])}</b> · {e(r["city"])}<p>{e(r["name"])} — {e(r["email"])}</p><p>{e(r["cv"])}</p><a href="/cv?uid={r["uid"]}">CV PDF</a></article>'
     b+='</section>'
    b+='<section><h2>'+tr('Candidatures reçues','Applications received')+'</h2>'
    if active:
     for r in c.execute('SELECT jobs.title,users.name,users.email FROM applications JOIN jobs ON jobs.id=applications.job JOIN users ON users.id=applications.uid WHERE jobs.uid=?',(me['id'],)): b+=f'<article>{e(r["title"])} — {e(r["name"])} — {e(r["email"])}</article>'
    b+='</section>'
   if me['role']=='admin':
    revenue=c.execute("SELECT coalesce(sum(CAST(kind AS INTEGER)),0) FROM requests WHERE status='approved' AND kind!='ad'").fetchone()[0]
    b+=f'<section><h2>Administration</h2><p>{tr("Abonnements validés (montant nominal cumulé)","Approved subscriptions (nominal total)")}: {revenue:,} FCFA</p>' 
    for r in c.execute("SELECT requests.*,users.email FROM requests JOIN users ON users.id=requests.uid WHERE status='pending'"): b+=f'<article>{e(r["email"])} — {e(r["kind"])} — {e(r["details"])}'+form('approve',f'<input type="hidden" name="id" value="{r["id"]}">'+btn(tr('Valider manuellement','Approve manually')))+'</article>'
    b+='</section>'
  b+='<section id="jobs"><h2>'+tr('Offres d’emploi','Job openings')+'</h2>'
  for r in c.execute('SELECT jobs.*,users.name FROM jobs JOIN users ON users.id=jobs.uid ORDER BY jobs.id DESC'):
   b+=f'<article><h3>{e(r["title"])}</h3>{e(r["name"])} · {e(r["city"])}<p>{e(r["description"])}</p>'+(form('apply',f'<input type="hidden" name="job" value="{r["id"]}">'+btn(tr('Postuler','Apply'))) if me and me['role']=='candidate' else '')+'</article>'
  b+='</section><section class="ad">'+tr('ESPACE PUBLICITAIRE — Votre entreprise recrute ?','ADVERTISING SPACE — Is your company hiring?')+'</section>'
  for r in c.execute('SELECT ads.content,users.name FROM ads JOIN users ON users.id=ads.uid WHERE expires>?',(time.time(),)): b+=f'<section class="ad"><small>{tr("PUBLICITÉ","ADVERTISEMENT")}</small><h3>{e(r["name"])}</h3><p>{e(r["content"])}</p></section>'
  page=f'<!doctype html><html lang="{lang}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>AFRIJOB CONNECT</title><link rel="stylesheet" href="/style.css"><header><strong>AFRIJOB <span>CONNECT</span></strong><nav><a href="/?lang=fr">FR</a> · <a href="/?lang=en">EN</a></nav></header><main>{("<aside>"+e(msg)+"</aside>") if msg else ""}{b}</main><footer>AFRIJOB CONNECT · Lomé, Togo</footer></html>'
  self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('X-Frame-Options','DENY'); self.send_header('Set-Cookie',f'csrf={csrf}; Path=/; SameSite=Strict; HttpOnly');
  if newtoken is not None: self.send_header('Set-Cookie',f'session={newtoken}; Path=/; SameSite=Strict; HttpOnly')
  self.end_headers(); self.wfile.write(page.encode()); c.close()
if __name__=='__main__': ThreadingHTTPServer(('127.0.0.1',8000),App).serve_forever()
