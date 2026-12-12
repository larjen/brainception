#!/usr/bin/env python3
"""Merge duplicate notes into one, so every origin is kept (AGENTS.md).

The kept note inherits the duplicate's materials, ai_history, aliases, domains and relations, and its content is
appended under a merged section (»Merged«). All links to the duplicate then point to the kept note, and the
duplicate is deleted. Python and PyYAML only.

Links are redirected in every form: wikilinks by file name, wikilinks with the path from the bank's root
(with or without .md, an alias or a #heading), links that YAML has folded over two lines in front matter, and Markdown
links with a relative path. The lines
under `scope:` in ai_history say what was done at the time and are left as they are. Before anything is written, the
relations are checked against the kept note's type: a relation that pointed to the duplicate must be allowed to point to
the kept note, and the kept note's own relations, the inherited ones included, must be allowed from its type. If one is
not, nothing is written; change the relation first.

  python3 00-System/scripts/merge_notes.py KEEP.md DUPLICATE.md [DUPLICATE.md ...]          # dry run
  python3 00-System/scripts/merge_notes.py KEEP.md DUPLICATE.md --apply --reason "…"
  python3 00-System/scripts/merge_notes.py SOURCE.md FIGURE.md --only-origin --apply --reason "…"

--only-origin moves materials and ai_history, e.g. when a note is not a separate entity but belongs to a
source. Identity must be verified before merging.

The dry run lists every file whose links would be redirected. Some of them are closed without the owner: the
owner's own notes (origin own, endorsement, own words), everything in 00-System/ and 03-Bank/, the templates and the career branch,
the same files check_maintenance.py reports as a breach after a night. If the kept note, a duplicate or a file to be
relinked is one of them, --apply is refused unless --owner-present says the owner is in the session; nothing is written.
"""
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder, value and text names in the bank's language (bank_schema)
UNKNOWN = NAMES.field('marker', 'unknown')  # the marker for unknown in the bank's language
SOURCES = '## ' + NAMES.heading('sources')
import argparse,datetime,posixpath,re,sys,unicodedata
from urllib.parse import quote,unquote
sys.path.insert(0,str(Path(__file__).resolve().parent))
from note_io import load,dump
R=Path(__file__).resolve().parents[2]
LISTS=['materials','ai_history']
SKIP={'id','type','origin','method','created','updated','status','kind','title'}
def nfc(s):return unicodedata.normalize('NFC',s)
def read(p):return load(p.read_bytes().decode('utf-8'))
def uniq(xs):
 out=[]
 for x in xs:
  if x not in out:out.append(x)
 return out
def merge(keep,dups,origin_only,reason,today):
 from navigation import before_navigation,without_generated
 meta,body=read(keep);extra=[]
 for d in dups:
  dm,db=read(d)
  for k in LISTS:
   if dm.get(k):meta[k]=uniq((meta.get(k) or [])+dm[k])
  # The kept note must not link to itself or to the deleted note.
  for k,v in list(meta.items()):
   if isinstance(v,list) and any(x=='[['+d.stem+']]' for x in v):
    meta[k]=[x for x in v if x!='[['+d.stem+']]']
    if not meta[k]:del meta[k]
  if origin_only:
   extra.append(NAMES.text('merge_origin_moved',title_text=d.stem,id=dm.get('id'),type=dm.get('type'),date_text=today,reason_text=reason))
   continue
  if dm.get('type')!=meta.get('type'):raise SystemExit('Different type: %s / %s. Use --only-origin.'%(keep.name,d.name))
  meta['aliases']=uniq((meta.get('aliases') or [])+[d.stem]+(dm.get('aliases') or []))
  if meta.get('domains') or dm.get('domains'):meta['domains']=uniq((meta.get('domains') or [])+(dm.get('domains') or []))
  for k,v in dm.items():
   if k in SKIP or k in LISTS or k in ('aliases','domains'):continue
   if isinstance(v,list):meta[k]=uniq((meta.get(k) or [])+v)
   elif k not in meta or meta[k] in (None,'',UNKNOWN):meta[k]=v
  # An inherited relation must not make the kept note point to itself.
  for k,v in list(meta.items()):
   if k!='aliases' and isinstance(v,list) and '[['+keep.stem+']]' in v:
    meta[k]=[x for x in v if x!='[['+keep.stem+']]']
    if not meta[k]:del meta[k]
  # The duplicate's type line and navigation are generated, not written; the kept note has its own.
  db=without_generated(db)
  # Keep the duplicate's text, but without the title.
  text='\n'.join(db.strip().split('\n')[1:]).strip()
  source_items=[l for l in db.split('\n'+SOURCES,1)[1].split('\n## ')[0].split('\n') if l.startswith('- ')] if '\n'+SOURCES in db else []
  if text and text!=d.stem and not text.startswith(SOURCES):extra.append(NAMES.text('merge_from',title_text=d.stem,text_value=text.split('\n'+SOURCES)[0].strip()))
  for section,items in ((SOURCES,source_items),):
   new=[x for x in items if x not in body]
   if not new:continue
   if '\n'+section+'\n' in body:
    head,rest=body.split('\n'+section+'\n',1);rl=rest.split('\n');i=0
    while i<len(rl) and (rl[i].startswith('- ') or not rl[i].strip()):i+=1
    block=[x for x in rl[:i] if x.strip()]+new
    body=head+'\n'+section+'\n\n'+'\n'.join(block)+'\n'+('\n'+'\n'.join(rl[i:]) if rl[i:] else '')
   else:body=body.rstrip()+'\n\n'+section+'\n\n'+'\n'.join(new)+'\n'
 head='## '+NAMES.text('merge_heading')+' – '+today
 sect=head+'\n\n'+'\n\n'.join(extra)+'\n' if extra else ''
 if not origin_only:sect=(sect or head+'\n')+'\n'+NAMES.text('merge_reason',reason_text=reason)+'\n'
 if sect:body=before_navigation(body,sect)  # above the navigation, which always comes last
 meta['updated']=today
 return dump(meta,body)
