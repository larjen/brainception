#!/usr/bin/env python3
"""Local search without a model or network.

The index lives in .cache/search.sqlite and is updated automatically for notes changed since last time.
All words of the query must be in the note (the order does not matter); a word matches as a substring,
so inflections and compounds are found. The subdomains' search words (20-Topics, kind: subdomain) work
as synonyms: a search on a search word also finds notes classified in that subdomain.

  python3 .system/scripts/search.py "<words>" [--domain <domain>] [--topic "<subdomain>"]
                            [--type claim] [--min-check context] [--attachments] [--reindex]

The results show the check depth (check_depth) for statements and the read depth (read_depth) for sources;
a missing field is shown as none/unknown. --min-check gives only statements from sources with at least that
check depth (`context` > `passage` > `summary` > `none`, in the bank's language); the owner's own notes and other types
are then left out.
"""
import argparse,json,os,re,sqlite3,unicodedata
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
FOLDER_VALUE = NAMES.folder
from source_paths import material_files
from note_io import load
from depth_levels import CHECK,check_rank,check_of,read_of,needs_check_depth,is_owners
ROOT=Path(__file__).resolve().parents[2]
NOTE_FOLDERS=[FOLDER_VALUE('sources'),FOLDER_VALUE('claims'),FOLDER_VALUE('tensions'),FOLDER_VALUE('people'),FOLDER_VALUE('organizations'),FOLDER_VALUE('opinions'),FOLDER_VALUE('first_principles'),FOLDER_VALUE('products'),FOLDER_VALUE('topics'),FOLDER_VALUE('own_words'),FOLDER_VALUE('conversations'),FOLDER_VALUE('projects')]
# The bank's own synonyms, {word: [other words]}. They show what a bank is about, so they are its data and are never
# exported; a new bank has none.
_SYNONYMS=ROOT/'00-Settings/search-synonyms.json'
SYNONYMS=json.loads(_SYNONYMS.read_text(encoding='utf-8')) if _SYNONYMS.exists() else {}
# The headings of the check and history sections, in the bank's own language.
DOCUMENTATION=NAMES.pattern('documentation_section')
def norm(s):return unicodedata.normalize('NFC',str(s)).casefold()
def topics_of(d):return [str(t).strip('[]\'"').split('|')[0] for t in d.get('topics') or []]
# owner: 1 for the owner's own, endorsed and own-words notes (depth_levels.is_owners).
COLUMNS='path text primary key,mtime real,size int,stem text,id text,type text,domains text,topics text,kind text,keywords text,content text,depth text,subject_text text,owner int'
def index(root=ROOT,rebuild=False):
 db=root/'.cache'/term('search.sqlite');db.parent.mkdir(exist_ok=True)
 if rebuild and db.exists():db.unlink()
 con=sqlite3.connect(db)
 cols=[r[1] for r in con.execute('pragma table_info(notes)')]
 # An incompatible cache is rebuilt; it is only a cache.
 if cols and cols!=[c.split()[0] for c in COLUMNS.split(',')]:con.execute('drop table notes')
 con.execute('create table if not exists notes('+COLUMNS+')')
 have={r[0]:(r[1],r[2]) for r in con.execute('select path,mtime,size from notes')};seen=set()
 for folder in NOTE_FOLDERS:
  for p in (root/folder).rglob('*.md'):
   rel=str(p.relative_to(root));st=p.stat();seen.add(rel)
   if have.get(rel)==(st.st_mtime,st.st_size):continue
   d,body=load(p.read_text(encoding='utf-8'))
   con.execute('replace into notes values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(rel,st.st_mtime,st.st_size,p.stem,d.get('id'),d.get('type'),json.dumps(d.get('domains') or []),json.dumps(topics_of(d),ensure_ascii=False),d.get('kind'),json.dumps([norm(w) for w in d.get('keywords') or []],ensure_ascii=False),norm(p.stem+' '+json.dumps(d,ensure_ascii=False,default=str)+' '+body),depth_name(d),subject_text(p.stem,d,body),int(is_owners(d))))
 for rel in set(have)-seen:con.execute('delete from notes where path=?',(rel,))
 con.commit();return con
def subject_text(stem,d,body):
 """The note's subject text without system words: title, aliases and body without the type line, headings,
 the navigation, the source check and history sections and the front matter's check fields (the topics count), so
 e.g. the word for check does not hit the source check heading in every statement."""
 body=re.split(r'(?m)^## '+re.escape(NAMES.heading('navigation'))+r'\s*$',body)[0]
 # The agent's check and history sections are documentation, not subject text.
 body=DOCUMENTATION.sub('',body)
 line_list=[l for l in body.splitlines() if not l.startswith('#') and not l.startswith('[[README|Start]]')]
 return norm(' '.join([stem]+[str(a) for a in d.get('aliases') or []]+topics_of(d)+line_list))
def depth_name(d):
 """Check depth for statements from sources, read depth for sources, otherwise empty."""
 if needs_check_depth(d):return json.dumps({'check_depth':check_of(d)})
 if d.get('type')=='source':return json.dumps({'read_depth':read_of(d)})
 return '{}'
def subdomains(con):
 return {r[0]:json.loads(r[1])+[norm(r[0])] for r in con.execute("select stem,keywords from notes where type='topic' and kind=?",(NAMES.field('kind','subdomain','topic'),))}
def expand(query_word,result_out):
 """A search word gives the subdomains whose search words or name contain it, and the bank's own synonyms."""
 words=[query_word]+[norm(x) for k,vals in SYNONYMS.items() if norm(k) in query_word for x in vals]
 topic_names={name for name,kw in result_out.items() if any(query_word==w or (len(query_word)>=4 and query_word in w) for w in kw)}
 return words,topic_names
def search(q,domain=None,kind_name=None,attachments=False,root=ROOT,topic_name=None,rebuild=False,min_check=None):
 con=index(root,rebuild);result_out=subdomains(con);q=norm(q).strip()
 # The whole query as one term if it is a known search word or subdomain; otherwise one term per word.
 parts=[q] if (q in SYNONYMS or any(q in kw for kw in result_out.values())) else q.split()
 terms=[expand(t,result_out) for t in parts]
 topic_filter=None
 if min_check is not None and min_check not in CHECK:raise SystemExit(f'Unknown check depth: {min_check}; valid: {", ".join(CHECK)}')
 if topic_name:
  e=norm(topic_name);topic_filter={n for n in result_out if e in norm(n)}
  if not topic_filter:raise SystemExit(f'Unknown subdomain: {topic_name}')
 out=[]
 for note_path_value,stem,id_,kind_,doms,tops,content_text,read_depth_level in con.execute('select path,stem,id,type,domains,topics,content,depth from notes'):
  read_depth_level=json.loads(read_depth_level or '{}')
  if min_check and ('check_depth' not in read_depth_level or check_rank(read_depth_level['check_depth'])<check_rank(min_check)):continue
  if domain and domain not in json.loads(doms):continue
  if kind_name and kind_!=kind_name:continue
  if kind_=='source_text' and not attachments and kind_name!='source_text':continue
  tops=json.loads(tops)
  if topic_filter and not topic_filter&set(tops):continue
  t=norm(stem);score=0;hit=[]
  for words,topic_names in terms:
   s=max([5 if w in t else 1 if w in content_text else 0 for w in words]+[2 if topic_names&set(tops) else 0])
   if not s:break
   score+=s;hit+= [w for w in words if w in content_text]+sorted(topic_names&set(tops))
  else:
   if len(parts)>1 and q in content_text:score+=3
   out.append({'path':note_path_value,'id':id_,'score':score,'terms':sorted(set(hit)),'topics':tops,**read_depth_level})
 if attachments:
  flat=[w for words,_ in terms for w in words]
  for p in material_files(root,'.txt'):
   t=norm(p.read_text(errors='replace', encoding='utf-8'))
   if all(any(w in t for w in words) for words,_ in terms):out.append({'path':str(p.relative_to(root)),'score':1,'material':'text attachment; the classification is in the source note'})
 return sorted(out,key=lambda x:(-x['score'],x['path']))
if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('query');ap.add_argument('--domain');ap.add_argument('--type');ap.add_argument('--topic',help='limit to a subdomain (part of the name is enough)')
 ap.add_argument('--min-check',choices=CHECK,help='only statements from sources with at least this check depth')
 ap.add_argument('--attachments',action='store_true');ap.add_argument('--reindex',action='store_true');args=ap.parse_args()
 rows=search(args.query,args.domain,args.type,args.attachments,topic_name=args.topic,rebuild=args.reindex,min_check=args.min_check)
 print(json.dumps({'scope':'the bank: title/aliases/metadata/body and the subdomains\' search words'+(' and text attachments' if args.attachments else '')+(f'; only statements with check depth at least {args.min_check}' if args.min_check else ''),'query':args.query,'results':rows,'empty_meaning':'Not found in the files searched; that does not prove absence.'},ensure_ascii=False,indent=2))
