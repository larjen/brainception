#!/usr/bin/env python3
"""Source folders: ambiguous names, the queue, extraction and refresh stay with the source."""
from pathlib import Path
import hashlib,json,tempfile,unittest,re
import yaml
from source_paths import source_notes,resolve_link,reading_path
import bank_schema
N=bank_schema.names();SRC=N.folder('sources');READ=N.file('reading_edition');MAT=N.sub('source_material')
ROOT=Path(__file__).resolve().parents[1]
class SourceFolders(unittest.TestCase):
 def test_same_title_and_reading_names_resolve_by_path(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);names={}
   for folder in ['Title — a','Title — b']:
    p=root/SRC/folder;p.mkdir(parents=True)
    for filename in ['Title.md',READ+'.md']:
     f=p/filename;f.write_text(folder, encoding='utf-8');names.setdefault(filename.casefold(),[]).append(f)
   for folder in ['Title — a','Title — b']:
    current=root/SRC/folder/'Title.md'
    self.assertEqual(resolve_link(root,READ,current,names),current.parent/(READ+'.md'))
    self.assertEqual(resolve_link(root,SRC+'/'+folder+'/Title',root/'Start.md',names),current)
   self.assertIsNone(resolve_link(root,'Title',root/'Start.md',names))
   self.assertIsNone(resolve_link(root,READ,root/'Start.md',names))
 def test_queue_keeps_full_path_sources(self):
  import source_check_queue as queue
  self.assertEqual(queue.name('[['+SRC+'/Title — a/Title.md|Title]]'),SRC+'/Title — a/Title.md')
 def test_extraction_and_refresh_stay_with_source(self):
  import prepare_sources as k
  from source_paths import source_folder
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);folder=root/source_folder('A source','source-trial');folder.mkdir(parents=True)
   raw=folder/MAT/'original.txt';raw.parent.mkdir();raw.write_text('This is the full source text.\n', encoding='utf-8')
   h=hashlib.sha256(raw.read_bytes()).hexdigest();source=folder/'A source.md'
   m=dict(id='source-trial',type='source',origin='agent',method=N.field('method','generated'),created='2026-11-03',updated='2026-11-03',domains=['engineering'],materials=[dict(kind=bank_schema.term('full-source-text'),path=raw.relative_to(root).as_posix(),sha256=h,bytes=raw.stat().st_size)])
   source.write_text('---\n'+yaml.safe_dump(m,allow_unicode=True,sort_keys=False)+'---\n# A source\n', encoding='utf-8')
   k.SEEN.clear();k.extract(root,'A source','2026-11-03',True,{})
   reading=folder/(READ+'.md');self.assertTrue(reading.is_file());first=k.meta(reading)
   k.SEEN.add(first['id']);k.extract(root,'A source','2026-11-04',True,{},True);second=k.meta(reading)
   self.assertEqual(first['id'],second['id']);self.assertEqual(first['created'],second['created'])
   self.assertEqual(hashlib.sha256(raw.read_bytes()).hexdigest(),h)
   self.assertEqual(second['material_path'],raw.relative_to(root).as_posix())
 def test_renewal_leaves_untouched_front_matter_lines_as_they_stood(self):
  # a renewed reading edition keeps every front matter line the renewal does not change; a field the rebuild does not set goes, as before
  import prepare_sources as k,note_io
  from source_paths import source_folder
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);folder=root/source_folder('A source','source-trial');folder.mkdir(parents=True)
   raw=folder/MAT/'original.txt';raw.parent.mkdir();raw.write_text('This is the full source text.\n', encoding='utf-8')
   source=folder/'A source.md'
   m=dict(id='source-trial',type='source',origin='agent',method=N.field('method','generated'),created='2026-11-03',updated='2026-11-03',domains=['engineering'],materials=[dict(kind=bank_schema.term('full-source-text'),path=raw.relative_to(root).as_posix(),sha256=hashlib.sha256(raw.read_bytes()).hexdigest(),bytes=raw.stat().st_size)])
   source.write_text('---\n'+yaml.safe_dump(m,allow_unicode=True,sort_keys=False)+'---\n# A source\n', encoding='utf-8')
   k.SEEN.clear();note_io.fallbacks.clear();k.extract(root,'A source','2026-11-03',True,{})
   reading=folder/(READ+'.md');text=reading.read_text(encoding='utf-8')
   # another hand has written the fields differently and added one that describes the text being replaced
   text=text.replace("created: '2026-11-03'",'created:   "2026-11-03"').replace('domains:\n- engineering','domains: [engineering]').replace('\n---\n','\npresentation: '+bank_schema.term('clean-v1')+'\n---\n',1)
   self.assertIn('domains: [engineering]',text);reading.write_text(text,encoding='utf-8')
   mats=k.meta(source)['materials'];mats[-1]['sha256']=hashlib.sha256(text.encode()).hexdigest();mats[-1]['bytes']=len(text.encode());m['materials']=mats
   source.write_text('---\n'+yaml.safe_dump(m,allow_unicode=True,sort_keys=False)+'---\n# A source\n', encoding='utf-8')
   k.SEEN.clear();result=k.extract(root,'A source','2026-11-03',True,{},True)
   raw.write_text('This is the full source text.\n\nAnd one more paragraph.\n', encoding='utf-8')
   m['materials'][0]['sha256']=hashlib.sha256(raw.read_bytes()).hexdigest()
   source.write_text('---\n'+yaml.safe_dump(m,allow_unicode=True,sort_keys=False)+'---\n# A source\n', encoding='utf-8')
   k.SEEN.clear();result=k.extract(root,'A source','2026-11-04',True,{},True)
   self.assertEqual(result[0]['status'],bank_schema.term('renewed'));self.assertNotIn('written_in_full',result[0])
   front=lambda s:s.split('---\n')[1].split('\n')
   old,new=front(text),front(reading.read_text(encoding='utf-8'))
   self.assertEqual(old.pop(-2),'presentation: '+bank_schema.term('clean-v1'));self.assertNotIn('presentation: '+bank_schema.term('clean-v1'),new)
   self.assertEqual(len(old),len(new))
   self.assertEqual(sorted(a.split(':')[0] for a,b in zip(old,new) if a!=b),['material_sha256','updated'])
   self.assertEqual(note_io.take_fallbacks(),[])
 def test_refresh_preserves_reviewed_reading(self):
  import prepare_sources as k
  from unittest.mock import patch
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);folder=root/SRC/'Source — test';folder.mkdir(parents=True)
   raw=folder/MAT/'original.txt';raw.parent.mkdir();raw.write_text('Raw text', encoding='utf-8')
   reading=folder/(READ+'.md');source=folder/'Source.md'
   reading.write_text('---\nid: source-text-trial\nformat: '+bank_schema.term('source-extract-v3')+'\nmaterial_path: '+raw.relative_to(root).as_posix()+'\n---\nChecked wording\n', encoding='utf-8')
   m=dict(id='source-trial',type='source',materials=[dict(kind=bank_schema.term('original-file'),path=raw.relative_to(root).as_posix(),sha256=hashlib.sha256(raw.read_bytes()).hexdigest()),dict(kind=bank_schema.term('full-source-text'),path=reading.relative_to(root).as_posix(),sha256=hashlib.sha256(reading.read_bytes()).hexdigest())])
   source.write_text('---\n'+yaml.safe_dump(m,allow_unicode=True,sort_keys=False)+'---\n# Source\n', encoding='utf-8')
   before={q:q.read_bytes() for q in (raw,reading,source)}
   with patch.object(k,'read_sections',side_effect=AssertionError('plain extraction must not start')):
    result=k.extract(root,'Source','2026-11-03',True,{},True)
   self.assertEqual(result[0]['status'],bank_schema.term('protected-reading'))
   for q,data in before.items():self.assertEqual(q.read_bytes(),data)
 def test_reading_detection(self):
  self.assertTrue(reading_path(SRC+'/Title — a/'+READ+' 2.md'))
  self.assertFalse(reading_path(SRC+'/Title — a/'+MAT+'/'+READ+'.md'))
if __name__=='__main__':unittest.main()
