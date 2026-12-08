import streamlit as st
import sqlite3, hashlib, secrets, hmac, time, os
from pathlib import Path
st.set_page_config(page_title='AFRIJOB CONNECT', page_icon='🌍')
c=sqlite3.connect(Path(__file__).with_name('afrijob.sqlite3'))
c.row_factory=sqlite3.Row
c.executescript('''CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE,password TEXT,role TEXT,name TEXT,until INTEGER DEFAULT 0,plan TEXT DEFAULT '10000'); CREATE TABLE IF NOT EXISTS profiles(uid INTEGER PRIMARY KEY,city TEXT,job TEXT,cv TEXT,visible INTEGER); CREATE TABLE IF NOT EXISTS cv_files(uid INTEGER PRIMARY KEY,filename TEXT,data BLOB); CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY,uid INTEGER,title TEXT,city TEXT,description TEXT,created INTEGER DEFAULT 0); CREATE TABLE IF NOT EXISTS requests(id INTEGER PRIMARY KEY,uid INTEGER,kind TEXT,details TEXT,status TEXT DEFAULT 'pending',approved_at INTEGER DEFAULT 0); CREATE TABLE IF NOT EXISTS applications(job INTEGER,uid INTEGER,PRIMARY KEY(job,uid)); CREATE TABLE IF NOT EXISTS ads(id INTEGER PRIMARY KEY,uid INTEGER,content TEXT,expires INTEGER); CREATE TABLE IF NOT EXISTS usage(uid INTEGER,period INTEGER,candidate INTEGER,PRIMARY KEY(uid,period,candidate));''')
for table,col,typ in [('users','plan',"TEXT DEFAULT '10000'"),('jobs','created','INTEGER DEFAULT 0'),('requests','approved_at','INTEGER DEFAULT 0')]:
 if col not in [r[1] for r in c.execute('PRAGMA table_info('+table+')')]: c.execute('ALTER TABLE '+table+' ADD COLUMN '+col+' '+typ)
c.commit()
def pw(p,s=None):
 s=s or secrets.token_hex(16); return s+':'+hashlib.scrypt(p.encode(),salt=bytes.fromhex(s),n=16384,r=8,p=1).hex()
def setting(k,default=''):
 try: return st.secrets.get(k,os.getenv(k,default))
 except Exception: return os.getenv(k,default)
def save(sql,args=()):
 c.execute(sql,args); c.commit()
def rows(sql,args=()): return c.execute(sql,args).fetchall()
if setting('ADMIN_PASSWORD') and setting('ADMIN_EMAIL'):
 if not rows('SELECT id FROM users WHERE email=?',(setting('ADMIN_EMAIL').lower(),)):
  save('INSERT OR IGNORE INTO users(email,password,role,name) VALUES(?,?,?,?)',(setting('ADMIN_EMAIL').lower(),pw(setting('ADMIN_PASSWORD')),'admin','Administration'))
en=st.sidebar.radio('Langue / Language',['Français','English'])=='English'
def t(fr,eng): return eng if en else fr
st.markdown('<h1 style="color:#16803c">AFRIJOB CONNECT</h1>',unsafe_allow_html=True)
st.caption('TOGO · WEST AFRICA')
st.subheader(t('Votre avenir professionnel commence ici.','Your career starts here.'))
me=c.execute('SELECT * FROM users WHERE id=?',(st.session_state.get('uid',0),)).fetchone()
now=int(time.time()); active=bool(me and me['role']=='employer' and me['until']>now)
if not me:
 a,b=st.tabs([t('Connexion','Sign in'),t('Inscription','Register')])
 with a:
  with st.form('login'):
   email=st.text_input('Email'); p=st.text_input(t('Mot de passe','Password'),type='password')
   if st.form_submit_button(t('Connexion','Sign in')):
    r=c.execute('SELECT * FROM users WHERE email=?',(email.strip().lower(),)).fetchone()
    if r and hmac.compare_digest(r['password'],pw(p,r['password'].split(':')[0])): st.session_state.uid=r['id']; st.rerun()
    else: st.error(t('Identifiants incorrects','Invalid credentials'))
 with b:
  with st.form('register'):
   name=st.text_input(t('Nom / entreprise','Name / company')); email=st.text_input('Email'); p=st.text_input(t('Mot de passe (10 caractères minimum)','Password (10 characters minimum)'),type='password'); role=st.selectbox(t('Type de compte','Account type'),['candidate','employer'],format_func=lambda x:t('Candidat','Candidate') if x=='candidate' else t('Employeur','Employer'))
   if st.form_submit_button(t('Créer un compte','Register')):
    if not name.strip() or '@' not in email or len(p)<10: st.error(t('Données invalides','Invalid data'))
    else:
     try: save('INSERT INTO users(email,password,role,name) VALUES(?,?,?,?)',(email.strip().lower(),pw(p),role,name)); st.success(t('Compte créé. Connectez-vous.','Account created. Sign in.'))
     except sqlite3.IntegrityError: st.error(t('Email déjà utilisé','Email already used'))