def linking_files():return list(R.glob('[0-9]*/**/*.md'))
def unfold(t):return re.sub(r'\n[ \t]+',' ',t)  # YAML folds a long quoted string: a line break with indentation is one space
def rel_path(p):return nfc(p.relative_to(R).with_suffix('').as_posix())
def candidates(dups):
 """The notes whose text names one of the duplicates, read once; relink and the relation check look only at these."""
 words=[w for d in dups for w in (nfc(d.stem),quote(nfc(d.stem)))];out=[]
 for p in linking_files():
  t=unfold(nfc(p.read_bytes().decode('utf-8')))
  if any(w in t for w in words):out.append(p)
 return out
def link_target(ref):return nfc(str(ref).strip()[2:-2].split('|')[0].split('#')[0]).removesuffix('.md')
def relation_problems(keep,dups,data,files):
 """Relations that would break the relation registry after the merge: relations that pointed to a duplicate
 and now point to the kept note, and the kept note's own relations with those it inherits. Nothing is written."""
 from source_paths import bank_files,resolve_link
 rel=bank_schema.types(R)['relations'];meta,_=load(data.decode('utf-8'));kind=meta.get('type');out=[]
 gone={nfc(d.stem) for d in dups}|{rel_path(d) for d in dups}
 for p in files:
  if p==keep or p in dups:continue
  try:m,_=read(p)
  except Exception:continue
  for f,rule in rel.items():
   for ref in m.get(f) if isinstance(m.get(f),list) else []:
    if isinstance(ref,str) and ref.startswith('[[') and link_target(ref) in gone and '*' not in rule['to'] and kind not in rule['to']:
     out.append('%s: %s may not point to %s (%s)'%(p.relative_to(R).as_posix(),f,kind,keep.stem))
 names=None
 for f,rule in rel.items():
  refs=[x for x in meta.get(f) if isinstance(x,str) and x.startswith('[[')] if isinstance(meta.get(f),list) else []
  if not refs:continue
  if '*' not in rule['from'] and kind not in rule['from']:out.append('%s: %s is not a relation from %s'%(keep.name,f,kind));continue
  if '*' in rule['to']:continue
  for ref in refs:
   if link_target(ref) in gone:continue  # points to a duplicate and is removed by the merge
   if names is None:
    names={}
    for q in bank_files(R,'*.md'):names.setdefault(nfc(q.name).casefold(),[]).append(q)
   q=resolve_link(R,ref[2:-2],keep,names)
   try:dest=read(q)[0].get('type') if q else None
   except Exception:dest=None
   if dest not in rule['to']:out.append('%s: %s may not point to %s (%s)'%(keep.name,f,dest,link_target(ref)))
 return out
