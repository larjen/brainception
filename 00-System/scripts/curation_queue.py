#!/usr/bin/env python3
"""Show the curation queues and the next items in one queue. Changes nothing.

Queues: source-check (by check depth), duplicates, tensions, inbox and check-depth. The combined queue (--next ongoing) gathers every standard in
03-Bank/curation/standards.json and sorts by use, severity and age; --note <path> shows one note's open gaps,
so a note can be fixed before it is used. The combined queue's window shows at most each standard's night limit
(`night_limit` in the standards file; a standard read from the validation without one gets `night_limit_validation`)
and says how many items it held back per standard; --all shows every item. The check-depth queue is statements from sources that pieces, ideas, projects or the
owner's own notes (e.g. the counterpoint section) link to, but that have check_depth below context. Only Python and PyYAML.

  python3 00-System/scripts/curation_queue.py                      # numbers for all queues
  python3 00-System/scripts/curation_queue.py --next tensions   # the next items in a queue
  python3 00-System/scripts/curation_queue.py --next ongoing --validation v.json   # the combined queue, within the night limits
  python3 00-System/scripts/curation_queue.py --next ongoing --validation v.json --all   # every item, without the night limits
  python3 00-System/scripts/curation_queue.py --note 11-Claims/X.md --validation v.json   # one note's open gaps
"""
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
FOLDER_VALUE = NAMES.folder
from source_paths import source_notes
import argparse,collections,json,os,re,subprocess,sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from note_io import load
from depth_levels import check_of,check_rank,is_owners,needs_check_depth
R=Path(__file__).resolve().parents[2]
STANDARDS=R/term('03-Bank/curation/standards.json')
SEVERITY={NAMES.field('register_consequence',k):n for k,n in (('correctness',3),('owner-data',3),('traceability',2),('owner-time',1),('agent-time',1),('ergonomics',1))}
def notes(folder,kind_name=None):
 for p in sorted((source_notes(R) if folder==FOLDER_VALUE('sources') else (R/folder).glob('*.md'))):
  d,_=load(p.read_bytes().decode('utf-8'))
  if kind_name is None or d.get('type')==kind_name:yield p,d
def used_notes(claims,root=None):
 """Note name → the pieces, ideas, projects and owner's notes that link to it. Use decides first in the queues."""
 root=root or R
 use_count=collections.defaultdict(set)
 queue_candidates=[q for f in (FOLDER_VALUE('pieces'),FOLDER_VALUE('ideas'),FOLDER_VALUE('projects')) if (root/f).exists() for q in (root/f).rglob('*.md')]
 queue_candidates+=[q for q,d in claims if is_owners(d)]+(list((root/FOLDER_VALUE('own_words')).glob('*.md')) if (root/FOLDER_VALUE('own_words')).exists() else [])
 for q in queue_candidates:
  for ref in re.findall(r'\[\[([^\]|#]+)',q.read_text(encoding='utf-8')):
   stem=ref.split('/')[-1].removesuffix('.md')
   if stem!=q.stem:use_count[stem].add(q.relative_to(root).as_posix())
 return use_count
def used_statements(claims,root=None,use_count=None):
 """Statements from sources that pieces, ideas, projects or the owner's notes link to, and that have check_depth below context."""
 root=root or R
 weak={p.stem:(p,d) for p,d in claims if needs_check_depth(d) and check_rank(check_of(d))<check_rank(NAMES.field('check_depth', 'context'))}
 use_count={s:b for s,b in (use_count if use_count is not None else used_notes(claims,root)).items() if s in weak}
 return [{'note':weak[s][0].relative_to(root).as_posix(),'check_depth':check_of(weak[s][1]),'used_in':sorted(b)} for s,b in sorted(use_count.items(),key=lambda x:(-len(x[1]),x[0]))]
def is_own(d):
 """The owner's own and endorsed statements rest on own words, not a source, and are not counted in the source check."""
 return d.get('origin')==NAMES.field('origin', 'own') or bool(d.get('endorsement'))