else:
 uid=me['id']; st.sidebar.write(me['name'])
 if st.sidebar.button(t('Déconnexion','Sign out')): st.session_state.pop('uid',None); st.rerun()
 if me['role']=='candidate':
  st.header(t('Mon CV gratuit','My free resume')); r=c.execute('SELECT * FROM profiles WHERE uid=?',(uid,)).fetchone()
  with st.form('profile'):
   city=st.text_input(t('Ville','City'),r['city'] if r else ''); job=st.text_input(t('Métier','Occupation'),r['job'] if r else ''); cv=st.text_area('CV / Experience',r['cv'] if r else ''); visible=st.checkbox(t('Autoriser les recruteurs abonnés à consulter mon CV','Allow subscribed recruiters to view my resume'),bool(r and r['visible']))
   if st.form_submit_button(t('Enregistrer','Save')):
    if city.strip() and job.strip(): save('INSERT OR REPLACE INTO profiles VALUES(?,?,?,?,?)',(uid,city,job,cv,int(visible))); st.success(t('Enregistré','Saved'))
    else: st.error(t('Ville et métier obligatoires','City and occupation required'))
  f=st.file_uploader(t('CV PDF (3 Mo maximum)','PDF resume (3 MB maximum)'),type=['pdf'])
  if f and st.button(t('Envoyer le PDF','Upload PDF')):
   data=f.getvalue()
   if len(data)<=3000000 and data.startswith(b'%PDF-'): save('INSERT OR REPLACE INTO cv_files VALUES(?,?,?)',(uid,'cv.pdf',data)); st.success('PDF OK')
   else: st.error(t('PDF invalide ou trop volumineux','Invalid or oversized PDF'))
  f= c.execute('SELECT * FROM cv_files WHERE uid=?',(uid,)).fetchone()
  if f:
   st.download_button('CV PDF',f['data'],'cv.pdf','application/pdf')
   if st.button(t('Supprimer le PDF','Delete PDF')): save('DELETE FROM cv_files WHERE uid=?',(uid,)); st.rerun()
 if me['role']=='employer':
  st.header(t('Abonnements mensuels','Monthly subscriptions')); st.write(t('Actif','Active') if active else t('Inactif','Inactive'))
  with st.form('request'):
   kind=st.selectbox(t('Forfait','Plan'),['10000','25000','50000','ad'],format_func=lambda x:{'10000':'Essentiel — 10 000 FCFA','25000':'Business — 25 000 FCFA','50000':'Premium — 50 000 FCFA','ad':t('Publicité sur devis','Advertising quote')}[x]); details=st.text_area(t('Référence de paiement / détails publicitaires','Payment reference / advertising details'))
   if st.form_submit_button(t('Envoyer la demande','Submit request')): save('INSERT INTO requests(uid,kind,details) VALUES(?,?,?)',(uid,kind,details)); st.success(t('Demande envoyée','Request submitted'))
  if active:
   limit={'10000':2,'25000':10,'50000':30}.get(me['plan'],2)
   with st.form('publish'):
    title=st.text_input(t('Titre de l’offre','Job title')); city=st.text_input(t('Ville','City')); desc=st.text_area('Description')
    if st.form_submit_button(t('Publier','Publish')):
     if title.strip() and city.strip() and desc.strip() and c.execute('SELECT count(*) FROM jobs WHERE uid=? AND created>=?',(uid,now-2592000)).fetchone()[0]<limit: save('INSERT INTO jobs(uid,title,city,description,created) VALUES(?,?,?,?,?)',(uid,title,city,desc,now)); st.success(t('Offre publiée','Job posted'))
     else: st.error(t('Champs incomplets ou quota atteint','Missing fields or quota reached'))
   st.header(t('CVthèque','Talent database')); job=st.text_input(t('Rechercher un métier','Search occupation')); city=st.text_input(t('Rechercher une ville','Search city')); limit={'10000':50,'25000':250,'50000':100000}.get(me['plan'],50); period=now//2592000
   for r in rows('SELECT profiles.uid,profiles.job,profiles.city FROM profiles WHERE visible=1 AND job LIKE ? AND city LIKE ? LIMIT 500',('%'+job+'%','%'+city+'%')):
    st.write(r['job']+' · '+r['city']); candidate=r['uid']
    if st.button(t('Consulter le CV','View resume'),key=f'view{candidate}'):
     c.execute('BEGIN IMMEDIATE'); used=c.execute('SELECT 1 FROM usage WHERE uid=? AND period=? AND candidate=?',(uid,period,candidate)).fetchone(); count=c.execute('SELECT count(*) FROM usage WHERE uid=? AND period=?',(uid,period)).fetchone()[0]
     if used or count<limit: c.execute('INSERT OR IGNORE INTO usage VALUES(?,?,?)',(uid,period,candidate)); c.commit(); st.session_state.selected_cv=candidate
     else: c.rollback(); st.error(t('Quota atteint','Quota reached'))
    if st.session_state.get('selected_cv')==candidate and rows('SELECT 1 FROM usage WHERE uid=? AND period=? AND candidate=?',(uid,period,candidate)):
     info=c.execute('SELECT profiles.cv,users.name,users.email FROM profiles JOIN users ON users.id=profiles.uid WHERE uid=? AND visible=1',(candidate,)).fetchone(); st.write(info['name'],info['email'],info['cv']); f=c.execute('SELECT data FROM cv_files WHERE uid=?',(candidate,)).fetchone()
     if f: st.download_button('CV PDF',f['data'],'cv.pdf','application/pdf',key=f'dl{candidate}')
   st.header(t('Candidatures reçues','Applications received'))
   for r in rows('SELECT jobs.title,users.name,users.email FROM applications JOIN jobs ON jobs.id=applications.job JOIN users ON users.id=applications.uid WHERE jobs.uid=?',(uid,)): st.write(r['title'],r['name'],r['email'])
 if me['role']=='admin':
  st.header('Administration'); revenue=c.execute("SELECT coalesce(sum(CAST(kind AS INTEGER)),0) FROM requests WHERE status='approved' AND kind!='ad'").fetchone()[0]; st.metric(t('Abonnements validés (montant nominal)','Approved subscriptions (nominal total)'),f'{revenue:,} FCFA')
  for r in rows("SELECT requests.*,users.email FROM requests JOIN users ON users.id=requests.uid WHERE status='pending'"):
   st.write(r['email'],r['kind'],r['details'])
   if st.button(t('Valider manuellement','Approve manually'),key=f"approve{r['id']}"):
    c.execute('BEGIN IMMEDIATE'); changed=c.execute("UPDATE requests SET status='approved',approved_at=? WHERE id=? AND status='pending'",(now,r['id'])).rowcount
    if changed:
     if r['kind']=='ad': c.execute('INSERT INTO ads(uid,content,expires) VALUES(?,?,?)',(r['uid'],r['details'],now+604800))
     else: c.execute('UPDATE users SET until=max(until,?)+2592000,plan=? WHERE id=?',(now,r['kind'],r['uid']))
    c.commit(); st.rerun()
st.header(t('Offres d’emploi','Job openings'))
for r in rows('SELECT jobs.*,users.name FROM jobs JOIN users ON users.id=jobs.uid ORDER BY jobs.id DESC'):
 with st.container(border=True):
  st.subheader(r['title']); st.write(r['name']+' · '+r['city']); st.write(r['description'])
  if me and me['role']=='candidate' and st.button(t('Postuler','Apply'),key=f"apply{r['id']}"): save('INSERT OR IGNORE INTO applications VALUES(?,?)',(r['id'],me['id'])); st.success(t('Candidature envoyée','Application sent'))
st.info(t('ESPACE PUBLICITAIRE — Votre entreprise recrute ?','ADVERTISING SPACE — Is your company hiring?'))
for r in rows('SELECT ads.content,users.name FROM ads JOIN users ON users.id=ads.uid WHERE expires>?',(now,)): st.caption(t('PUBLICITÉ','ADVERTISEMENT')); st.write(r['name'],r['content'])
st.caption('AFRIJOB CONNECT · Lomé, Togo')
c.close()
