#!/usr/bin/env python3
"""Classify subject notes against the subdomains in 00-System/Theme structure.md.

  python3 00-System/scripts/classify_notes.py --queue [--type claim] [--limit 100]   shows unclassified notes with suggestions
  python3 00-System/scripts/classify_notes.py --apply decisions.json --actor-file actor.json [--log "<log>"] [--owner-present]
      writes decisions {path: [subdomain, ...]}; the actor file (traces.py new) gives agent, model and log
  python3 00-System/scripts/classify_notes.py --status <source note> --actor-file actor.json [--log "<log>"]
      only raises an already classified source from unprocessed to processed when the requirements are met

The owner's notes (origin own, endorsement, own_words) are marked `owned_by_owner` in the queue and counted in
`owner_notes`. --apply refuses them without --owner-present: without the owner nothing in the owner's notes is changed,
and the night check reports it as a breach.

The suggestions rest on keywords only and are an aid; the agent decides each note from its text.
--apply raises a source from unprocessed to processed when it has a reading edition and materials, and at least one
statement has it in sources; otherwise `source_status` shows what is missing. So classify the source after its statements.
"""
import argparse,json,re,sys,unicodedata
from datetime import date
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
FOLDER_VALUE = NAMES.folder
from source_paths import career_source, source_notes
import yaml
ROOT=Path(__file__).resolve().parents[2]
SUBJECT_FOLDERS={'source':FOLDER_VALUE('sources'),'claim':FOLDER_VALUE('claims'),'first_principle':FOLDER_VALUE('first_principles'),'opinion':FOLDER_VALUE('opinions'),'tension':FOLDER_VALUE('tensions'),'own_words':FOLDER_VALUE('own_words')}
def norm(s):return unicodedata.normalize('NFC',s).casefold()
def split(text):
 _,fm,body=text.split('---',2);return fm,body
def subdomains(root=ROOT):
 out={}
 for p in (root/FOLDER_VALUE('topics')).glob('*.md'):
  fm,_=split(p.read_text(encoding='utf-8'));d=yaml.safe_load(fm) or {}
  if d.get('kind')==NAMES.field('kind','subdomain','topic'):out[p.stem]={'domain':d['domains'][0],'keywords':list(dict.fromkeys([norm(w) for w in d.get('keywords',[])]+[norm(p.stem)]))}  # each word once
 return out
def is_owners(d):return d.get('origin')==NAMES.field('origin','own') or bool(d.get('endorsement')) or d.get('type')=='own_words'
def classified(d,result_out):return any(str(t).strip('[]') in result_out for t in d.get('topics') or [])
OWNER_LINE=NAMES.pattern('owner_line')  # the line the skill opinions puts first in the owner's notes
AGENT_SECTIONS=tuple('## '+NAMES.heading(k) for k in ('counterpoint','history_documentation','source_check','triage','links','sources','citation','read_source','navigation','opinions','overview'))+('## '+NAMES.text('merge_heading'),)
AGENT_SECTIONS+=tuple('## '+NAMES.heading(k) for k in ('related_notes','origin_section'))
def content_text(body):
 keep=[];skip=False
 for l in body.split('\n'):
  if l.startswith('## '):skip=l.startswith(AGENT_SECTIONS)
  if not skip and not OWNER_LINE.match(l):keep.append(l)
 text='\n'.join(keep)
 # link and file targets are the publisher's and the format's words, not the content's
 text=re.sub(r'\]\(<[^>]*>\)|\]\([^)]*\)',']',text)
 return re.sub(r'https?://\S+','',text)
def reading_text(p,body):
 """a source is judged on the source note's summary plus the reading edition, not on the citation."""
 r=p.parent/(NAMES.file('reading_edition')+'.md')
 if not r.exists():return body
 rb=r.read_text(encoding='utf-8');rb=rb.split('---',2)[2] if rb.startswith('---\n') else rb
 return body+'\n## \n'+rb  # an empty new heading, so the previous section's skip no longer applies
SHORT=5  # keywords under five characters match as whole words; longer ones also as the start of a word (inflections)
def hits(w,text):return len(re.findall(r'(?<!\w)'+re.escape(w)+(r'(?!\w)' if len(w)<SHORT else ''),text))
def suggestion_list(title,body,result_out,n=3):
 t,b=norm(title),norm(content_text(body))[:4000];s={}
 for name,u in result_out.items():
  sc=sum(3*min(hits(w,t),1)+min(hits(w,b),3) for w in u['keywords'])
  if sc:s[name]=sc
 return sorted(s,key=lambda k:-s[k])[:n]
