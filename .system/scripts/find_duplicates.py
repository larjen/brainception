#!/usr/bin/env python3
"""Find candidates for duplicate notes. Changes nothing; identity must still be verified.

Groups notes that share a name (without a hash suffix such as » (1a2b3c4d)«), a URL or an original PDF. Only Python and PyYAML.

  python3 .system/scripts/find_duplicates.py                 # all types
  python3 .system/scripts/find_duplicates.py --type person   # only people
  python3 .system/scripts/find_duplicates.py --include-reviewed  # also show settled decisions
  python3 .system/scripts/find_duplicates.py --decide A.md B.md --reason "<why they are not duplicates>" --log "[[<log>]]" [--date <YYYY-MM-DD>]

A URL is a basis only when it points at one document. An address without a path, or with only a path every visitor
shares (a feed, a home page, an index page; GENERIC_PATHS), identifies no single document: a printout of a feed carries
the feed's address in its footer, whatever post it shows. Such notes are still grouped by name or original, and
the result names them under `urls_not_identifying`.

--decide records that a group of candidates has been read and is not duplicates. The notes must be exactly the
members of one candidate group; the decision is bound to their ids and the group's basis, so it hides that group until its
membership or basis changes. It is the only way a decision is written; the register is not edited by hand.
"""
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
UNKNOWN = NAMES.field('marker', 'unknown')  # the marker for unknown in the bank's language
FOLDER_VALUE = NAMES.folder
from source_paths import source_notes
import argparse,collections,datetime,hashlib,json,re,sys,unicodedata
from urllib.parse import parse_qsl,urlencode,urlsplit,urlunsplit
sys.path.insert(0,str(Path(__file__).resolve().parent))
from note_io import load
R=Path(__file__).resolve().parents[2]
FOLDERS=[FOLDER_VALUE('sources'),FOLDER_VALUE('claims'),FOLDER_VALUE('tensions'),FOLDER_VALUE('people'),FOLDER_VALUE('organizations'),FOLDER_VALUE('opinions'),FOLDER_VALUE('first_principles'),FOLDER_VALUE('products'),FOLDER_VALUE('topics')]
DECISIONS=term('00-Settings/curation/duplicate-rulings.json')
GENERATED_BLOCK=re.compile(r'\n*<!-- (\w+):start -->.*?<!-- \1:end -->\n?',re.S)
TRACE_FIELDS=('updated','ai_history','history','evidence_file','read_depth','read_scope','read_date','check_depth')

def content_signature(data, body):
 """Bind the decision to the content; new check traces do not change the identity.

 Read and check depth say how thoroughly the note was read or checked, not what it is.
 Otherwise a change of depth would reopen settled groups."""
 metadata={k:v for k,v in data.items() if k not in TRACE_FIELDS}
 body=GENERATED_BLOCK.sub('',body)  # generated sections (e.g. opinion_overview.py) are navigation, not content
 from navigation import without_generated
 body=without_generated(body)  # type line and navigation from navigation.py; unchanged without them
 payload=json.dumps({'metadata':metadata,'body':body},ensure_ascii=False,sort_keys=True,default=str)
 return hashlib.sha256(payload.encode('utf-8')).hexdigest()

def partition_reviewed(groups, notes, decisions):
 """Hide only exactly the assessed group: the same members (id) and the same basis.

 the decision is bound to the members' ids and the basis, not to the whole content. Changed content does
 not reopen; if a change makes the notes duplicates, a new basis appears (e.g. the same URL or original), and then
 the group reopens. content_sha256 is still saved as a trace of what was assessed, and its keys are the members' ids."""
 active,reviewed=[],[]
 for group in groups:
  members=[notes[path] for path in group['notes']]
  ids=[d.get('id') for d,_ in members]
  match=None
  if len(set(ids))==len(ids) and all(ids):
   for decision in decisions:
    if (decision.get('outcome')==term('not-duplicates')
        and sorted(decision.get('basis',[]))==sorted(group['basis'])
        and sorted((decision.get('content_sha256') or {}).keys())==sorted(ids)):
     match=decision
     break
  if match:
   reviewed.append(dict(group,decision=match))
  else:
   active.append(group)
 return active,reviewed
def norm(s):return unicodedata.normalize('NFC',s).casefold().strip()
def url_key(u):
 # Tracking parameters are removed; other parameters such as YouTube's ?v= are part of the address.
 x=urlsplit(u.strip());q=[(k,v) for k,v in parse_qsl(x.query) if not k.startswith('utm_') and k not in ('ab','rcm','trk')]
 return urlunsplit((x.scheme,x.netloc.lower(),x.path.rstrip('/'),urlencode(q),''))
# Paths that every visitor of a site shares, so the address says where the reader stood, not which document it was.
# One table for all sites; add a path here, not as a condition elsewhere.
GENERIC_PATHS=('','/feed','/home','/index.html','/index.htm','/index.php')
def generic_url(u):
 """True when the address identifies no single document: no path or a shared path, and no parameter left.

 A parameter that survives url_key, such as YouTube's ?v=, makes the address specific again."""
 x=urlsplit(url_key(u))
 return not x.query and x.path.casefold() in GENERIC_PATHS