def front_parts(fm):
 """Front matter as [(text,protected)]: the lines under `scope:` in ai_history are protected, the rest is not."""
 rows=[];history=False;indent=None
 for l in fm.split('\n'):
  n=len(l)-len(l.lstrip(' '));item=l.lstrip(' ').startswith('- ')
  if l[:1] not in ('',' ','-'):history=l.startswith('ai_history:');indent=None
  elif history and indent is not None and l.strip() and (n<indent or (n==indent and not item)):indent=None
  if history and indent is None and re.match(r' *(- )?scope:',l):
   indent=n+(2 if item else 0);rows.append((l,True));continue
  rows.append((l,history and indent is not None))
 parts=[]
 for l,protected in rows:
  if parts and parts[-1][1]==protected:parts[-1][0].append(l)
  else:parts.append(([l],protected))
 return [('\n'.join(ls),protected) for ls,protected in parts]
def relink(old,new,origin_only,old_path=None,new_path=None,files=None,write=True):
 """Point every link to the deleted note at the kept one. old and new are the file names without .md; old_path and
 new_path are the same notes' paths from the bank's root without .md, for links written with a path."""
 # In frontmatter, links sit in single-quoted YAML strings, where an apostrophe is doubled.
 q=lambda s:s.replace("'","''")
 folded=lambda s:r'(?: |\n[ \t]+)'.join(re.escape(x) for x in s.split(' '))
 targets=[old]+([old_path] if old_path else [])
 tail=r')(\.md)?(#[^\]|\n]*)?(\|[^\]]*)?\]\]'
 pat=re.compile(r'\[\[('+'|'.join(sorted(map(re.escape,targets),key=len,reverse=True))+tail)
 ypat=re.compile(r'\[\[('+'|'.join(sorted((folded(q(x)) for x in targets),key=len,reverse=True))+tail)
 mpat=re.compile(r'(?<!!)\[([^\]]*)\]\(([^)\n]+)\)')
 changed=[]
 for p in files if files is not None else linking_files():
  if not p.is_file():continue
  before=p.read_bytes().decode('utf-8');t=nfc(before)
  fm,body=('',t)
  if t.startswith('---\n') and '\n---' in t[4:]:i=t.index('\n---',4);fm,body=t[:i],t[i:]
  here=p.parent.relative_to(R).as_posix()
  # Only the numbered folders are relinked; the hidden archive keeps its moved text unchanged. With --only-origin links become plain text.
  def wiki(m,esc):
   target,md,anchor,alias=unfold(m.group(1)),m.group(2) or '',m.group(3) or '',m.group(4) or ''
   by_path=old_path is not None and target==esc(old_path)
   if origin_only:return unfold(alias[1:]) if by_path and alias else esc(old)
   if by_path and unfold(alias)=='|'+esc(old):alias='|'+esc(new)
   return '[['+esc(new_path if by_path else new)+md+anchor+alias+']]'
  def markdown(m):
   label,inner=m.group(1),m.group(2).strip();ref=inner.strip('<>')
   if old_path is None or re.match(r'[a-zA-Z][a-zA-Z0-9+.-]*:|#',ref):return m.group(0)
   path,mark,anchor=ref.partition('#')
   if nfc(posixpath.normpath(posixpath.join(here,unquote(path))))!=old_path+'.md':return m.group(0)
   if origin_only:return label
   ref=posixpath.relpath(new_path+'.md',here)
   if unquote(path)!=path:ref=quote(ref,safe='/')+mark+anchor
   elif inner.startswith('<') or ' ' in ref:ref='<'+ref+mark+anchor+'>'
   else:ref=ref+mark+anchor
   return '[%s](%s)'%(new if label==old else label,ref)
  fm='\n'.join(x if protected else ypat.sub(lambda m:wiki(m,q),x) for x,protected in front_parts(fm)) if fm else fm
  body=mpat.sub(markdown,pat.sub(lambda m:wiki(m,lambda s:s),body))
  if fm+body==t:continue
  t=fm+body
  out=[];block=[]
  for l in t.split('\n'):
   # A list must not name the same note twice after redirection.
   if l.lstrip().startswith('- '):
    if l in block:continue
    block.append(l)
   else:block=[]
   out.append(l)
  if write:p.write_bytes('\n'.join(out).encode('utf-8'))
  changed.append(p.relative_to(R).as_posix())
 return changed