def queue_rows(kind_name=None,limit=100,root=ROOT):
 result_out=subdomains(root);rows=[]
 for t,folder in SUBJECT_FOLDERS.items():
  if kind_name and t!=kind_name:continue
  for p in sorted((source_notes(root) if folder==FOLDER_VALUE('sources') else (root/folder).glob('*.md'))):
   fm,body=split(p.read_text(encoding='utf-8'));d=yaml.safe_load(fm) or {}
   if classified(d,result_out):continue
   if career_source(d):continue  # career sources are not classified against subdomains
   # The career domain has no subdomains, so a source there (e.g. a diploma or a reference letter that is only
   # evidence for a career note) cannot be classified: a faithful copy of the career needs no subdomains.
   if NAMES.field('domain','career') in (d.get('domains') or []):continue
   lead=re.sub(r'\s+',' ',re.sub(r'^#.*$','',content_text(body),count=1,flags=re.M)).strip()[:220]
   rows.append({'path':str(p.relative_to(root)),'title':p.stem,'text':lead,'suggestions':suggestion_list(p.stem,reading_text(p,body),result_out)})
   if is_owners(d):rows[-1]['owned_by_owner']=True
 return rows[:limit],len(rows)
STATEMENT=(FOLDER_VALUE('claims'),FOLDER_VALUE('opinions'),FOLDER_VALUE('first_principles'))
def connected(root,p):
 """true when at least one statement has the source in sources. A link with a path is compared on the path, a short link on the title."""
 rel=str(p.relative_to(root).with_suffix(''))
 for f in STATEMENT:
  for q in (root/f).glob('*.md') if (root/f).exists() else []:
   t=q.read_text(encoding='utf-8')
   if p.stem not in t:continue
   try:d=yaml.safe_load(split(t)[0]) or {}
   except Exception:continue
   for s in d.get('sources') or []:
    m=str(s).strip("[]'").split('|')[0].split('#')[0]
    m=m[:-3] if m.endswith('.md') else m
    if (m==rel) if '/' in m else (m==p.stem):return True
 return False
def status_gaps(root,p,d):
 """what is missing before a classified source is processed (created, classified and linked, Ontology)."""
 missing_items=[]
 if not (p.parent/(NAMES.file('reading_edition')+'.md')).exists():missing_items.append('no reading edition in the source folder')
 if not d.get('materials'):missing_items.append('no materials in the source note')
 if not connected(root,p):missing_items.append('no statement points to the source')
 return missing_items
def add_event(fm,ev):
 """The front matter text with one more ai_history entry, written without reformatting the rest."""
 blk=yaml.safe_dump([ev],allow_unicode=True,sort_keys=False,width=1000).rstrip('\n')
 if re.search(r'^ai_history:[ \t]*\[\][ \t]*$',fm,re.M):fm=re.sub(r'^ai_history:[ \t]*\[\][ \t]*$',lambda m:'ai_history:\n'+blk,fm,count=1,flags=re.M)
 elif re.search(r'^ai_history:[ \t]*$',fm,re.M):
  ls=fm.split('\n');i=next(k for k,l in enumerate(ls) if l.startswith('ai_history:'));j=i+1
  while j<len(ls) and ls[j].startswith(('- ','  ')):j+=1
  ls[j:j]=blk.split('\n');fm='\n'.join(ls)
 else:fm=fm.rstrip('\n')+'\nai_history:\n'+blk+'\n'
 yaml.safe_load(fm)
 return fm
def raise_status(rel,log,actor,root=ROOT):
 """Raise one classified source from unprocessed to processed when it is created, classified and linked, without
 touching its topics. Returns the line for source_status."""
 root=root.resolve();p=(root/rel).resolve()
 try:rel=p.relative_to(root).as_posix()
 except ValueError:raise SystemExit(f'{rel}: the note is outside the bank')
 if not p.is_file():raise SystemExit(f'{rel}: the note does not exist')
 fm,body=split(p.read_text(encoding='utf-8'));d=yaml.safe_load(fm) or {}
 from_value,to_value=NAMES.field('status','unprocessed','source'),NAMES.field('status','processed','source')
 if d.get('type')!='source':raise SystemExit(f'{rel}: --status takes a source note')
 if d.get('status')!=from_value:return f'{rel}: status is {d.get("status")}; nothing to raise'
 missing_items=([] if classified(d,subdomains(root)) or career_source(d) else ['no topics; classify it with --apply'])+status_gaps(root,p,d)
 if missing_items:return f'{rel}: status stays {from_value} ({"; ".join(missing_items)})'
 today=date.today().isoformat()
 fm=re.sub(r'^status: '+re.escape(from_value)+r'[ \t]*$','status: '+to_value,fm,count=1,flags=re.M)
 fm=re.sub(r"^updated: .*$",f"updated: '{today}'",fm,count=1,flags=re.M)
 fm=add_event(fm,dict(date=today,action=term('relations'),note_id=d.get('id'),**actor,scope=[NAMES.text('classify_scope_status',from_value=from_value,to_value=to_value)],log=f'[[{log}]]'))
 p.write_text('---'+fm+('' if fm.endswith('\n') else '\n')+'---'+body,encoding='utf-8')
 return f'{rel}: status set to {to_value}'