def urls_not_identifying(notes):
 """The notes whose URL was left out as a basis, per address, so the omission can be seen."""
 found=collections.defaultdict(list)
 for rel,(d,_) in sorted(notes.items()):
  url=str(d.get('url') or '')
  if url.startswith('http') and generic_url(url):found[url_key(url)].append(rel)
 return dict(found)
def find_candidates(root=R, kind_name=None):
 keys=collections.defaultdict(set);notes={}
 for folder in FOLDERS:
  for p in (source_notes(root) if folder==FOLDER_VALUE('sources') else (root/folder).glob('*.md')):
   d,body=load(p.read_bytes().decode('utf-8'))
   if kind_name and d.get('type')!=kind_name:continue
   rel=p.relative_to(root).as_posix();note_type=d.get('type');notes[rel]=(d,body)
   # A name clash may have been given a suffix such as » (1a2b3c4d)«.
   keys[(term('name'),note_type,norm(re.sub(r' \([0-9a-f]{8}\)$','',p.stem)))].add(rel)
   url=str(d.get('url') or '')
   if url.startswith('http') and not generic_url(url):keys[('url',note_type,url_key(url))].add(rel)
   for m in d.get('materials') or []:
    if m.get('kind')==term('original-file'):keys[('original',note_type,m.get('path'))].add(rel)
 groups={}
 for (basis,kind_name,val),members in keys.items():
  if len(members)>1:groups.setdefault(tuple(sorted(members)),[]).append(basis+': '+str(val))
 out=[{'type':notes[n[0]][0].get('type'),'notes':list(n),'basis':b} for n,b in sorted(groups.items())]  # the members share a type (it is part of every key)
 return out,notes

def read_registry(root):
 path=root/DECISIONS
 registry=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'format':term('duplicate-rulings-v1'),'groups':[]}
 if registry.get('format')!=term('duplicate-rulings-v1') or not isinstance(registry.get('groups'),list):
  raise ValueError('Invalid register of duplicate decisions: '+str(path))
 return path,registry

def decide(root, paths, reason, log, date_text):
 """Record »not duplicates« for exactly one candidate group. Everything is checked before the register is written."""
 reason=' '.join((reason or '').split())
 if not reason:raise SystemExit('--decide needs --reason: what separates the notes.')
 if not re.fullmatch(r'\[\[[^\[\]\n]+\]\]',log or ''):raise SystemExit('--decide needs --log as a wikilink to the log from write-log.')
 if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',date_text):raise SystemExit('--date must be YYYY-MM-DD.')
 wanted=[]
 for x in paths:
  q=(root/x).resolve()
  if not q.is_file():raise SystemExit('Does not exist: '+str(x))
  wanted.append(q.relative_to(root.resolve()).as_posix())
 groups,notes=find_candidates(root)
 group=next((g for g in groups if sorted(g['notes'])==sorted(wanted)),None)
 if group is None:
  near=[g['notes'] for g in groups if set(g['notes'])&set(wanted)]
  raise SystemExit('The notes are not exactly one candidate group; a decision covers the whole group.'+(' Groups that hold one of them: '+json.dumps(near,ensure_ascii=False) if near else ' No candidate group holds any of them.'))
 ids=[notes[n][0].get('id') for n in group['notes']]
 if not all(ids) or len(set(ids))!=len(ids):raise SystemExit('The notes need distinct ids before a decision can be bound to them.')
 path,registry=read_registry(root)
 if partition_reviewed([group],notes,registry['groups'])[1]:raise SystemExit('The group already has a decision; nothing written.')
 entry={'group':max([g.get('group',0) for g in registry['groups'] if isinstance(g.get('group'),int)],default=0)+1,'basis':group['basis'],
        'outcome':term('not-duplicates'),'reason':reason,'date':date_text,'log':log,
        'content_sha256':{notes[n][0]['id']:content_signature(*notes[n]) for n in group['notes']}}
 registry['groups'].append(entry)
 path.parent.mkdir(parents=True,exist_ok=True)
 path.write_text(json.dumps(registry,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 return entry

def main():
 ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
 ap.add_argument('--type');ap.add_argument('--include-reviewed',action='store_true')
 ap.add_argument('--decide',nargs='+',metavar='NOTE',help='record that exactly these notes, one whole candidate group, are not duplicates')
 ap.add_argument('--reason');ap.add_argument('--log');ap.add_argument('--date',default=datetime.date.today().isoformat())
 a=ap.parse_args()
 if a.decide:
  entry=decide(R,a.decide,a.reason,a.log,a.date)
  print(json.dumps({'recorded':entry,'register':DECISIONS},ensure_ascii=False,indent=2));return
 groups,notes=find_candidates(R,kind_name=a.type)
 path,registry=read_registry(R)
 active,reviewed=partition_reviewed(groups,notes,registry['groups'])
 result={'candidates':len(active),'groups':active,'raw_candidates':len(groups),'reviewed':len(reviewed),
         'note':'Only unresolved candidates are in the queue. Settled groups reopen when membership or basis changes.'}
 left_out=urls_not_identifying(notes)
 if left_out:result['urls_not_identifying']=left_out;result['urls_not_identifying_note']='These addresses point at a feed or a front page, not at one document, and are not a basis for a group. The notes are still grouped by name or original.'
 if a.include_reviewed:result['reviewed_groups']=reviewed
 print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
