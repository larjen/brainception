#!/usr/bin/env python3
"""Update the topic overview 02-Overviews/Topic overview.md with domains and subdomains. The topic notes' own overview is in their
navigation (00-System/scripts/navigation.py).

  python3 00-System/scripts/topic_overview.py

Only the section »## Overview« on the page is rewritten (from »## Overview« to the end). No visible markers are used.
"""
import collections,json,re,sys
from pathlib import Path
import bank_schema
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
T = NAMES.text  # sentences for the generated page, in the content language
UNKNOWN = NAMES.field('marker', 'unknown')  # the unknown marker in the bank's language
FOLDER_VALUE = NAMES.folder
from source_paths import source_notes
from note_io import load
ROOT=Path(__file__).resolve().parents[2]
OVERVIEW_HEADING='## '+NAMES.heading('overview')
GENERATED_BLOCK=T('generated_by',script='00-System/scripts/topic_overview.py')
def link(x):return f'[[{x}]]'
def topics(d):return [str(t).strip('[]\'"').split('|')[0] for t in d.get('topics') or []]
def refs(v):return [str(t).strip('[]\'"').split('|')[0] for t in (v or [])]
def collect(root=ROOT):
 result_out={};dom={}
 for p in sorted((root/FOLDER_VALUE('topics')).glob('*.md')):
  d,_=load(p.read_text(encoding='utf-8'))
  if d.get('kind')==NAMES.field('kind','subdomain','topic'):result_out[p.stem]=refs(d.get('parent'))[0]
  elif d.get('kind')==NAMES.field('kind','domain','topic'):dom[p.stem]=d['domains'][0]
 notes=collections.defaultdict(list)
 for folder,kind_name in [(FOLDER_VALUE('claims'),'claim'),(FOLDER_VALUE('opinions'),'opinion'),(FOLDER_VALUE('first_principles'),'first_principle'),(FOLDER_VALUE('sources'),'source'),(FOLDER_VALUE('tensions'),'tension'),(FOLDER_VALUE('own_words'),'own_words')]:
  for p in sorted((source_notes(root) if folder==FOLDER_VALUE('sources') else (root/folder).glob('*.md'))):
   d,_=load(p.read_text(encoding='utf-8'));ts=[t for t in topics(d) if t in result_out]
   for i,t in enumerate(ts):notes[t].append((kind_name,p.stem,d,i==0))
 return result_out,dom,notes
def block(text,body,at_end=False):
 """Write the generated overview in the section »## Overview« – without visible markers.
 The section runs to the next »## « or, with at_end, to the end of the note."""
 m=re.search(r'(?m)^'+re.escape(OVERVIEW_HEADING)+r'\n',text)
 if not m:return text.rstrip()+'\n\n'+OVERVIEW_HEADING+'\n\n'+body.strip()+'\n'
 rest=text[m.end():];n=None if at_end else re.search(r'(?m)^## ',rest)
 return text[:m.end()]+'\n'+body.strip()+'\n'+('\n'+rest[n.start():] if n else '')
def run(root=ROOT):
 result_out,dom,notes=collect(root);rows=collections.defaultdict(list)
 for name,parent in result_out.items():
  items=notes.get(name,[]);c=collections.Counter(t for t,*_ in items);rows[parent].append((name,c))
  # The topic notes' own overview is in their navigation (00-System/scripts/navigation.py); only the front page is written here.
 total=collections.Counter()
 for n,c in [x for v in rows.values() for x in v]:total+=c
 lines=[T('topic_overview_front_intro',generated=GENERATED_BLOCK),'',T('topic_overview_table'),'| --- | ---: | ---: | ---: | ---: |']
 for name in sorted(dom,key=lambda n:-sum(c['claim'] for _,c in rows[n])):
  s=collections.Counter()
  for _,c in rows[name]:s+=c
  lines.append(f'| {link(name)} | {len(rows[name])} | {s["claim"]} | {s["source"]} | {s["tension"]} |')
 lines+=['','## '+T('topic_overview_subdomains_by_claims'),'']+[f'{i}. {link(n)} – {c["claim"]}' for i,(n,c) in enumerate(sorted([x for v in rows.values() for x in v],key=lambda x:-x[1]['claim']),1)]
 p=root/FOLDER_VALUE('overviews')/(NAMES.file('overview_topics')+'.md');p.parent.mkdir(parents=True,exist_ok=True)
 if not p.exists():
  import datetime;date_text=datetime.date.today().isoformat()
  p.write_text("---\nid: %s\ntype: system\norigin: %s\nmethod: %s\ncreated: '%s'\nupdated: '%s'\n---\n# %s\n\n"%(bank_schema.page_id(NAMES.file('overview_topics')),NAMES.value('values','agent','origin'),NAMES.value('values','generated','method'),date_text,date_text,NAMES.file('overview_topics'))+T('topic_overview_page_intro')+"\n", encoding='utf-8')
 p.write_text(block(p.read_text(encoding='utf-8'),'\n'.join(lines),at_end=True), encoding='utf-8')
 return {'subdomains':len(result_out),'domain_groups':len(dom)}
if __name__=='__main__':print(__doc__.strip() if {'-h','--help'}&set(sys.argv[1:]) else json.dumps(run(),ensure_ascii=False))
