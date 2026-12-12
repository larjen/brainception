#!/usr/bin/env python3
"""Model history: unknown is allowed, errors are rejected, and merge keeps the origin."""
import tempfile
import unittest
from pathlib import Path
import yaml
from validate import validate_ai_history
from merge_notes import merge

class ModelHistoryTests(unittest.TestCase):
 def event(self, note_id='claim-a'):
  return dict(date='2026-10-29', action='extraction', note_id=note_id,
              agent='Codex', model='unknown', model_version='unknown',
              model_id='unknown', evidence='The run did not state the model identity.',
              scope=['Statement from source, section 2.'], log='[[Review]]')
 def test_missing_and_explicit_unknown(self):
  self.assertEqual(validate_ai_history({}), [])
  self.assertEqual(validate_ai_history({'ai_history':[]}), [])
  self.assertEqual(validate_ai_history({'ai_history':[self.event()]}), [])
 def test_invalid_events_are_rejected_without_crashing(self):
  for field,value in [('date','2026-02-30'),('action',[]),('model_version',''),
                      ('note_id','Bad id'),('scope',[]),('scope',[None]),('log','Review')]:
   with self.subTest(field=field,value=value):
    e=self.event();e[field]=value
    self.assertTrue(validate_ai_history({'ai_history':[e]}))
  for h in [None,{},'unknown',[None],[[]]]:
   self.assertTrue(validate_ai_history({'ai_history':h}))
 def test_merge_retains_both_original_note_ids(self):
  with tempfile.TemporaryDirectory() as td:
   paths=[]
   for label in ['a','b']:
    p=Path(td)/(label+'.md');paths.append(p)
    meta=dict(id='claim-'+label,type='claim',domains=['cooking'],ai_history=[self.event('claim-'+label)])
    p.write_text('---\n'+yaml.safe_dump(meta,allow_unicode=True)+'---\n# '+label+'\n', encoding='utf-8')
   for origin_only in [False,True]:
    with self.subTest(origin_only=origin_only):
     result=merge(paths[0],[paths[1]],origin_only,'Same entity','2026-10-29').decode()
     meta=yaml.safe_load(result.split('---',2)[1])
     self.assertEqual(meta['ai_history'],[self.event('claim-a'),self.event('claim-b')])
     self.assertEqual(validate_ai_history(meta),[])

if __name__=='__main__':unittest.main()
