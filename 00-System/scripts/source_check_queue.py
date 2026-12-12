#!/usr/bin/env python3
"""Show sources whose statements have not yet been checked thoroughly against the original. Changes nothing.

The check depth decides the queue, not only source_check: a source is included when it has
an original material (original-file, full-source-text, transcript or excerpt) and at least one statement from the source
with check_depth below context (passage, summary or none). The owner's own notes do not count. Most statements below
context first; on a tie, sources that have not been read in full (read_depth unknown or partial) go first, because one
full reading can lift them all. The source_check counts are still shown, but they do not say how thoroughly it has been
checked. Career sources (kind certificate, letter, agreement, screenshot, document) and sources that only back a
career note in the career folder never enter the queue. Statements that have been checked against a
fully read source and are not found in it are not taken again either; they are listed under without_evidence_skipped.
Only Python and PyYAML.

  python3 00-System/scripts/source_check_queue.py --domain <domain> --limit 10
"""
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
FOLDER_VALUE = NAMES.folder
from source_paths import career_source,source_notes
import argparse,collections,json,re,sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from note_io import load
from depth_levels import check_of,read_of,needs_check_depth,FULLY_READ
R=Path(__file__).resolve().parents[2]
ORIGINAL={term('original-file'),term('full-source-text'),term('transcript'),term('excerpt')}
def name(link):return re.sub(r'^\[\[|\]\]$','',str(link)).split('|')[0]
def without_evidence(d,source_item):
 """a statement that has been checked against a fully read source and is not found
 in it (source_check deviation, check_depth none and a source check in ai_history) cannot be lifted to context.
 It is not taken again in the queue; it is listed under without_evidence_skipped, so the owner can decide whether to archive it."""
 return (d.get('source_check')==NAMES.field('source_check','deviation') and check_of(d)==NAMES.field('check_depth','none') and read_of(source_item) in FULLY_READ
         and any((e or {}).get('action')==term('source-check') for e in d.get('ai_history') or []))
def queue(root=R,domain=None):
 root=Path(root);under=collections.defaultdict(list);unchecked=collections.Counter()
 stats=collections.Counter();depth=collections.Counter();reads=collections.Counter()
 sources=[];targets=collections.defaultdict(list);meta={};career_kind=0
 for p in source_notes(root):
  d,_=load(p.read_bytes().decode('utf-8'))
  # Career sources are evidence, not sources of statements; they count neither in the queue nor in the reading depth figures.
  if career_source(d):career_kind+=1;continue
  sources.append(p);meta[p]=d;reads[read_of(d)]+=1
  for key in [p.stem,p.relative_to(root).as_posix(),p.relative_to(root).with_suffix('').as_posix()]:targets[key].append(p)
 # A source that only career notes point to (e.g. a report behind a certification) is also a career source.
 career_refs=set()
 if (root/FOLDER_VALUE('career')).is_dir():
  for p in (root/FOLDER_VALUE('career')).rglob('*.md'):
   d,_=load(p.read_bytes().decode('utf-8'))
   for s in d.get('sources') or []:
    matches=targets.get(name(s),[])
    if len(matches)==1:career_refs.add(matches[0])
 statement_refs=set();without_basis=[]
 for folder in [FOLDER_VALUE('claims'),FOLDER_VALUE('opinions'),FOLDER_VALUE('first_principles'),FOLDER_VALUE('inbox')]:
  for p in (root/folder).glob('*.md'):
   d,_=load(p.read_bytes().decode('utf-8'))
   if d.get('type') not in ('claim','first_principle','opinion','inbox'):continue
   stats[d.get('source_check','missing')]+=1
   if needs_check_depth(d):depth[check_of(d)]+=1
   for s in d.get('sources') or []:
    matches=targets.get(name(s),[])
    if len(matches)!=1:continue
    statement_refs.add(matches[0])
    if d.get('source_check',NAMES.field('source_check','unchecked'))==NAMES.field('source_check','unchecked'):unchecked[matches[0]]+=1
    if needs_check_depth(d) and check_of(d)!=NAMES.field('check_depth','context'):
     if without_evidence(d,meta[matches[0]]):without_basis.append(p.relative_to(root).as_posix());continue
     under[matches[0]].append(p.stem)
 # Sources that only career notes point to are skipped explicitly, even though without statements they would never be in under.
 career_only=career_refs-statement_refs
 rows=[]
 for p in sources:
  if p not in under or p in career_only:continue
  d=meta[p]
  if domain and domain not in (d.get('domains') or []):continue
  mats=[m for m in d.get('materials') or [] if m.get('kind') in ORIGINAL]
  if not mats:continue
  rows.append({'source':p.relative_to(root).as_posix(),'read_depth':read_of(d),'below_context':len(under[p]),
               'unchecked_claims':unchecked[p],'original':mats[0]['path'],'kind':mats[0]['kind']})
 rows.sort(key=lambda r:(-r['below_context'],r['read_depth'] in FULLY_READ,-r['unchecked_claims'],r['source']))
 return dict(claims_by_source_check=dict(stats),claims_by_check_depth=dict(depth),sources_by_read_depth=dict(reads),
             sources_waiting=len(rows),career_sources_skipped=career_kind+len(career_only),
             without_evidence_skipped=sorted(without_basis),next=rows)
def main():
 ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
 ap.add_argument('--domain');ap.add_argument('--limit',type=int,default=10)
 a=ap.parse_args();q=queue(R,a.domain);q['next']=q['next'][:a.limit]
 print(json.dumps(q,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
