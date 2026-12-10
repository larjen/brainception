#!/usr/bin/env python3
"""The object tree: valid forms are accepted, and invalid kinds, types and formats are rejected."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import testbank
import bank_schema
from bank_schema import term
import yaml
from validate import load_schema,validate

ROOT=Path(__file__).resolve().parents[1]
NAMES=bank_schema.names()
F=NAMES.folder
SOURCE=dict(type='source',kind='article',status='processed',read_depth='unknown',url='unknown',reference='unknown',published='unknown',materials=[])

def note(root,folder,name,meta,body='Text.'):
 meta={**dict(id='note-'+name.lower(),origin='agent',method='generated',created='2026-10-31',updated='2026-10-31',domains=['cooking']),**meta}
 (root/folder).mkdir(parents=True,exist_ok=True)
 (root/folder/f'{name}.md').write_text('---\n'+yaml.safe_dump(meta,allow_unicode=True)+'---\n'+body+'\n', encoding='utf-8')

class SchemaTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
  testbank.copy_types(self.root)
  bank_schema.write_settings(self.root,'person-owner','en',locales_from=ROOT)
  note(self.root,F('people'),'Anne',{'type':'person'})
  note(self.root,F('sources'),'Source',SOURCE)
 def tearDown(self):self.tmp.cleanup()
 def errors(self,name):return [e for e in validate(self.root)['errors'] if e.startswith(name)]
 def statement(self,**extra):return dict(status='assessed',sources=['[[Source]]'],source_check='unchecked',check_depth='none',**extra)
 def test_new_forms_validate(self):
  note(self.root,F('claims'),'P',dict(self.statement(confidence='low'),type='claim',kind='assertion'))
  note(self.root,F('first_principles'),'G',dict(self.statement(confidence='low'),type='first_principle'))
  note(self.root,F('opinions'),'H',dict(self.statement(by=['[[Anne]]']),type='opinion',kind='advice'))
  for name in 'PGH':self.assertEqual(self.errors(name+'.md'),[])
 def test_opinion_needs_holder_and_has_no_confidence(self):
  note(self.root,F('opinions'),'H',dict(self.statement(confidence='low'),type='opinion',kind='opinion'))
  found=' '.join(self.errors('H.md'))
  self.assertIn('without a sender',found);self.assertIn('has no confidence rating',found)
 def test_endorsement_needs_approval_and_backside(self):
  note(self.root,F('opinions'),'H',dict(self.statement(by=['[[Anne]]'],endorsement='provisional'),type='opinion',kind='opinion'))
  self.assertIn('counterpoint section',' '.join(self.errors('H.md')))
 def test_contradicts_cannot_target_opinion(self):
  note(self.root,F('opinions'),'H',dict(self.statement(by=['[[Anne]]']),type='opinion',kind='opinion'))
  note(self.root,F('claims'),'P',dict(self.statement(confidence='low',contradicts=['[[H]]']),type='claim',kind='finding'))
  self.assertTrue(self.errors('P.md'))
 def test_challenges_can_target_opinion(self):
  note(self.root,F('opinions'),'H',dict(self.statement(by=['[[Anne]]']),type='opinion',kind='opinion'))
  note(self.root,F('claims'),'P',dict(self.statement(confidence='low',challenges=['[[H]]']),type='claim',kind='finding'))
  self.assertEqual(self.errors('P.md'),[])
 def test_kind_of_another_type_is_rejected(self):
  note(self.root,F('claims'),'P',dict(self.statement(confidence='low'),type='claim',kind='opinion'))
  self.assertIn('invalid kind',' '.join(self.errors('P.md')))
 def test_unknown_reading_edition_format_is_rejected(self):
  # the PDF check only looks at formats it knows, so an unknown one must be an error and not be skipped.
  known=term('source-extract-v1')
  for number,fmt in enumerate((known,known[:-1]+'2',known[:-1]+'9',None)):
   name='Text%d'%number;meta={'type':'source_text'}
   if fmt:meta['format']=fmt
   note(self.root,F('sources'),name,meta)
   found='unknown reading edition format' in ' '.join(self.errors(name+'.md'))
   self.assertEqual(found,fmt!=known,fmt)
 def test_unknown_type_is_rejected(self):
  note(self.root,F('claims'),'X',{'type':'nonexistent'})
  self.assertIn('unknown type',' '.join(self.errors('X.md')))
 def test_owner_must_match_register(self):
  self.assertTrue([e for e in validate(self.root)['errors'] if e.startswith('Owner person')])
 def test_new_kinds_in_register(self):
  schema=load_schema(ROOT)
  self.assertIn(NAMES.field('kind','linkedin-post','source'),schema['kinds']['source']);self.assertIn(NAMES.field('kind','disagreement','tension'),schema['kinds']['tension'])

class ExtractTests(unittest.TestCase):
 def test_escape_stops_markup(self):
  from prepare_sources import escape
  self.assertEqual(escape('[[False]] #tag'),'\\[\\[False\\]\\] \\#tag')
  self.assertTrue(escape('# Heading').startswith('\\#'))
  self.assertEqual(escape('Price 100 USD.'),'Price 100 USD.')
 def test_paragraphs_join_broken_lines(self):
  from prepare_sources import paragraphs
  self.assertEqual(paragraphs('First line without a full stop\nsecond line ends here.\n\nNew paragraph.'),['First line without a full stop second line ends here.','New paragraph.'])
 def test_classify_skips_owner_line_regardless_of_name(self):
  from classify_notes import content_text
  text_value="**The owner's own statement.** The wording is the owner's.\n**Anne Harper** says something."
  self.assertEqual(content_text(text_value),'**Anne Harper** says something.')
  self.assertEqual(content_text("**The owner's own opinion.** The wording is the owner's.\nText."),'Text.')
 def test_classify_source_follows_content_not_publisher(self):
  # source citation, URL and file names must not score points; the reading edition must count
  from classify_notes import suggestion_list,reading_text
  result_out={'Social media':{'keywords':['linkedin','post','linkedin']},'Sourdough and baking':{'keywords':['sourdough','baking']}}
  note=('# Advice\n\nA LinkedIn post about advice.\n\n## %s\n\nPublisher: [[LinkedIn]].\n[The web page of the original](https://www.linkedin.com/posts/x)\n\n## %s\n\n[Original (PDF)](<%s/linkedin-post.pdf>)\n'
        %(NAMES.heading('citation'),NAMES.heading('read_source'),NAMES.sub('source_material')))
  with tempfile.TemporaryDirectory() as t:
   d=Path(t)/F('sources')/'Advice — abc';d.mkdir(parents=True);n=d/'Advice.md';n.write_text(note, encoding='utf-8')
   (d/(NAMES.file('reading_edition')+'.md')).write_text('---\ntype: reading\n---\nSourdough for a baking. Sourdough again and baking.\n', encoding='utf-8')
   self.assertEqual(suggestion_list('Advice',reading_text(n,note),result_out)[0],'Sourdough and baking')
 def test_classify_short_keywords_are_whole_words(self):
  # 'risk' must not match 'risky', but 'manage' must still match 'management'
  from classify_notes import hits
  self.assertEqual(hits('risk','risk and risky'),1)
  self.assertEqual(hits('okr','okr, okr-goals and okra'),2)
  self.assertEqual(hits('manage','management and manage'),2)
 def test_queue_source_saves_unchanged_and_removes(self):
  from queue_source import FOLDER_VALUE,remove,queue_file,queue_url,entries
  with tempfile.TemporaryDirectory() as t:
   root=Path(t);source_item=root/'Annual report – 2026.PDF';source_item.write_bytes(b'%PDF\x00\xff')
   f=queue_file(root,source_item,'keep this','2026-11-01');self.assertEqual(queue_file(root,source_item,'','2026-11-02')['status'],'already in the queue')
   self.assertEqual((root/f['file']).read_bytes(),source_item.read_bytes());self.assertTrue(source_item.exists())
   u=queue_url(root,'https://example.com/a?b=1','','2026-11-02')
   self.assertEqual([p['kind'] for p in entries(root)],[term('file'),'link'])
   self.assertEqual(entries(root)[0]['original_name'],'Annual report – 2026.PDF')
   # without a source note the entry leaves the queue only with a reason
   with self.assertRaises(SystemExit) as e:remove(root,u['id'])
   self.assertIn('--reason',str(e.exception))
   self.assertEqual(remove(root,u['id'],'Owner: the page returns 404')['reason'],'Owner: the page returns 404')
   # ... and with a source note only when the note is processed
   from queue_source import NAMES
   note=root/NAMES.folder('sources')/'Source — 1'/'Source.md';note.parent.mkdir(parents=True)
   head='---\nid: source-k\ntype: source\nstatus: %s\nmaterials:\n- kind: '+term('original-file')+'\n  provenance:\n    queue_id: '+f['id']+'\n---\n# Source\n'
   note.write_text(head%NAMES.field('status','unprocessed','source'),encoding='utf-8')
   with self.assertRaises(SystemExit) as e:remove(root,f['id'],'done')
   self.assertIn('Not removed',str(e.exception));self.assertTrue((root/f['file']).exists())
   note.write_text(head%NAMES.field('status','processed','source'),encoding='utf-8')
   # an ingested entry stays while the validation gives errors, and the validation runs once for all ids
   from queue_source import removal_gate
   calls=[]
   with self.assertRaises(SystemExit) as e:removal_gate(root,[f['id']],errors_of=lambda r:calls.append(r) or ['x.md: broken wikilink y'])
   self.assertIn('broken wikilink',str(e.exception));self.assertEqual(len(calls),1);self.assertTrue((root/f['file']).exists())
   removal_gate(root,[f['id']],errors_of=lambda r:[])
   removal_gate(root,[f['id']],'Owner: rejected',errors_of=lambda r:self.fail('a removal with a reason has nothing to validate'))
   self.assertEqual(remove(root,f['id'])['source'],note.relative_to(root).as_posix())
   self.assertEqual(list((root/FOLDER_VALUE).iterdir()),[])
 def test_queue_source_refuses_a_file_over_the_limit(self):
  # the 50 MiB limit is enforced before anything is copied into the Git-tracked queue folder.
  import queue_source as q
  with tempfile.TemporaryDirectory() as t:
   root=Path(t);big=root/'big.pdf';big.write_bytes(b'x'*2048);small=root/'small.pdf';small.write_bytes(b'y')
   old=q.LIMIT_BYTES;q.LIMIT_BYTES=1024
   try:
    self.assertIn('limit is 50 MiB',q.too_large(big));self.assertIsNone(q.too_large(small))
    with self.assertRaises(SystemExit):q.queue_file(root,big,'','2026-11-01')
   finally:q.LIMIT_BYTES=old
   self.assertFalse((root/q.FOLDER_VALUE).exists())
 def test_queue_source_rejects_other_than_urls(self):
  from queue_source import queue_url
  with tempfile.TemporaryDirectory() as t:
   with self.assertRaises(SystemExit):queue_url(Path(t),'file:///etc/passwd','','2026-11-01')

class CareerTests(unittest.TestCase):
 """The career branch: types in their folders, one owner edge to the owner, career sources
 confidential, and no bridge to or from the career types."""
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
  testbank.copy_types(self.root)
  self.schema=json.loads((self.root/'00-System/types.json').read_text(encoding='utf-8'))
  self.schema['owner']=bank_schema.write_settings(self.root,'person-owner','en',locales_from=ROOT)['owner']
  # The owner is found through owner in the bank settings (bank.json), never through a name.
  (self.root/F('people')).mkdir()
  (self.root/F('people')/'Owner.md').write_text('---\n'+yaml.safe_dump(dict(id=self.schema['owner'],type='person',kind='owner',origin='agent',method='generated',created='2026-11-08',updated='2026-11-08'))+'---\nThe owner.\n', encoding='utf-8')
  note(self.root,F('people'),'Anne',{'type':'person'})
  note(self.root,F('organizations'),'Firm',{'type':'organization','kind':'company'})
  note(self.root,F('topics'),'Topic',{'type':'topic','kind':'subdomain'})
  note(self.root,F('sources'),'Source',SOURCE)
  note(self.root,F('claims'),'P',dict(type='claim',kind='assertion',status='assessed',sources=['[[Source]]'],source_check='unchecked',check_depth='none',confidence='low'))
 def tearDown(self):self.tmp.cleanup()
 def errors(self,name):return [e for e in validate(self.root)['errors'] if e.startswith(name)]
 def career(self,kind_name,name,meta,folder=None):
  from validate import career_folder
  meta=dict(meta);meta.setdefault('domains',['career'])  # the career domain is always first
  note(self.root,folder or career_folder(kind_name,meta.get('kind')),name,dict(type=kind_name,**meta))
 def test_each_career_type_validates_in_its_folder(self):
  self.career('position','S',dict(held_by=['[[Owner]]'],at_organization=['[[Firm]]'],topics=['[[Topic]]'],date_start='2020-01',date_end='',holds_role=['[[Role]]']))
  self.career('career_term','Role',dict(kind='role'))
  self.career('career_term','Level',dict(kind='seniority',rank=3))
  self.career('career_term','Field',dict(kind='competence-area',topics=['[[Topic]]']))
  self.career('deliverable','L',dict(held_by=['[[Owner]]'],delivered_in=['[[S]]'],topics=['[[Topic]]'],date_start='2020'))
  self.career('result','R',dict(achieved_in=['[[S]]'],outcome_of=['[[L]]'],evidence='measured',metric='x',value=10,unit='percent'))
  self.career('competence','K',dict(demonstrated_in=['[[R]]'],in_competence_area=['[[Field]]']))
  self.career('education','U',dict(held_by=['[[Owner]]'],studied_at=['[[Firm]]'],date_start='2001-09-01',date_end='2003-06-30'))
  self.career('certification','C',dict(held_by=['[[Owner]]'],issued_by=['[[Firm]]'],at_date='2024-05-02',valid_until=''))
  self.career('recommendation','A',dict(quote='Verbatim.',author_role='CTO',by=['[[Anne]]'],about_position=['[[S]]'],at_date='2008'))
  self.career('record','O',dict(kind='terms',at_date='2019-12-01',mentions=['[[S]]']))
  for name in 'S Role Level Field L R K U C A O'.split():self.assertEqual(self.errors(name+'.md'),[],name)
 def test_career_type_in_wrong_folder_is_rejected(self):
  self.career('competence','K',{},folder=NAMES.career_folder('position'))
  self.assertIn('belongs in the folder '+NAMES.career_folder('competence'),' '.join(self.errors('K.md')))
 def test_career_term_belongs_in_subfolder_for_its_kind(self):
  # A career concept lives in the subfolder for its kind, not loose in the terms folder.
  self.career('career_term','Role',dict(kind='role'),folder=NAMES.career_folder('career_term'))
  self.assertIn('belongs in the folder '+NAMES.career_term_folder('role'),' '.join(self.errors('Role.md')))
  self.career('career_term','Field',dict(kind='competence-area',topics=['[[Topic]]']),folder=NAMES.career_term_folder('role'))
  self.assertIn('belongs in the folder '+NAMES.career_term_folder('competency-area'),' '.join(self.errors('Field.md')))
 def test_held_by_must_point_at_owner(self):
  self.career('position','S',dict(held_by=['[[Anne]]'],topics=['[[Topic]]']))
  self.assertIn('held_by must point to the owner\'s person note',' '.join(self.errors('S.md')))
 def test_confidential_needs_reasons_and_no_type_gets_it_by_itself(self):
  # A career source is no longer marked by itself; a mark needs one or more reasons, and the old field is refused.
  proof=lambda **extra:note(self.root,F('sources'),'Proof',dict(SOURCE,kind='certificate',**extra))
  proof()
  self.assertEqual(self.errors('Proof.md'),[])
  proof(job_confidential=True)
  self.assertIn('job_confidential is replaced',' '.join(self.errors('Proof.md')))
  proof(confidential=True)
  self.assertIn('needs confidential_reasons',' '.join(self.errors('Proof.md')))
  proof(confidential=True,confidential_reasons=['secret'])
  self.assertIn('needs confidential_reasons',' '.join(self.errors('Proof.md')))
  proof(confidential_reasons=['private'])
  self.assertIn('confidential_reasons without confidential',' '.join(self.errors('Proof.md')))
  proof(confidential=False)
  self.assertIn('confidential is true or absent',' '.join(self.errors('Proof.md')))
  proof(confidential=True,confidential_reasons=['person','harm'])
  self.assertEqual(self.errors('Proof.md'),[])
 def test_piece_on_its_way_out_needs_the_owners_yes_to_marked_notes(self):
  import subprocess,sys,json
  from pathlib import Path
  note(self.root,F('people'),'Sam Rowe',{'type':'person','confidential':True,'confidential_reasons':['person']})
  note(self.root,F('sources'),'Letter',dict(SOURCE,kind='letter',by=['[[Sam Rowe]]']))
  piece=lambda **extra:note(self.root,F('pieces'),'Piece',dict({'type':'piece','kind':'linkedin','status':'draft'},**extra),body='See [[Letter]].')
  piece()
  self.assertEqual(self.errors('Piece.md'),[])  # a draft may draw on anything
  piece(status='ready')
  self.assertIn('draws on notes marked confidential (Sam Rowe)',' '.join(self.errors('Piece.md')))
  r=subprocess.run([sys.executable,str(Path(__file__).with_name('confidential_check.py')),'--root',str(self.root),'--piece',str(self.root/F('pieces')/'Piece.md')],capture_output=True,text=True, encoding='utf-8')
  out=json.loads(r.stdout)
  self.assertEqual((r.returncode,out['ok'],out['marked'][0]['via'],out['marked'][0]['reasons']),(1,False,'by of Letter',['person']))
  piece(status='ready',confidential_review='The owner has seen the list and said yes.')
  self.assertEqual(self.errors('Piece.md'),[])
 def test_recommendation_needs_quote_by_and_position(self):
  self.career('recommendation','A',{})
  found=' '.join(self.errors('A.md'))
  for word in ('quote','by','about_position'):self.assertIn('recommendation without '+word,found)
 def test_career_term_fields_follow_kind(self):
  self.career('career_term','Role',dict(kind='role',rank=2,topics=['[[Topic]]']))
  found=' '.join(self.errors('Role.md'))
  self.assertIn('rank only on career_term with kind seniority',found);self.assertIn('topics only on career_term with kind competence-area',found)
  self.career('competence','K',dict(topics=['[[Topic]]']))
  self.assertIn('competences get no topics',' '.join(self.errors('K.md')))
 def test_position_and_deliverable_have_no_status_and_need_topics(self):
  self.career('position','S',dict(held_by=['[[Owner]]'],status='active'))
  found=' '.join(self.errors('S.md'))
  self.assertIn('position has no status',found);self.assertIn('1–3 subdomains',found)
 def test_career_notes_have_career_first(self):
  self.career('career_term','Role',dict(kind='role',domains=['cooking']))
  self.assertIn('career as the first domain',' '.join(self.errors('Role.md')))
 def test_locale_is_a_short_language_code(self):
  self.career('career_term','Role',dict(kind='role',locale='en'))
  self.assertEqual(self.errors('Role.md'),[])
  self.career('career_term','Role',dict(kind='role',locale='English'))
  self.assertIn('invalid locale',' '.join(self.errors('Role.md')))
 def test_bridges_never_touch_career_types(self):
  # No bridge to or from the career types yet. First the registry, then the validator.
  from validate import CAREER_FOLDERS
  for bro in self.schema['relation_families']['bridge']:
   rule=self.schema['relations'][bro]
   self.assertFalse(set(rule['from'])&set(CAREER_FOLDERS),bro);self.assertFalse(set(rule['to'])&set(CAREER_FOLDERS),bro)
  self.career('position','S',dict(held_by=['[[Owner]]'],topics=['[[Topic]]'],experience_for=['[[P]]']),)
  self.assertIn('illegal from-type experience_for',' '.join(self.errors('S.md')))
  note(self.root,F('opinions'),'H',dict(type='opinion',kind='opinion',status='assessed',sources=['[[Source]]'],source_check='unchecked',check_depth='none',by=['[[Anne]]'],practiced_in=['[[S]]']))
  self.assertIn('illegal target type practiced_in → position',' '.join(self.errors('H.md')))

if __name__=='__main__':unittest.main()