def queues():
 tens=[(p,d) for p,d in notes(FOLDER_VALUE('tensions'),'tension')]
 claims=[(p,d) for folder,kind_name in [(FOLDER_VALUE('claims'),'claim'),(FOLDER_VALUE('opinions'),'opinion'),(FOLDER_VALUE('first_principles'),'first_principle')] for p,d in notes(folder,kind_name)]
 return {
  term('tensions'):[{'note':p.relative_to(R).as_posix(),'between':d.get('between')} for p,d in tens if d.get('status')==NAMES.field('status', 'candidate', 'tension')],
  term('inbox'):[{'note':p.relative_to(R).as_posix()} for p,d in notes(FOLDER_VALUE('inbox'),'inbox')],
  term('check-depth'):used_statements(claims),
  '_claims':claims,
 },collections.Counter(d.get('source_check','missing') for _,d in claims if not is_own(d)),collections.Counter(d.get('status') for _,d in tens)
def stem_of(path):return Path(str(path)).name.removesuffix('.md')
def night_limits(path=None):
 """Standard id → the most items one night takes from it. The numbers have one home, the standards file:
 `night_limit` on a standard, and `night_limit_validation` at the top for every standard read from the validation
 that has none of its own. A standard without a limit is not in the result. Raises ValueError on a limit that is
 not a whole number of at least 1, so a typing error does not silently lift a limit."""
 path=Path(path) if path else STANDARDS
 if not path.exists():return {}  # a new bank has registered no standards yet
 data=json.loads(path.read_text(encoding='utf-8'));default=data.get('night_limit_validation');out={}
 def whole(n,where):
  if isinstance(n,bool) or not isinstance(n,int) or n<1:raise ValueError('%s: %s must be a whole number of at least 1, not %r'%(path.name,where,n))
  return n
 if default is not None:whole(default,'night_limit_validation')
 for s in data.get('standards',[]):
  n=s.get('night_limit',default if str(s.get('source','')).split(':',1)[0]==term('validation') else None)
  if n is not None:out[s['id']]=whole(n,'night_limit of %s'%s.get('id'))
 return out
def night_window(entries,limits,limit=None,show_all=False):
 """The window of the combined queue one night works from: the sorted items, at most each standard's night limit,
 then at most `limit` items. Returns (items, held_back), where held_back is standard → the number of its items left
 out because of the night limit. show_all gives every item and holds nothing back."""
 taken=collections.Counter();held=collections.Counter();shown=[]
 for x in entries:
  cap=None if show_all else limits.get(x.get('standard'))
  if cap is not None and taken[x['standard']]>=cap:held[x['standard']]+=1;continue
  taken[x['standard']]+=1;shown.append(x)
 return (shown if limit is None else shown[:limit]),dict(held)
def standard_items(q,validation_path=None,run_value=None):
 """Every standard's open items as {standard, consequence, skill, note, others, detail}. run_value: source-check/duplicates
 (they run other scripts) are included only when given, or fetched in main."""
 # A new bank has registered no standards yet.
 std=json.loads(STANDARDS.read_text(encoding='utf-8'))['standards'] if STANDARDS.exists() else []
 val=json.loads(Path(validation_path).read_text(encoding='utf-8')) if validation_path else {}
 run_value=run_value or {}
 result_out=[]
 for s in std:
  category_name,name_text=s['source'].split(':',1)
  base=dict(standard=s['id'],consequence=s['consequence'],skill=s['skill'])
  if category_name==term('validation'):
   for line_text in val.get(name_text,[]):
    note_path_value=line_text.split(': ',1)[0];result_out.append(dict(base,note=note_path_value,detail=line_text.split(': ',1)[-1]))
  elif name_text==term('source-check'):
   for x in run_value.get(term('source-check'),[]):result_out.append(dict(base,note=x['source'],detail='%s statements below context, %s unchecked'%(x.get('below_context'),x.get('unchecked_claims'))))
  elif name_text==term('duplicates'):
   for g in run_value.get(term('duplicates'),[]):result_out.append(dict(base,note=g['notes'][0],others=g['notes'][1:],detail='; '.join(g.get('basis',[]))))
  else:
   for x in q.get(name_text,[]):
    note=x.get('note')
    result_out.append(dict(base,note=note,others=[],
                   detail=x.get('field') or x.get('check_depth') or x.get('between') or ''))
 return result_out