def apply(decisions,log,actor,root=ROOT,basis_text=NAMES.text('classify_default_basis'),report_data=None,owner_present=False):
 """Write the topics. A source with status unprocessed is raised to processed when it is created (reading edition and materials),
 classified and linked; otherwise the status stays, and the reason goes into report_data."""
 result_out=subdomains(root);today=date.today().isoformat();n=0
 report_data=[] if report_data is None else report_data
 # Everything is checked before anything is written, so a refused note leaves no half-applied decisions file.
 for rel,names in decisions.items():
  bad=[x for x in names if x not in result_out]
  if bad or not 1<=len(names)<=3:raise SystemExit(f'{rel}: invalid subdomains {bad or names}')
  if not (root/rel).is_file():raise SystemExit(f'{rel}: the note does not exist')
  if not owner_present and is_owners(yaml.safe_load(split((root/rel).read_text(encoding='utf-8'))[0]) or {}):
   raise SystemExit(f"{rel}: the owner's note is not classified without the owner; leave it in the queue and list it for the owner, or run with --owner-present when the owner takes part")
 for rel,names in decisions.items():
  bad=[x for x in names if x not in result_out]
  if bad or not 1<=len(names)<=3:raise SystemExit(f'{rel}: invalid subdomains {bad or names}')
  p=root/rel;fm,body=split(p.read_text(encoding='utf-8'));d=yaml.safe_load(fm) or {}
  doms=list(dict.fromkeys(result_out[x]['domain'] for x in names))
  old=[str(t).strip('[]') for t in d.get('topics') or []]
  lines=fm.split('\n')
  def setlist(key,vals,after):
   nonlocal lines
   i=next((k for k,l in enumerate(lines) if l.startswith(key+':')),None)
   block=[key+':']+[f'- {v}' for v in vals]
   if i is not None:
    j=i+1
    while j<len(lines) and lines[j].startswith(('- ','  ')):j+=1
    lines[i:j]=block
   else:
    k=next((k for k,l in enumerate(lines) if l.startswith(after+':')),None)
    if k is None:k=len(lines)-1
    else:
     k+=1
     while k<len(lines) and lines[k].startswith(('- ','  ')):k+=1
    lines[k:k]=block
  setlist('domains',doms,'domains')
  setlist('topics',[f"'[[{x}]]'" for x in names],'domains')
  fm='\n'.join(lines)
  fm=re.sub(r"^updated: .*$",f"updated: '{today}'",fm,count=1,flags=re.M)
  scope=[NAMES.text('classify_scope',topic_names=", ".join(names),basis_text=basis_text)+(NAMES.text('classify_scope_replaces',old_names=", ".join(old)) if old else '')]
  from_value,to_value=NAMES.field('status','unprocessed','source'),NAMES.field('status','processed','source')
  if d.get('type')=='source' and d.get('status')==from_value:
   missing_items=status_gaps(root,p,d)
   if missing_items:report_data.append(f'{rel}: status stays {from_value} ({"; ".join(missing_items)})')
   else:
    fm=re.sub(r'^status: '+re.escape(from_value)+r'[ \t]*$','status: '+to_value,fm,count=1,flags=re.M)
    scope.append(NAMES.text('classify_scope_status',from_value=from_value,to_value=to_value))
    report_data.append(f'{rel}: status set to {to_value}')
  ev=dict(date=today,action=term('relations'),note_id=d.get('id'),**actor,scope=scope,log=f'[[{log}]]')
  fm=add_event(fm,ev)
  p.write_text('---'+fm+('' if fm.endswith('\n') else '\n')+'---'+body, encoding='utf-8');n+=1
 return n
if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('--queue',action='store_true');ap.add_argument('--type');ap.add_argument('--limit',type=int,default=100)
 ap.add_argument('--apply');ap.add_argument('--status',help='a classified source note; only its status is raised when the requirements are met');ap.add_argument('--owner-present',action='store_true',help="the owner takes part in this session, so the owner's notes may be classified");ap.add_argument('--log');ap.add_argument('--basis',default=NAMES.text('classify_default_basis'));ap.add_argument('--actor-file',help='actor file from traces.py new; gives agent, model and log');a=ap.parse_args()
 if a.apply or a.status:
  # The model and its evidence come from the session's actor file, never from a fixed value.
  if not a.actor_file:sys.exit('--actor-file is required: the actor file from traces.py new gives agent, model and log')
  act=json.load(open(a.actor_file,encoding='utf-8'));actor={k:act[k] for k in ('agent','model','model_version','model_id','evidence')}
  a.log=a.log or act['log'][2:-2]
  if a.status:
   print(json.dumps({'classified':0,'source_status':[raise_status(a.status,a.log,actor)]},ensure_ascii=False,indent=1));sys.exit(0)
  report_data=[];n=apply(json.loads(Path(a.apply).read_text(encoding='utf-8')),a.log,actor,basis_text=a.basis,report_data=report_data,owner_present=a.owner_present)
  print(json.dumps({'classified':n,'source_status':report_data},ensure_ascii=False,indent=1))
 else:
  rows,total=queue_rows(a.type,10**9);owners=sum(1 for r in rows if r.get('owned_by_owner'));rows=rows[:a.limit];print(json.dumps({'unclassified':total,'owner_notes':owners,'shown':len(rows),'notes':rows},ensure_ascii=False,indent=1))