def closed_without_owner(p):
 """Why a file is closed to a merge without the owner, or None. The same files the night check protects (check_maintenance.py)."""
 from source_paths import career_source
 rel=p.relative_to(R).as_posix();folder=NAMES.folder
 for prefix,why in ((folder('own_words')+'/',"the owner's own words"),(bank_schema.TEMPLATES+'/','template'),('00-System/','system page'),(bank_schema.BANK+'/',"the bank's own page"),(folder('career')+'/','career branch')):
  if rel.startswith(prefix):return why
 try:meta,_=read(p)
 except Exception:return None
 if meta.get('origin')==NAMES.field('origin','own') or meta.get('endorsement') or meta.get('type')=='own_words':return "the owner's own note"
 if career_source(meta):return 'career source'
 return None
def main():
 ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
 ap.add_argument('--owner-present',action='store_true',help="the owner is in the session; needed when the merge touches the owner's notes, 00-System, 03-Bank, templates or the career branch")
 ap.add_argument('keep',type=Path);ap.add_argument('dups',type=Path,nargs='+')
 ap.add_argument('--apply',action='store_true');ap.add_argument('--only-origin',action='store_true',dest='origin_only')
 ap.add_argument('--reason',default=NAMES.text('merge_default_reason'))
 ap.add_argument('--actor-file',type=Path,help="actor file from traces.py new; moves merge traces to the note's history file")
 a=ap.parse_args();today=datetime.date.today().isoformat()
 keep=(R/a.keep).resolve();dups=[(R/d).resolve() for d in a.dups]
 for p in [keep,*dups]:
  if not p.is_file():raise SystemExit('Does not exist: '+str(p))
 data=merge(keep,dups,a.origin_only,a.reason,today)
 files=candidates(dups)
 # With --only-origin nothing is inherited but the origin, and the links become plain text.
 problems=[] if a.origin_only else relation_problems(keep,dups,data,files)
 refusal='Relations the merge would make invalid; change them first (skill link-notes), then merge:\n'+'\n'.join('- '+x for x in problems)
 # which files the merge would touch, and which of them are closed without the owner.
 relinked=sorted({x for d in dups for x in relink(nfc(d.stem),nfc(keep.stem),a.origin_only,rel_path(d),rel_path(keep),files,write=False)}-{keep.relative_to(R).as_posix()})
 closed={}
 for p in [keep,*dups]+[R/x for x in relinked]:
  why=closed_without_owner(p)
  if why:closed[p.relative_to(R).as_posix()]=why
 owner_refusal="Closed without the owner; merge with the owner and --owner-present, or leave the group for the owner:\n"+'\n'.join('- %s (%s)'%(k,v) for k,v in sorted(closed.items()))
 if not a.apply:
  print(data.decode('utf-8'));print('--- dry run; nothing changed. Links to %s would point to »%s«.'%(', '.join(d.stem for d in dups),keep.stem))
  print('--- Links would be redirected in %d files%s'%(len(relinked),':' if relinked else '.'))
  for x in relinked:print('- '+x+(' (%s)'%closed[x] if x in closed else ''))
  if problems:print('--- --apply would be refused. '+refusal)
  if closed:print('--- --apply needs --owner-present. '+owner_refusal)
  return
 if problems:raise SystemExit(refusal)
 if closed and not a.owner_present:raise SystemExit(owner_refusal)
 keep.write_bytes(data);changed=[];new_path=rel_path(keep)
 for d in dups:
  old_path=rel_path(d);d.unlink();changed+=relink(nfc(d.stem),nfc(keep.stem),a.origin_only,old_path,new_path,files)
 moved=''
 if a.actor_file:
  # The trace is written in the right place: the kept note's history file (skill write-log).
  import json,tidy_history
  tidy_history.ROOT=R
  try:rows=tidy_history.run([keep],apply=True,date=today,actor=json.loads(a.actor_file.read_text(encoding='utf-8')))
  except ValueError as e:rows=[dict(status=term('unchanged'),errors=str(e))]
  moved='; trace in history file' if rows and rows[0].get('status')=='moved' else '; no trace moved'
 print('Merged into %s; links updated in %d files.'%(keep.relative_to(R).as_posix(),len(set(changed)))+moved)
if __name__=='__main__':main()