def name_index(root):
 """File name → the notes in the bank with that name. Hidden folders are skipped; nothing is opened."""
 found=collections.defaultdict(list)
 for folder,subfolders,files in os.walk(root):
  subfolders[:]=[s for s in subfolders if not s.startswith('.')]
  for f in files:
   if f.endswith('.md'):found[f].append(Path(folder)/f)
 return found
UNKNOWN_AGE='9999'  # sorts after every date: a note whose age cannot be read does not go ahead of the oldest
def ongoing_items(q,validation_path=None,run_value=None,root=None):
 """The combined queue: use first, then severity, then age (oldest updated first). A validator line names only the
 note's file; it is resolved to the note's path when exactly one note in the bank carries that name, so the item
 gets its real age instead of going first. An item whose age cannot be read comes last among its equals."""
 root=root or R
 use_count=used_notes(q['_claims'],root)
 entries=standard_items(q,validation_path,run_value)
 age_of={};names=None
 for x in entries:
  ref=str(x['note'])
  if '/' not in ref and not (root/ref).is_file():
   if names is None:names=name_index(root)
   hits=names.get(ref,[])
   if len(hits)==1:x['note']=hits[0].relative_to(root).as_posix()
  if x['note'] not in age_of:
   try:age_of[x['note']]=str(load((root/str(x['note'])).read_bytes().decode('utf-8'))[0].get('updated') or '') or UNKNOWN_AGE
   except Exception:age_of[x['note']]=UNKNOWN_AGE
  x['used_in']=sorted(set().union(*[use_count.get(stem_of(n),set()) for n in [x['note']]+list(x.get('others') or [])]))
 return sorted(entries,key=lambda x:(-len(x['used_in']),-SEVERITY.get(x['consequence'],1),age_of.get(x['note'],UNKNOWN_AGE)))
def note_gaps(q,note_path_value,validation_path=None,run_value=None):
 """Open gaps for one note, also where the note is another item's goal (a duplicate group's other notes)."""
 s=stem_of(note_path_value)
 return [x for x in standard_items(q,validation_path,run_value) if stem_of(x['note'])==s or s in [stem_of(m) for m in x.get('others') or []]]
def main():
 ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
 ap.add_argument('--next',choices=[term('tensions'),term('inbox'),term('check-depth'),term('ongoing')]);ap.add_argument('--limit',type=int,default=10)
 ap.add_argument('--all',action='store_true',help='with --next for the combined queue: show every item, without the night limit per standard')
 ap.add_argument('--note',help="show one note's open gaps in every standard");ap.add_argument('--validation',help='saved validate.py output (citation_gaps, relation_gaps)')
 a=ap.parse_args();q,checks,tension_stat=queues()
 run=lambda s,*arg:json.loads(subprocess.run([sys.executable,str(R/'00-System/scripts'/s),*arg],capture_output=True,text=True, encoding='utf-8',check=True).stdout)
 if a.next==term('ongoing') or a.note:
  source_item=not a.note or a.note.startswith(FOLDER_VALUE('sources') + '/')  # the source check queue holds only sources; skip it for other notes
  run_value={term('source-check'):run('source_check_queue.py','--limit','1000')['next'] if source_item else [],term('duplicates'):run('find_duplicates.py')['groups']}
  if a.note:print(json.dumps(note_gaps(q,a.note,a.validation,run_value),ensure_ascii=False,indent=2));return
  limits=night_limits();items,held=night_window(ongoing_items(q,a.validation,run_value),limits,None if a.all else a.limit,a.all)
  print(json.dumps({'items':items,'night_limits':limits,'held_back_by_night_limit':held},ensure_ascii=False,indent=2));return
 if a.next:print(json.dumps(q[a.next][:a.limit],ensure_ascii=False,indent=2));return
 kk=run('source_check_queue.py')
 print(json.dumps({term('source-check'):{'claims':dict(checks),term('check-depth'):kk['claims_by_check_depth'],'sources_by_read_depth':kk['sources_by_read_depth'],'sources_waiting':kk['sources_waiting']},
  term('duplicates'):{'candidate_groups':run('find_duplicates.py')['candidates']},
  term('tensions'):dict(tension_stat),term('inbox'):len(q[term('inbox')]),term('check-depth'):len(q[term('check-depth')])},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
