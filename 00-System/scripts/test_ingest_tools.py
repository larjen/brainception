#!/usr/bin/env python3
"""The ingestion tools: create_source_note.py and statements.py check everything before anything is written."""
import hashlib, json, shutil, tempfile, unittest
import yaml
from pathlib import Path
import testbank
import bank_schema
import create_source_note, statements

R = Path(__file__).resolve().parents[2]
ACTOR = dict(agent='Claude Code', model='Claude Opus 5.5', model_version='unknown', model_id='claude-opus-5-5', evidence='test', log='[[Log]]')


def bank():
    t = tempfile.TemporaryDirectory(); root = Path(t.name)
    testbank.copy_types(root)
    for f in ('01-Inbox/Queue', '10-Sources', '13-People', '14-Organizations', '20-Topics', '11-Claims', '15-Opinions', '16-First-principles'):
        (root / f).mkdir(parents=True)
    (root / '13-People/Anne Harper.md').write_text('---\ntype: person\n---\n', encoding='utf-8')
    owner_ref = bank_schema.write_settings(root, 'person-owner', 'en', locales_from=R)['owner']
    (root / '13-People/Kim Owner.md').write_text('---\nid: %s\ntype: person\nkind: owner\n---\n' % owner_ref, encoding='utf-8')
    (root / '14-Organizations/LinkedIn.md').write_text('---\ntype: organization\n---\n', encoding='utf-8')
    (root / '20-Topics/Sourdough and baking.md').write_text('---\ntype: topic\nkind: subdomain\ndomains:\n- cooking\n---\n', encoding='utf-8')
    (root / '20-Topics/Leadership.md').write_text('---\ntype: topic\nkind: domain\ndomains:\n- cooking\n---\n', encoding='utf-8')
    data = b'%PDF-1.4 test'; h = hashlib.sha256(data).hexdigest()
    (root / '01-Inbox/Queue/abc-advice.pdf').write_bytes(data)
    (root / '01-Inbox/Queue/queue-file-abc.json').write_text(json.dumps(dict(id='queue-file-abc', kind='file', file='01-Inbox/Queue/abc-advice.pdf',
        original_name='advice.pdf', sha256=h, bytes=len(data), received='2026-11-06', message='')), encoding='utf-8')
    return t, root


SPEC = dict(queue='queue-file-abc', title='Five tips', alias='Five tips about meetings', kind='linkedin-post', domains=['cooking'],
            authors=['Anne Harper'], publisher=['LinkedIn'], url='https://www.linkedin.com/posts/x', published='unknown', fname='anne-harper-five-tips.pdf', front_page_seen=True)


class SourceNoteTests(unittest.TestCase):
    def setUp(self):
        self.t, self.root = bank(); self.addCleanup(self.t.cleanup)

    def test_creates_folder_original_and_note(self):
        problems_found, plan = create_source_note.plan_item(self.root, SPEC, ACTOR, '2026-11-06')
        self.assertEqual(problems_found, []); create_source_note.write_plan(plan)
        self.assertEqual(plan['dst'].read_bytes(), b'%PDF-1.4 test')
        text_value = plan['note'].read_text(encoding='utf-8')
        for s in ('kind: linkedin-post', 'queue_id: queue-file-abc', "original_name: advice.pdf", 'status: unprocessed', 'url: https://www.linkedin.com/posts/x', 'received_from: Kim Owner'):
            self.assertIn(s, text_value)
        self.assertEqual(plan['missing'], [])

    def test_rejects_invalid_values_before_writing(self):
        for k, v, word_list in (('kind', 'post', 'invalid kind'), ('kind', 'interview', 'invalid kind'), ('domains', ['system'], 'invalid domain'),
                          ('url', '', 'missing url'), ('url', 'www.x.com', 'full http'), ('published', 'nov 2026', 'published'),
                          ('fname', 'Five Tips.pdf', 'fname'), ('title', 'What is strategy?', 'must not contain'), ('fname', 'five-tips.txt', 'file type')):
            problems_found, plan = create_source_note.plan_item(self.root, dict(SPEC, **{k: v}), ACTOR, '2026-11-06')
            self.assertTrue(any(word_list in f for f in problems_found), (k, v, problems_found)); self.assertIsNone(plan)
        self.assertEqual(list((self.root / '10-Sources').iterdir()), [])

    def test_source_without_sender_rejected(self):
        # the owner must approve a sender or reject the source.
        problems_found, plan = create_source_note.plan_item(self.root, dict(SPEC, authors=[], publisher=[]), ACTOR, '2026-11-06')
        self.assertTrue(any('no sender' in f for f in problems_found), problems_found); self.assertIsNone(plan)

    def test_rejects_known_file(self):
        _, plan = create_source_note.plan_item(self.root, SPEC, ACTOR, '2026-11-06'); create_source_note.write_plan(plan)
        problems_found, _ = create_source_note.plan_item(self.root, dict(SPEC, title='Another name', fname='another.pdf'), ACTOR, '2026-11-06')
        self.assertTrue(any('already exists as material' in f for f in problems_found))

    def test_sensitivity_marking_requires_owner_decision(self):
        # show the labelling and ask.
        data = b'%PDF-1.4 <pdfx:MSIP_Label_ab-1_Name>Example \\ Internal</pdfx:MSIP_Label_ab-1_Name> /MSIP_Label_ab-1_Name (Example \\\\ Internal)'
        self.assertEqual(create_source_note.sensitivity(data), ['Example \\ Internal'])
        q = self.root / '01-Inbox/Queue/queue-file-abc.json'; post = json.loads(q.read_text(encoding='utf-8'))
        (self.root / post['file']).write_bytes(data); post['sha256'] = hashlib.sha256(data).hexdigest(); q.write_text(json.dumps(post), encoding='utf-8')
        problems_found, _ = create_source_note.plan_item(self.root, SPEC, ACTOR, '2026-11-06')
        self.assertTrue(any('sensitivity label' in f for f in problems_found), problems_found)
        # A yes needs a reason from the registry; a reason without a yes is an error.
        problems_found, _ = create_source_note.plan_item(self.root, dict(SPEC, confidential=True), ACTOR, '2026-11-06')
        self.assertTrue(any('needs confidential_reasons' in f for f in problems_found), problems_found)
        problems_found, _ = create_source_note.plan_item(self.root, dict(SPEC, confidential=True, confidential_reasons=['secret']), ACTOR, '2026-11-06')
        self.assertTrue(any('needs confidential_reasons' in f for f in problems_found), problems_found)
        reason = bank_schema.names(self.root).field('confidential_reasons', 'given_in_confidence')
        problems_found, _ = create_source_note.plan_item(self.root, dict(SPEC, confidential=False, confidential_reasons=[reason]), ACTOR, '2026-11-06')
        self.assertTrue(any('without confidential: true' in f for f in problems_found), problems_found)
        problems_found, plan = create_source_note.plan_item(self.root, dict(SPEC, confidential=False), ACTOR, '2026-11-06')
        self.assertEqual(problems_found, []); create_source_note.write_plan(plan)
        text_value = plan['note'].read_text(encoding='utf-8')
        self.assertIn('sensitivity_label', text_value); self.assertNotIn('confidential:', text_value)

    def test_pdf_requires_viewed_cover_page(self):
        # publisher and title are read from the page image before the source note is written.
        spec = dict(SPEC); spec.pop('front_page_seen')
        problems_found, _ = create_source_note.plan_item(self.root, spec, ACTOR, '2026-11-06')
        self.assertTrue(any('front_page_seen' in f for f in problems_found), problems_found)

    def test_book_pdf_requires_viewed_title_page_and_colophon(self):
        # a book's colophon is often an image page; published and publisher are not written before it is seen.
        book = dict(SPEC, kind='book')
        problems_found, _ = create_source_note.plan_item(self.root, book, ACTOR, '2026-11-06')
        self.assertTrue(any('colophon_seen' in f for f in problems_found), problems_found)
        self.assertEqual(create_source_note.plan_item(self.root, dict(book, colophon_seen=True), ACTOR, '2026-11-06')[0], [])
        self.assertEqual(create_source_note.plan_item(self.root, SPEC, ACTOR, '2026-11-06')[0], [])  # other kinds are unchanged

    def test_front_page_range(self):
        self.assertEqual(create_source_note.page_range('3', 10), [3])
        self.assertEqual(create_source_note.page_range('1-6', 10), [1, 2, 3, 4, 5, 6])
        for bad in ('0-2', '4-2', '1-11', '1-13', 'a', ''):
            with self.assertRaises(ValueError):
                create_source_note.page_range(bad, 40 if bad == '1-13' else 10)

    def test_add_mentions_to_existing_source(self):
        # mentioned actors with a note can be added to a source after creation, with ai_history.
        _, plan = create_source_note.plan_item(self.root, SPEC, ACTOR, '2026-11-06'); create_source_note.write_plan(plan)
        problems_found, new_items = create_source_note.add_mentions(self.root, plan['note'], ['Unknown Person'], ACTOR, '2026-11-07')
        self.assertTrue(problems_found)
        (self.root / '13-People/Nora Testwell.md').write_text('---\ntype: person\n---\n', encoding='utf-8')
        problems_found, new_items = create_source_note.add_mentions(self.root, plan['note'], ['Nora Testwell', 'Anne Harper'], ACTOR, '2026-11-07', apply=True)
        self.assertEqual((problems_found, new_items), ([], ['Nora Testwell']))
        text_value = plan['note'].read_text(encoding='utf-8')
        self.assertIn("mentions:\n- '[[Nora Testwell]]'", text_value); self.assertIn('action: relations', text_value)

    def test_read_sets_read_depth_with_ai_history(self):
        # read_depth, read_scope and read_date are set with the tool; a lowering is rejected.
        import yaml
        _, plan = create_source_note.plan_item(self.root, SPEC, ACTOR, '2026-11-06'); create_source_note.write_plan(plan)
        problems_found, _ = create_source_note.set_read(self.root, plan['note'], 'full', None, ACTOR, '2026-11-07')
        self.assertTrue(problems_found)  # full requires a scope
        problems_found, changed_fields = create_source_note.set_read(self.root, plan['note'], 'main-text', 'pp. 1–4', ACTOR, '2026-11-07', apply=True)
        self.assertEqual(problems_found, []); self.assertEqual(changed_fields['read_depth'], 'main-text')
        d = yaml.safe_load(plan['note'].read_text(encoding='utf-8').split('---', 2)[1])
        self.assertEqual((d['read_depth'], d['read_scope'], d['read_date']), ('main-text', 'pp. 1–4', '2026-11-07'))
        self.assertEqual(d['ai_history'][-1]['action'], 'extraction')
        import validate
        self.assertEqual(validate.validate_ai_history(d), [])
        problems_found, _ = create_source_note.set_read(self.root, plan['note'], 'summary', None, ACTOR, '2026-11-08', apply=True)
        self.assertTrue(any('lower' in f for f in problems_found), problems_found)

    def test_received_duplicate_recorded(self):
        # the same bytes received again are registered in provenance, and the queue entry is removed.
        _, plan = create_source_note.plan_item(self.root, SPEC, ACTOR, '2026-11-06'); create_source_note.write_plan(plan)
        data = b'%PDF-1.4 test'; (self.root / '01-Inbox/Queue/def-again.pdf').write_bytes(data)
        (self.root / '01-Inbox/Queue/queue-file-def000000000.json').write_text(json.dumps(dict(id='queue-file-def000000000', kind='file', file='01-Inbox/Queue/def-again.pdf',
            original_name='again.pdf', sha256=hashlib.sha256(data).hexdigest(), bytes=len(data), received='2026-11-07', message='')), encoding='utf-8')
        self.assertEqual(create_source_note.register_duplicate(self.root, 'queue-file-def000000000', plan['note'], ACTOR, '2026-11-07', apply=True), [])
        text_value = plan['note'].read_text(encoding='utf-8')
        self.assertIn('received_again:', text_value); self.assertIn('original_name: again.pdf', text_value)
        self.assertFalse((self.root / '01-Inbox/Queue/queue-file-def000000000.json').exists())

    def test_added_and_repeated_file_keep_the_link_and_the_fetch(self):
        # a file that took a queued link's place keeps the link and the fetch in its origin, also with --add and --duplicate.
        _, plan = create_source_note.plan_item(self.root, SPEC, ACTOR, '2026-11-06'); create_source_note.write_plan(plan)
        data = b'%PDF-1.7 attachment fetched from the link'; (self.root / '01-Inbox/Queue/jkl.pdf').write_bytes(data)
        q = dict(id='queue-file-0cd000000000', kind='file', file='01-Inbox/Queue/jkl.pdf', original_name='attachment.pdf',
                 sha256=hashlib.sha256(data).hexdigest(), bytes=len(data), received='2026-11-08',
                 link=dict(id='queue-link-0ef000000000', url='https://example.org/attachment.pdf', received='2026-11-07', message='belongs here'),
                 fetched=dict(url='https://example.org/attachment.pdf', date='2026-11-08', tool='fetch_webpage.py', final_url='https://cdn.example.org/attachment.pdf'))
        qp = self.root / '01-Inbox/Queue/queue-file-0cd000000000.json'; qp.write_text(json.dumps(q), encoding='utf-8')
        self.assertEqual(create_source_note.add_material(self.root, q['id'], plan['note'], 'anne-harper-attachment.pdf', "the report's attachment", ACTOR, '2026-11-08', apply=True), [])
        prov = yaml.safe_load(plan['note'].read_text(encoding='utf-8').split('---', 2)[1])['materials'][1]['provenance']
        self.assertEqual((prov['link_queue_id'], prov['link_received'], prov['message']), ('queue-link-0ef000000000', '2026-11-07', 'belongs here'))
        self.assertEqual((prov['source'], prov['url'], prov['fetched'], prov['final_url']), ('web', 'https://example.org/attachment.pdf', '2026-11-08', 'https://cdn.example.org/attachment.pdf'))
        self.assertNotIn('received_from', prov)  # a tool fetched the file
        self.assertEqual(prov['role'], "the report's attachment")
        # The same bytes fetched once more from another link: the receipt keeps that link too.
        q2 = dict(q, id='queue-file-0cd000000001', received='2026-11-09', link=dict(id='queue-link-0ef000000001', received='2026-11-09'))
        (self.root / '01-Inbox/Queue/jkl.pdf').write_bytes(data)
        (self.root / '01-Inbox/Queue/queue-file-0cd000000001.json').write_text(json.dumps(q2), encoding='utf-8')
        self.assertEqual(create_source_note.register_duplicate(self.root, q2['id'], plan['note'], ACTOR, '2026-11-09', apply=True), [])
        again = yaml.safe_load(plan['note'].read_text(encoding='utf-8').split('---', 2)[1])['materials'][1]['provenance']['received_again'][0]
        self.assertEqual((again['link_queue_id'], again['source'], again['fetched']), ('queue-link-0ef000000001', 'web', '2026-11-08'))
        self.assertNotIn('received_from', again)

    def test_new_file_added_to_existing_source(self):
        # a new file for a source is saved unchanged, registered with origin and role, and the queue entry is removed.
        _, plan = create_source_note.plan_item(self.root, SPEC, ACTOR, '2026-11-06'); create_source_note.write_plan(plan)
        data = b'\xff\xd8\xff image'; (self.root / '01-Inbox/Queue/ghi.jpeg').write_bytes(data)
        q = dict(id='queue-file-0ab000000000', kind='file', file='01-Inbox/Queue/ghi.jpeg', original_name='123.jpeg',
                 sha256=hashlib.sha256(data).hexdigest(), bytes=len(data), received='2026-11-07', message='')
        (self.root / '01-Inbox/Queue/queue-file-0ab000000000.json').write_text(json.dumps(q), encoding='utf-8')
        args = (self.root, 'queue-file-0ab000000000', plan['note'])
        self.assertTrue(any('file type' in f for f in create_source_note.add_material(*args, 'anne-harper-attachment.png', 'infographic', ACTOR, '2026-11-07')))
        self.assertTrue(any('role' in f for f in create_source_note.add_material(*args, 'anne-harper-attachment.jpeg', ' ', ACTOR, '2026-11-07')))
        self.assertEqual(create_source_note.add_material(*args, 'anne-harper-attachment.jpeg', "the post's infographic", ACTOR, '2026-11-07', apply=True), [])
        saved = plan['note'].parent / 'Source-material/anne-harper-attachment.jpeg'
        self.assertEqual(saved.read_bytes(), data)
        d = yaml.safe_load(plan['note'].read_text(encoding='utf-8').split('---', 2)[1])
        self.assertEqual([m['kind'] for m in d['materials']][:2], ['original-file', 'original-file'])
        self.assertEqual(d['materials'][1]['provenance']['role'], "the post's infographic")
        self.assertIn('Material registered only', str(d['ai_history'][-1]))
        self.assertFalse((self.root / '01-Inbox/Queue/queue-file-0ab000000000.json').exists())
        # The same file again is now a duplicate.
        (self.root / '01-Inbox/Queue/queue-file-0ab000000000.json').write_text(json.dumps(q), encoding='utf-8'); (self.root / '01-Inbox/Queue/ghi.jpeg').write_bytes(data)
        self.assertTrue(any('--duplicate' in f for f in create_source_note.add_material(*args, 'anne-harper-other.jpeg', 'x', ACTOR, '2026-11-07')))

    def test_added_file_with_sensitivity_label_requires_owner_decision(self):
        # --add asks for the owner's decision like --spec, and keeps the label in the provenance.
        _, plan = create_source_note.plan_item(self.root, SPEC, ACTOR, '2026-11-06'); create_source_note.write_plan(plan)
        data = b'%PDF-1.4 <pdfx:MSIP_Label_ab-1_Name>Example Internal</pdfx:MSIP_Label_ab-1_Name>'; (self.root / '01-Inbox/Queue/jkl.pdf').write_bytes(data)
        (self.root / '01-Inbox/Queue/queue-file-0cd000000000.json').write_text(json.dumps(dict(id='queue-file-0cd000000000', kind='file',
            file='01-Inbox/Queue/jkl.pdf', original_name='attachment.pdf', sha256=hashlib.sha256(data).hexdigest(), bytes=len(data), received='2026-11-07', message='')), encoding='utf-8')
        args = (self.root, 'queue-file-0cd000000000', plan['note'], 'anne-harper-attachment.pdf', 'attachment', ACTOR, '2026-11-07')
        self.assertTrue(any('sensitivity label' in f for f in create_source_note.add_material(*args, apply=True)))
        self.assertTrue(any('needs confidential_reasons' in f for f in create_source_note.add_material(*args, apply=True, confidential=True)))
        reason = bank_schema.names(self.root).field('confidential_reasons', 'given_in_confidence')
        self.assertEqual(create_source_note.add_material(*args, apply=True, confidential=True, reasons=[reason]), [])
        d = yaml.safe_load(plan['note'].read_text(encoding='utf-8').split('---', 2)[1])
        self.assertEqual((d['confidential'], d['confidential_reasons']), (True, [reason]))
        self.assertEqual(d['materials'][-1]['provenance']['sensitivity_label'], ['Example Internal'])

    def test_image_gets_pdf_wrapping(self):
        # a JPEG image gets a byte-identical PDF wrapper as a second material entry.
        try:
            import pikepdf, io  # noqa: F401
            from PIL import Image
        except ImportError:
            self.skipTest('requires the pdf environment')
        buf = io.BytesIO(); Image.new('RGB', (40, 30), 'white').save(buf, 'JPEG'); data = buf.getvalue()
        q = self.root / '01-Inbox/Queue/queue-file-abc.json'; post = json.loads(q.read_text(encoding='utf-8'))
        (self.root / post['file']).unlink(); post['file'] = '01-Inbox/Queue/abc-page.jpg'
        (self.root / post['file']).write_bytes(data); post['sha256'] = hashlib.sha256(data).hexdigest(); q.write_text(json.dumps(post), encoding='utf-8')
        problems_found, plan = create_source_note.plan_item(self.root, dict(SPEC, fname='newspaper-page.jpg'), ACTOR, '2026-11-06')
        self.assertEqual(problems_found, []); create_source_note.write_plan(plan)
        text_value = plan['note'].read_text(encoding='utf-8')
        self.assertIn('newspaper-page-pdf-wrapper.pdf', text_value); self.assertIn('jpeg-in-pdf-wrapper', text_value)
        self.assertTrue(plan['pdst'].read_bytes().startswith(b'%PDF'))

    def test_other_image_format_is_rejected_with_a_message(self):
        # wrap_image embeds only JPEG; a PNG is stopped before anything is written.
        q = self.root / '01-Inbox/Queue/queue-file-abc.json'; post = json.loads(q.read_text(encoding='utf-8'))
        data = b'\x89PNG\r\n\x1a\n'; (self.root / post['file']).unlink(); post['file'] = '01-Inbox/Queue/abc-page.png'
        (self.root / post['file']).write_bytes(data); post['sha256'] = hashlib.sha256(data).hexdigest(); q.write_text(json.dumps(post), encoding='utf-8')
        problems_found, plan = create_source_note.plan_item(self.root, dict(SPEC, fname='newspaper-page.png'), ACTOR, '2026-11-06')
        self.assertIsNone(plan)
        self.assertTrue(any('only a JPEG image' in f for f in problems_found))

    def test_shows_missing_actors(self):
        _, plan = create_source_note.plan_item(self.root, dict(SPEC, authors=['Unknown Person']), ACTOR, '2026-11-06')
        self.assertEqual(plan['missing'], ['Unknown Person'])

    def test_product_in_mentions_is_not_missing(self):
        # a mentioned product with a note is found at creation, as with --mentions; a product is still no sender.
        (self.root / '17-Products').mkdir(); (self.root / '17-Products/ChatGPT.md').write_text('---\ntype: product\n---\n', encoding='utf-8')
        _, plan = create_source_note.plan_item(self.root, dict(SPEC, mentions=['ChatGPT', 'Unknown Product']), ACTOR, '2026-11-06')
        self.assertEqual(plan['missing'], ['Unknown Product'])
        _, plan = create_source_note.plan_item(self.root, dict(SPEC, publisher=['ChatGPT']), ACTOR, '2026-11-06')
        self.assertEqual(plan['missing'], ['ChatGPT'])

    def test_new_file_added_with_relative_source_path(self):
        # --source may be given relative to the bank; the dry run and --apply both go through.
        _, plan = create_source_note.plan_item(self.root, SPEC, ACTOR, '2026-11-06'); create_source_note.write_plan(plan)
        data = b'\xff\xd8\xff image'; (self.root / '01-Inbox/Queue/ghi.jpeg').write_bytes(data)
        (self.root / '01-Inbox/Queue/queue-file-0ab000000000.json').write_text(json.dumps(dict(id='queue-file-0ab000000000', kind='file',
            file='01-Inbox/Queue/ghi.jpeg', original_name='123.jpeg', sha256=hashlib.sha256(data).hexdigest(), bytes=len(data), received='2026-11-07', message='')), encoding='utf-8')
        rel = plan['note'].relative_to(self.root).as_posix()
        args = (self.root, 'queue-file-0ab000000000', rel, 'anne-harper-attachment.jpeg', "the post's infographic", ACTOR, '2026-11-07')
        self.assertEqual(create_source_note.add_material(*args), [])
        self.assertEqual(create_source_note.add_material(*args, apply=True), [])
        self.assertEqual((plan['note'].parent / 'Source-material/anne-harper-attachment.jpeg').read_bytes(), data)
        self.assertIn('path: %s/Source-material/anne-harper-attachment.jpeg' % Path(rel).parent.as_posix(), plan['note'].read_text(encoding='utf-8'))


PDF = dict(kind='pdf', page=2, quote='q')
TXT = dict(kind='text_finding', section='00:01:02')


class StatementTests(unittest.TestCase):
    def setUp(self):
        self.t, self.root = bank(); self.addCleanup(self.t.cleanup)
        (self.root / '10-Sources/K').mkdir(); (self.root / '10-Sources/K/Reading-edition.md').write_text('x', encoding='utf-8')
        (self.root / '15-Opinions/The owner thinks.md').write_text('---\nid: o\ntype: opinion\norigin: own\n---\n# x\n', encoding='utf-8')
        (self.root / '11-Claims/Old.md').write_text('---\nid: c\ntype: claim\norigin: agent\nsources: []\n---\n# Old\n', encoding='utf-8')

    def spec(self, **new_item):
        n = dict(type='opinion', kind='advice', title='Ask before you accuse', domains=['cooking'], topics=['Sourdough and baking'], by=['Anne Harper'],
                 summary='s', scope_section='a', check='k', counterpoint='m', proposals=[dict(label='Related', target='The owner thinks', why='w')])
        n.update(new_item)
        return dict(actor='', date='2026-11-06', sources=dict(K=dict(link='[[K]]', reading='10-Sources/K/Reading-edition.md')),
                    items=[dict(source='K', quote='q', new=n)])

    def test_valid_pdf_statement(self):
        problems_found, plans = statements.check_results(self.root, self.spec(), citer=lambda *a: (PDF, None))
        self.assertEqual(problems_found, [])
        category_name, data = statements.build_statements(self.root, plans[0], ACTOR, '2026-11-06')
        self.assertIn('text_citations', data.decode()); self.assertIn('(PDF page 2)', data.decode())

    def test_relation_and_proposal_need_label_and_why(self):
        # Everything is checked before anything is built, so a missing label or why is a problem, not a KeyError.
        rel = dict(field='answers', target='Old', why='w')
        problems_found, _ = statements.check_results(self.root, self.spec(relations=[rel], proposals=[dict(target='The owner thinks', label='Related')]),
                                                     citer=lambda *a: (PDF, None))
        self.assertTrue(any('a relation must have label and why' in f for f in problems_found), problems_found)
        self.assertTrue(any('a proposal must have label and why' in f for f in problems_found), problems_found)

    def test_relation_to_the_owners_note_is_refused(self):
        # a connection to the owner's note is a proposal in the body text, never a relation in metadata.
        rel = dict(field='challenges', label='Challenges', target='The owner thinks', why='w')
        for spec in (self.spec(type='claim', kind='assertion', confidence='low', relations=[rel]),
                     dict(self.spec(), items=[dict(source='K', quote='q', existing=dict(path='11-Claims/Old.md', check='k', relations=[rel]))])):
            problems_found, _ = statements.check_results(self.root, spec, citer=lambda *a: (PDF, None))
            self.assertTrue(any("relation to the owner's note" in f and 'The owner thinks' in f for f in problems_found), problems_found)
        self.assertEqual(statements.check_results(self.root, self.spec(), citer=lambda *a: (PDF, None))[0], [])  # as a proposal it goes through

    def test_unchecked_existing_note_keeps_its_depth(self):
        # a bound quote from one new source does not raise a note whose source check is not done; the note stays valid.
        old = self.root / '11-Claims/Old.md'
        old.write_text('---\nid: c\ntype: claim\norigin: agent\nsources: []\nsource_check: unchecked\ncheck_depth: none\n---\n# Old\n', encoding='utf-8')
        spec = dict(self.spec(), items=[dict(source='K', quote='q', existing=dict(path='11-Claims/Old.md', check='k'))])
        problems_found, plans = statements.check_results(self.root, spec, citer=lambda *a: (PDF, None))
        self.assertEqual(problems_found, [])
        d = yaml.safe_load(statements.build_statements(self.root, plans[0], ACTOR, '2026-11-06')[1].decode().split('---')[1])
        self.assertEqual((d['source_check'], d['check_depth']), ('unchecked', 'none'))
        self.assertEqual(d['sources'], ['[[K]]'])
        old.write_text(old.read_text(encoding='utf-8').replace('unchecked', 'checked'), encoding='utf-8')
        d = yaml.safe_load(statements.build_statements(self.root, plans[0], ACTOR, '2026-11-06')[1].decode().split('---')[1])
        self.assertNotEqual(d['check_depth'], 'none')

    def test_anchor_is_passed_on_to_the_binding(self):
        # a quote that stands in several blocks is bound by the anchor the item names; without one it is still refused.
        calls = []
        def citer(*a):
            calls.append(a)
            return (PDF, None) if len(a) == 4 else (None, 'The quote stands in several checked text blocks')
        spec = self.spec()
        problems_found, _ = statements.check_results(self.root, spec, citer=citer)
        self.assertTrue(any('quote rejected' in f and 'several checked text blocks' in f for f in problems_found), problems_found)
        self.assertEqual(len(calls[-1]), 3)
        spec['items'][0]['anchor'] = ' p0005-b0007 '
        problems_found, _ = statements.check_results(self.root, spec, citer=citer)
        self.assertEqual(problems_found, [])
        self.assertEqual(calls[-1][3], 'p0005-b0007')
        for bad in ('', '  ', 7, ['p0005-b0007']):
            spec['items'][0]['anchor'] = bad
            problems_found, _ = statements.check_results(self.root, spec, citer=citer)
            self.assertTrue(any('"anchor" must be' in f for f in problems_found), (bad, problems_found))

    def test_unbound_quote_is_written_without_binding(self):
        # a quote on an uncertain PDF page can be written unbound, with page and reason in the source check.
        reject = lambda *a: (None, 'The quote is missing, changed, on an uncertain page or found in several places')
        spec = self.spec()
        problems_found, _ = statements.check_results(self.root, spec, citer=reject)
        self.assertTrue(any('quote rejected' in f and '"unbound"' in f for f in problems_found), problems_found)
        spec['items'][0]['unbound'] = dict(page=4, reason='the page has an unsettled cell')
        problems_found, _ = statements.check_results(self.root, spec, citer=reject)
        self.assertTrue(any('only to a PDF reading edition' in f for f in problems_found), problems_found)
        (self.root / '10-Sources/K/Reading-edition.md').write_text('---\ntype: source_text\nformat: %s\n---\nx' % sorted(__import__('pdf_contract').FORMATS)[0], encoding='utf-8')
        problems_found, plans = statements.check_results(self.root, spec, citer=reject)
        self.assertEqual(problems_found, [])
        text_value = statements.build_statements(self.root, plans[0], ACTOR, '2026-11-06')[1].decode()
        self.assertNotIn('text_citations', text_value)
        self.assertIn('(PDF page 4)', text_value)
        self.assertIn('The quote is not bound to the reading edition: the page has an unsettled cell', text_value)
        d = yaml.safe_load(text_value.split('---')[1])
        self.assertTrue(__import__('depth_levels').has_location(d, text_value.split('---', 2)[2]))
        problems_found, _ = statements.check_results(self.root, spec, citer=lambda *a: (PDF, None))
        self.assertTrue(any('can be bound' in f for f in problems_found), problems_found)
        spec['items'][0]['unbound'] = dict(page=0, reason='')
        self.assertTrue(any('"unbound" must be' in f for f in statements.check_results(self.root, spec, citer=reject)[0]))

    def test_statement_from_the_checked_part_of_a_partly_checked_page(self):
        # a cut-off fact box leaves the page partly checked, so the binding refuses every quote from it. A quote
        # from the body text is written unbound, with the page and what is unsettled in the source check section.
        reject = lambda *a: (None, 'The quote is missing, changed, on an uncertain page or found in several places')
        (self.root / '10-Sources/K/Reading-edition.md').write_text('---\ntype: source_text\nformat: %s\n---\nx' % sorted(__import__('pdf_contract').FORMATS)[0], encoding='utf-8')
        spec = self.spec()
        reason = 'the fact box at the top of the page is cut off in the printout; the quote stands in the body text outside the box and is seen on the page image'
        spec['items'][0]['unbound'] = dict(page=6, reason=reason)
        problems_found, plans = statements.check_results(self.root, spec, citer=reject)
        self.assertEqual(problems_found, [])
        text_value = statements.build_statements(self.root, plans[0], ACTOR, '2026-11-06')[1].decode()
        self.assertNotIn('text_citations', text_value)  # no binding is invented
        self.assertIn('(PDF page 6)', text_value)
        self.assertIn('The quote is not bound to the reading edition: ' + reason, text_value)
        d = yaml.safe_load(text_value.split('---')[1])
        self.assertTrue(__import__('depth_levels').has_location(d, text_value.split('---', 2)[2]))

    def test_contribution_to_existing_tension(self):
        # a relation to a tension gives a line under the new-contributions heading and an ai_history entry on the tension.
        import yaml
        (self.root / '12-Tensions').mkdir(exist_ok=True)
        sp = self.root / '12-Tensions/Price versus quality.md'
        sp.write_text("---\nid: tension-t\ntype: tension\nstatus: candidate\nbetween:\n- '[[A]]'\n- '[[B]]'\n---\n# Price versus quality\n\n## New contributions\n\n- [[Older]] (X): y\n\n## Navigation\n\nz\n", encoding='utf-8')
        rel = dict(field='answers', label='Answers', target='Price versus quality', why='the shop chooses quality')
        problems_found, plans = statements.check_results(self.root, self.spec(relations=[rel]), citer=lambda *a: (PDF, None))
        self.assertEqual(problems_found, [])
        [(note_path_value, data)] = statements.tension_contribution(self.root, plans, ACTOR, '2026-11-14')
        self.assertEqual(note_path_value, sp)
        text_value = data.decode()
        self.assertIn('- [[Older]] (X): y\n- [[Ask before you accuse]] (Anne Harper, from [[K]], PDF page 2; check: ', text_value)
        self.assertIn('the shop chooses quality (agent\'s contribution 2026-11-14)\n\n## Navigation', text_value)
        d = yaml.safe_load(text_value.split('---', 2)[1])
        self.assertEqual(d['between'], ['[[A]]', '[[B]]'])
        self.assertEqual(d['ai_history'][-1]['action'], 'relations')
        sp.write_bytes(data)  # the same contribution is not added twice
        self.assertEqual(statements.tension_contribution(self.root, plans, ACTOR, '2026-11-14'), [])

    def test_domains_derived_from_topics(self):
        """if domains is left out, the topics' domains are written."""
        _, plans = statements.check_results(self.root, self.spec(domains=None), citer=lambda *a: (PDF, None))
        data = statements.build_statements(self.root, plans[0], ACTOR, '2026-11-06')[1].decode()
        self.assertIn('domains:\n- cooking', data)

    def test_spec_author_recorded(self):
        # ai_history distinguishes the model that wrote the specification from the one that applied it.
        _, plans = statements.check_results(self.root, self.spec(), citer=lambda *a: (PDF, None))
        author_info = dict(ACTOR, agent='Subagent', model='Model B', model_id='model-b', evidence="The subagent's statement.")
        data = statements.build_statements(self.root, plans[0], ACTOR, '2026-11-06', author_info)[1].decode()
        self.assertIn('model_id: model-b', data); self.assertIn('applied with statements.py by', data)
        self.assertEqual(statements.author_actor(ACTOR, dict(ACTOR)), ACTOR)

    def test_fix_note_from_same_day(self):
        # a newly created note is corrected, and the old text goes into the history.
        _, plans = statements.check_results(self.root, self.spec(), citer=lambda *a: (PDF, None))
        category_name, data = statements.build_statements(self.root, plans[0], ACTOR, '2026-11-06'); plans[0]['path'].write_bytes(data)
        note = plans[0]['path']
        self.assertTrue(any(f.startswith('the note was not created 2026-11-07;') and 'use source-check or write-log for the rest' in f
                            for f in statements.correct_section(self.root, note, 'Scope', 'new scope', ACTOR, '2026-11-07')))
        self.assertTrue(statements.correct_section(self.root, note, 'Scope', 'x', dict(ACTOR, agent='Other'), '2026-11-06'))
        self.assertEqual(statements.correct_section(self.root, note, 'Scope', 'new scope', ACTOR, '2026-11-06', apply=True), [])
        text_value = note.read_text(encoding='utf-8')
        self.assertIn('## Scope\n\nnew scope', text_value); self.assertIn('history:', text_value)
        hist = next((self.root / '.archive/history/notes').glob('*.md')).read_text(encoding='utf-8')
        self.assertIn('## Scope\n\na', hist)

    def test_fix_summary_under_type_line(self):
        # the summary is found in a note as it lies on disk, with the generated type line under the title,
        # and the type line is not part of what is replaced.
        _, plans = statements.check_results(self.root, self.spec(), citer=lambda *a: (PDF, None))
        note = plans[0]['path']
        data = statements.build_statements(self.root, plans[0], ACTOR, '2026-11-06')[1].decode()
        line = '[[README|Start]] › [[Leadership]] · **Advice** · by [[Anne Harper]]\n'
        for text_value, new_item in ((data, 'new summary'), (data.replace('# Ask before you accuse\n', '# Ask before you accuse\n\n' + line, 1), 'another summary')):
            note.write_text(text_value, encoding='utf-8')
            self.assertEqual(statements.correct_section(self.root, note, 'summary', new_item, ACTOR, '2026-11-06'), [])
            self.assertEqual(statements.correct_section(self.root, note, 'summary', new_item, ACTOR, '2026-11-06', apply=True), [])
            after = note.read_text(encoding='utf-8')
            self.assertIn('\n\n%s\n\n## Verbatim or faithful rendering' % new_item, after)
            self.assertNotIn('\ns\n', after)
            if line in text_value:
                self.assertIn('# Ask before you accuse\n\n' + line + '\nanother summary\n', after)
            for f in (self.root / '.archive/history/notes').glob('*.md'):
                f.unlink()
        self.assertEqual(statements.correct_section(self.root, note, 'summary', 'another summary', ACTOR, '2026-11-06'), ['the text is unchanged'])

    def test_fix_connection_sections(self):
        # the sections for connections and proposed connections are corrected with the replaced text in the history.
        rel = dict(field='related', label='Related', target='Old', why='because')
        _, plans = statements.check_results(self.root, self.spec(relations=[rel]), citer=lambda *a: (PDF, None))
        note = plans[0]['path']; note.write_bytes(statements.build_statements(self.root, plans[0], ACTOR, '2026-11-06')[1])
        fix = lambda section, text, **kw: statements.correct_section(self.root, note, section, text, ACTOR, '2026-11-06', **kw)
        # A proposal keeps its marker and points to an existing note; the dry run writes nothing.
        self.assertTrue(any('must end with its marker' in f for f in fix('Proposed connections', '- Related [[The owner thinks]]: w')))
        self.assertIn('link target does not exist: Does not exist', fix('Proposed connections', '- Related [[Does not exist]]: w (agent\'s proposal 2026-11-06)'))
        self.assertTrue(any('must be `- <label> [[<target>]]: <why>`' in f for f in fix('Proposed connections', 'free text')))
        before = note.read_bytes()
        self.assertEqual(fix('Proposed connections', '- Related [[The owner thinks]]: w without parentheses (agent\'s proposal 2026-11-06)'), [])
        self.assertEqual(note.read_bytes(), before)
        self.assertEqual(fix('Proposed connections', '- Related [[The owner thinks]]: w without parentheses (agent\'s proposal 2026-11-06)', apply=True), [])
        # In the connections section the targets follow metadata; a longer text that begins with the old one is still traced.
        self.assertTrue(any('must stay the same (Old)' in f for f in fix('Connections', '- Related [[The owner thinks]]: because')))
        self.assertEqual(fix('Connections', '- Related [[Old]]: because that is how it is', apply=True), [])
        text_value = note.read_text(encoding='utf-8')
        self.assertIn('## Connections\n\n- Related [[Old]]: because that is how it is\n', text_value)
        self.assertIn('## Proposed connections\n\n- Related [[The owner thinks]]: w without parentheses (agent\'s proposal 2026-11-06)\n', text_value)
        d = yaml.safe_load(text_value.split('---', 2)[1])
        self.assertEqual(d['related'], ['[[Old]]'])
        self.assertEqual([e['action'] for e in d['ai_history'][-2:]], ['relations', 'relations'])
        hist = next((self.root / '.archive/history/notes').glob('*.md')).read_text(encoding='utf-8')
        self.assertIn('## Proposed connections\n\n- Related [[The owner thinks]]: w (agent\'s proposal 2026-11-06)', hist)
        self.assertIn('## Connections\n\n- Related [[Old]]: because\n', hist)

    def test_extension_appends_to_existing_sections_and_doubled_heading_is_still_corrected(self):
        # an extension adds its proposal to the section the note has. A note that already carries the heading twice
        # (from before the fix) can still have today's line corrected.
        old = self.root / '11-Claims/Old.md'
        old.write_text('---\nid: c\ntype: claim\norigin: agent\ncreated: \'2026-10-01\'\nsources: []\n---\n# Old\n\nSummary.\n\n'
                       '## Proposed connections\n\n- Related [[The owner thinks]]: old proposal (agent\'s proposal 2026-10-01)\n\n'
                       '## Navigation\n\nx\n', encoding='utf-8')
        s = self.spec(); s['items'] = [dict(source='K', quote='q', existing=dict(path='11-Claims/Old.md', check='k',
            proposals=[dict(label='Related', target='The owner thinks', why='new')]))]
        problems_found, plans = statements.check_results(self.root, s, citer=lambda *a: (PDF, None))
        self.assertEqual(problems_found, [])
        built = statements.build_statements(self.root, plans[0], ACTOR, '2026-11-06')[1].decode('utf-8')
        self.assertEqual(built.count('## Proposed connections'), 1)
        older = '- Related [[The owner thinks]]: old proposal (agent\'s proposal 2026-10-01)\n'
        today = '- Related [[The owner thinks]]: new (agent\'s proposal 2026-11-06)\n'
        self.assertIn(older + today, built)
        self.assertLess(built.index(today), built.index('## Navigation'))
        self.assertTrue(built.rstrip().endswith('x'))
        # The same note as the tool wrote it before the fix: today's line under a second heading of the same name.
        old.write_text(built.replace(older + today, older + '\n## Proposed connections\n\n' + today), encoding='utf-8')
        self.assertEqual(old.read_text(encoding='utf-8').count('## Proposed connections'), 2)
        fixed = '- Related [[The owner thinks]]: new and corrected (agent\'s proposal 2026-11-06)'
        self.assertEqual(statements.correct_section(self.root, old, 'Proposed connections', fixed, ACTOR, '2026-11-06', apply=True), [])
        text_value = old.read_text(encoding='utf-8')
        self.assertIn(older, text_value)
        self.assertIn(fixed + '\n', text_value)

    def test_fix_todays_lines_in_an_older_note(self):
        # in a note created earlier, only the lines the same actor added today under the two connection headings
        # can be corrected; older lines, other sections and another actor's lines are refused.
        (self.root / '11-Claims/Second.md').write_text('---\nid: c2\ntype: claim\norigin: agent\n---\n# Second\n', encoding='utf-8')
        (self.root / '11-Claims/Third.md').write_text('---\nid: c3\ntype: claim\norigin: agent\n---\n# Third\n', encoding='utf-8')
        old = self.root / '11-Claims/Old.md'
        old.write_text('---\nid: c\ntype: claim\norigin: agent\ncreated: \'2026-10-01\'\nsources: []\nrelated:\n- "[[Third]]"\n---\n# Old\n\nSummary.\n\n'
                       '## Connections\n\n- Related [[Third]]: old reason\n\n'
                       '## Proposed connections\n\n- Related [[The owner thinks]]: old proposal (agent\'s proposal 2026-10-01)\n', encoding='utf-8')
        s = self.spec(); s['items'] = [dict(source='K', quote='q', existing=dict(path='11-Claims/Old.md', check='k',
            relations=[dict(field='related', label='Related', target='Second', why='because')],
            proposals=[dict(label='Related', target='The owner thinks', why='w (check: context)')]))]
        problems_found, plans = statements.check_results(self.root, s, citer=lambda *a: (PDF, None))
        self.assertEqual(problems_found, [])
        old.write_bytes(statements.build_statements(self.root, plans[0], ACTOR, '2026-11-06')[1])
        fix = lambda section, text, actor=ACTOR, date='2026-11-06', **kw: statements.correct_section(self.root, old, section, text, actor, date, **kw)
        # Other sections of an older note are still refused, and so is another actor or another day.
        self.assertTrue(any('only lines the same actor added today' in f for f in fix('summary', 'New summary.')))
        other = dict(ACTOR, model_id='another-model')
        older = '- Related [[The owner thinks]]: old proposal (agent\'s proposal 2026-10-01)\n'
        today_line = '- Related [[The owner thinks]]: w (agent\'s proposal 2026-11-06)'
        # the extension put today's proposal in the section the note already had, not under a second heading.
        self.assertEqual(old.read_text(encoding='utf-8').count('## Proposed connections'), 1)
        self.assertIn(older + '- Related [[The owner thinks]]: w (check: context) (agent\'s proposal 2026-11-06)\n', old.read_text(encoding='utf-8'))
        today = older + today_line
        self.assertTrue(any('no line under Proposed connections is shown to be added' in f for f in fix('Proposed connections', today, actor=other)))
        self.assertTrue(any('no line under Proposed connections is shown to be added' in f for f in fix('Proposed connections', today, date='2026-11-07')))
        # The older proposal is given back verbatim; only today's line is corrected.
        self.assertTrue(any('must stay verbatim' in f for f in fix('Proposed connections', today_line)))
        self.assertEqual(fix('Proposed connections', today), [])
        self.assertTrue(any('adds no line' in f for f in fix('Proposed connections', today + '\n- Related [[Second]]: new (agent\'s proposal 2026-11-06)')))
        self.assertTrue(any('keeps the marker of the day it was added' in f for f in fix('Proposed connections', older + '- Related [[The owner thinks]]: w (agent\'s proposal 2026-10-01)')))
        self.assertEqual(fix('Proposed connections', today, apply=True), [])
        # Connections: the older line stays verbatim; today's line, named in today's relations entry, may be reworded.
        self.assertTrue(any('must stay verbatim' in f for f in fix('Connections', '- Related [[Third]]: new reason\n- Related [[Second]]: because')))
        self.assertEqual(fix('Connections', '- Related [[Third]]: old reason\n- Related [[Second]]: because the source says so', apply=True), [])
        text_value = old.read_text(encoding='utf-8')
        self.assertIn('- Related [[Third]]: old reason\n- Related [[Second]]: because the source says so\n', text_value)
        self.assertIn('- Related [[The owner thinks]]: old proposal (agent\'s proposal 2026-10-01)\n', text_value)
        self.assertIn(today + '\n', text_value)
        self.assertNotIn('(check: context)', text_value)
        hist = next((self.root / '.archive/history/notes').glob('*.md')).read_text(encoding='utf-8')
        self.assertIn('w (check: context) (agent\'s proposal 2026-11-06)', hist)
        self.assertIn('- Related [[Second]]: because\n', hist)
        # An older note without a same-day line: nothing can be corrected.
        third = self.root / '11-Claims/Third.md'
        third.write_text('---\nid: c3\ntype: claim\norigin: agent\ncreated: \'2026-10-01\'\nrelated:\n- "[[Second]]"\n---\n# Third\n\n## Connections\n\n- Related [[Second]]: old\n', encoding='utf-8')
        self.assertTrue(any('no line under Connections is shown to be added' in f for f in
                            statements.correct_section(self.root, third, 'Connections', '- Related [[Second]]: new', ACTOR, '2026-11-06')))

    def test_title_taken_by_note_in_another_folder_rejected(self):
        # a statement may not take the file name of any other note, here a source note in the source's folder.
        (self.root / '10-Sources/K/Ask before you accuse.md').write_text('---\nid: s\ntype: source\nauthors:\n- x\n---\n# Ask before you accuse\n', encoding='utf-8')
        problems_found, _ = statements.check_results(self.root, self.spec(), citer=lambda *a: (PDF, None))
        self.assertTrue(any('another note already has this file name: 10-Sources/K/Ask before you accuse.md' in f for f in problems_found), problems_found)
        problems_found, _ = statements.check_results(self.root, self.spec(title='ASK before you accuse'), citer=lambda *a: (PDF, None))
        self.assertTrue(any('another note already has this file name' in f for f in problems_found), problems_found)

    def test_navigation_writes_only_the_file_it_knows(self):
        # when two files share a name, the navigation gives no text for the file it does not know, so the
        # known note's text is never written into the other.
        import navigation
        (self.root / '10-Sources/K/Double.md').write_text("---\nid: s\ntype: source\nkind: article\ndomains: []\n---\n# Double\n\nThe source's text.\n", encoding='utf-8')
        other = self.root / '15-Opinions/Double.md'
        other.write_text("---\nid: o2\ntype: opinion\nkind: advice\ndomains: []\n---\n# Double\n\nThe opinion's text.\n", encoding='utf-8')
        bank = navigation.Bank(self.root)
        self.assertEqual(bank.nodes['Double'][0], self.root / '10-Sources/K/Double.md')
        self.assertIsNone(navigation.own_text(bank, other))
        self.assertIn("The source's text.", navigation.own_text(bank, self.root / '10-Sources/K/Double.md'))
        self.assertIsNone(navigation.own_text(bank, self.root / '15-Opinions/Does not exist.md'))

    def test_target_type_of_existing_note_checked(self):
        # the type of an existing relation target is checked before writing, as validate.py does afterwards.
        claim = dict(type='claim', kind='assertion', confidence='low', proposals=[])
        bad = dict(field='supports', label='Supports', target='The owner thinks', why='w')
        problems_found, _ = statements.check_results(self.root, self.spec(relations=[bad], **claim), citer=lambda *a: (PDF, None))
        self.assertTrue(any('invalid target type supports → opinion (The owner thinks)' in f for f in problems_found), problems_found)
        for rel in (dict(bad, target='Old'), dict(bad, field='related', label='Related')):
            self.assertEqual(statements.check_results(self.root, self.spec(relations=[rel], **claim), citer=lambda *a: (PDF, None))[0], [])
        s = self.spec(); s['items'] = [dict(source='K', quote='q', existing=dict(path='11-Claims/Old.md', check='k', relations=[bad]))]
        problems_found, _ = statements.check_results(self.root, s, citer=lambda *a: (PDF, None))
        self.assertTrue(any('invalid target type supports → opinion (The owner thinks)' in f for f in problems_found), problems_found)
        (self.root / '11-Claims/Second.md').write_text('---\nid: c2\ntype: claim\norigin: agent\n---\n# Second\n', encoding='utf-8')
        s['items'][0]['existing']['relations'] = [dict(bad, target='Second')]
        self.assertEqual(statements.check_results(self.root, s, citer=lambda *a: (PDF, None))[0], [])

    def test_help_needs_no_environment(self):
        # --help shows the specification's format instead of reading a file called --help.
        import subprocess, sys
        for flag in ('--help', '-h'):
            r = subprocess.run([sys.executable, str(R / '00-System/scripts/statements.py'), flag], capture_output=True, text=True, encoding='utf-8')
            self.assertEqual(r.returncode, 0, r.stderr); self.assertIn('spec.json', r.stdout); self.assertIn('--correct', r.stdout)
        r = subprocess.run([sys.executable, str(R / '00-System/scripts/statements.py')], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(r.returncode, 1); self.assertIn('spec.json', r.stdout)

    def test_two_items_for_same_note_do_not_overwrite(self):
        # the second item builds on the first instead of reading the note from disk again.
        spec = self.spec()
        spec['items'] = [dict(source='K', quote='q', existing=dict(path='11-Claims/Old.md', check='first check')),
                         dict(source='K', quote='q', existing=dict(path='11-Claims/Old.md', check='second check'))]
        problems_found, plans = statements.check_results(self.root, spec, citer=lambda *a: (PDF, None))
        self.assertEqual(problems_found, [])
        _, data1 = statements.build_statements(self.root, plans[0], ACTOR, '2026-11-19')
        _, data2 = statements.build_statements(self.root, plans[1], ACTOR, '2026-11-19', previous=data1)
        text_value = data2.decode()
        self.assertIn('first check', text_value); self.assertIn('second check', text_value)
        self.assertEqual(text_value.count('action: source-check'), 2)

    def test_text_finding_does_not_bind(self):
        _, plans = statements.check_results(self.root, self.spec(), citer=lambda *a: (TXT, None))
        data = statements.build_statements(self.root, plans[0], ACTOR, '2026-11-06')[1].decode()
        self.assertNotIn('text_citations', data); self.assertIn('timecode 00:01:02', data)

    def test_rejects_errors_before_writing(self):
        for new_item, word_list in ((dict(kind='interview'), 'invalid kind'), (dict(topics=['Does not exist']), 'not a subdomain'), (dict(topics=['Leadership']), 'not a subdomain'),
                        (dict(domains=['engineering']), "differs from the topics'"),
                        (dict(by=['New Person']), 'sender has no note'), (dict(title='Three roles: a and b'), 'must not contain'), (dict(confidence='moderate'), 'has no confidence'),
                        (dict(type='claim', kind='assertion'), 'confidence must'), (dict(proposals=[dict(label='B', target='Nothing', why='w')]), 'link target'),
                        (dict(type='claim', kind='assertion', confidence='low', relations=[dict(field='authors', label='x', target='Old', why='w')]), 'relation field')):
            problems_found, _ = statements.check_results(self.root, self.spec(**new_item), citer=lambda *a: (PDF, None))
            self.assertTrue(any(word_list in f for f in problems_found), (new_item, problems_found))
        problems_found, _ = statements.check_results(self.root, self.spec(), citer=lambda *a: (None, 'not unique'))
        self.assertTrue(any('quote rejected' in f for f in problems_found))

    def source_item(self, **meta):
        fm = dict(id='s', type='source', authors=[], publisher=[]); fm.update(meta)
        (self.root / '10-Sources/K/K.md').write_text('---\n' + yaml.safe_dump(fm) + '---\n# K\n', encoding='utf-8')

    def test_source_without_sender_gives_no_statement(self):
        # no derived opinions or claims from a source without a sender.
        self.source_item()
        for new_item in (dict(type='claim', kind='assertion', by=[], confidence='low', proposals=[]), dict()):
            problems_found, _ = statements.check_results(self.root, self.spec(**new_item), citer=lambda *a: (PDF, None))
            self.assertTrue(any('has no sender' in f for f in problems_found), (new_item, problems_found))

    def test_sender_required_when_source_has_author(self):
        self.source_item(authors=['[[Anne Harper]]'])
        problems_found, _ = statements.check_results(self.root, self.spec(type='claim', kind='assertion', by=[], confidence='low', proposals=[]), citer=lambda *a: (PDF, None))
        self.assertTrue(any('missing by' in f for f in problems_found), problems_found)

    def two_new(self, rel):
        """A first principle and an opinion in the same specification; the opinion has the relation rel."""
        s = self.spec(relations=[rel])
        s['items'].insert(0, dict(source='K', quote='q', new=dict(type='first_principle', title='Trust requires openness', domains=['cooking'],
                          topics=['Sourdough and baking'], by=['Anne Harper'], summary='s', scope_section='a', check='k', counterpoint='m', confidence='moderate')))
        return s

    def test_relation_to_new_item_in_same_spec(self):
        s = self.two_new(dict(field='based_on', label='Builds on', target='Trust requires openness', why='w'))
        problems_found, plans = statements.check_results(self.root, s, citer=lambda *a: (PDF, None))
        self.assertEqual(problems_found, [])
        data = statements.build_statements(self.root, plans[1], ACTOR, '2026-11-06')[1].decode()
        self.assertIn('based_on:\n- \'[[Trust requires openness]]\'', data)
        self.assertIn('Builds on [[Trust requires openness]]: w', data)
        # the order does not matter: the target may also come after the item
        s['items'].reverse()
        self.assertEqual(statements.check_results(self.root, s, citer=lambda *a: (PDF, None))[0], [])

    def test_existing_note_gets_relation_to_new_in_same_spec(self):
        # an existing claim can point to a new first principle in the same specification.
        s = self.two_new(dict(field='based_on', label='Builds on', target='Trust requires openness', why='w'))
        s['items'].append(dict(source='K', quote='q', existing=dict(path='11-Claims/Old.md', check='k',
                               relations=[dict(field='supports', label='Supports', target='Trust requires openness', why='the same mechanism')])))
        problems_found, plans = statements.check_results(self.root, s, citer=lambda *a: (PDF, None))
        self.assertEqual(problems_found, [])
        data = statements.build_statements(self.root, plans[2], ACTOR, '2026-11-06')[1].decode()
        self.assertIn("supports:\n- '[[Trust requires openness]]'", data)
        self.assertIn('## Connections\n\n- Supports [[Trust requires openness]]: the same mechanism', data)
        s['items'][2]['existing']['relations'][0]['target'] = 'Does not exist'
        self.assertTrue(any('link target does not exist' in f for f in statements.check_results(self.root, s, citer=lambda *a: (PDF, None))[0]))

    def test_relation_in_same_spec_checked(self):
        for rel, word_list in ((dict(field='based_on', label='B', target='Ask before you accuse', why='w'), 'itself'),
                         (dict(field='based_on', label='B', target='Exists neither here nor in the bank', why='w'), 'link target does not exist'),
                         (dict(field='answers', label='Answers', target='Trust requires openness', why='w'), 'invalid target type')):
            problems_found, _ = statements.check_results(self.root, self.two_new(rel), citer=lambda *a: (PDF, None))
            self.assertTrue(any(word_list in f for f in problems_found), (rel, problems_found))
        # proposals must still point to existing notes
        s = self.two_new(dict(field='based_on', label='B', target='Trust requires openness', why='w'))
        s['items'][1]['new']['proposals'] = [dict(label='Related', target='Trust requires openness', why='w')]
        problems_found, _ = statements.check_results(self.root, s, citer=lambda *a: (PDF, None))
        self.assertTrue(any('link target does not exist' in f for f in problems_found), problems_found)

    def test_owner_note_rejected_agent_note_extended(self):
        s = self.spec(); s['items'] = [dict(source='K', quote='q', existing=dict(path='15-Opinions/The owner thinks.md', check='k'))]
        problems_found, _ = statements.check_results(self.root, s, citer=lambda *a: (PDF, None))
        self.assertTrue(any('counterpoint_note.py' in f for f in problems_found))
        s['items'] = [dict(source='K', quote='q', existing=dict(path='11-Claims/Old.md', check='k', add_by=['Anne Harper']))]
        problems_found, plans = statements.check_results(self.root, s, citer=lambda *a: (PDF, None))
        self.assertEqual(problems_found, [])
        data = statements.build_statements(self.root, plans[0], ACTOR, '2026-11-06')[1].decode()
        self.assertIn('[[K]]', data); self.assertIn('[[Anne Harper]]', data); self.assertIn('## Source check – 2026-11-06 (new source)', data)


class TensionNoteTests(unittest.TestCase):
    """a new candidate tension is written by the tool, with id, front matter and ai_history."""
    def setUp(self):
        self.t, self.root = bank(); self.addCleanup(self.t.cleanup)
        (self.root / '12-Tensions').mkdir()
        note = '---\nid: %s\ntype: %s\norigin: %s\ntopics:\n- \'[[Sourdough and baking]]\'\nby:\n- \'[[Anne Harper]]\'\n---\n# x\n'
        (self.root / "11-Claims/MGI's figures hold.md").write_text(note % ('c1', 'claim', 'agent'), encoding='utf-8')
        (self.root / '11-Claims/The figure does not hold.md').write_text(note % ('c2', 'claim', 'agent'), encoding='utf-8')
        (self.root / '15-Opinions/One should measure.md').write_text(note % ('o1', 'opinion', 'agent'), encoding='utf-8')
        (self.root / '15-Opinions/The owner thinks.md').write_text(note % ('o2', 'opinion', 'own'), encoding='utf-8')

    def spec(self, **change):
        e = dict(title="MGI's figures against the criticism", kind='contradiction', between=["MGI's figures hold", 'The figure does not hold'], text='What is at stake.', why='they cannot both be true')
        e.update(change)
        return dict(actor='', date='2026-11-19', tensions=[e])

    def test_creates_candidate_with_valid_yaml(self):
        import tension_note
        problems_found, plans = tension_note.check_results(self.root, self.spec())
        self.assertEqual(problems_found, [])
        text_value = tension_note.build_tension(plans[0], ACTOR, '2026-11-19').decode()
        d = yaml.safe_load(text_value.split('---', 2)[1])  # an apostrophe in a side's name gives valid YAML
        self.assertEqual(d['between'], ["[[MGI's figures hold]]", '[[The figure does not hold]]'])
        self.assertEqual((d['id'], d['status'], d['kind'], d['origin'], d['method']), ('tension-mgi-s-figures-against-the-criticism', 'candidate', 'contradiction', 'agent', 'generated'))
        self.assertEqual((d['topics'], d['domains']), (['[[Sourdough and baking]]'], ['cooking']))  # topics taken from the sides
        self.assertEqual(d['ai_history'][0]['action'], 'relations')
        self.assertIn("claim MGI's figures hold (Anne Harper) and claim The figure does not hold (Anne Harper); created as a candidate, because they cannot both", d['ai_history'][0]['scope'][0])
        self.assertTrue(text_value.endswith("---\n# MGI's figures against the criticism\n\nWhat is at stake.\n"))
        self.assertEqual(list((self.root / '12-Tensions').iterdir()), [])  # the check writes nothing

    def test_rejects_before_writing(self):
        import tension_note
        check = lambda **c: tension_note.check_results(self.root, self.spec(**c))[0]
        self.assertTrue(any('exactly two different statements' in f for f in check(between=['The figure does not hold'])))
        self.assertIn('tension 1: side does not exist as a statement note: Anne Harper', check(between=['Anne Harper', 'The figure does not hold']))
        self.assertTrue(any('invalid kind' in f for f in check(kind='disagree')))
        self.assertTrue(any('a side is an opinion or advice; use disagreement' in f for f in check(between=['One should measure', 'The figure does not hold'])))
        self.assertTrue(any('needs an opinion or advice' in f for f in check(kind='disagreement')))
        self.assertEqual(check(kind='disagreement', between=['One should measure', 'The figure does not hold']), [])
        self.assertTrue(any('topic is not a subdomain' in f for f in check(topics=['Leadership'])))
        self.assertTrue(any('title must not contain' in f for f in check(title='What: now?')))
        self.assertTrue(any('another note already has this file name' in f for f in check(title='One should measure')))
        self.assertTrue(any('missing why' in f for f in check(why='')))
        # The owner's note may be a side; it is named so the tension is shown to the owner, and it is not written to.
        problems_found, plans = tension_note.check_results(self.root, self.spec(kind='disagreement', between=['The owner thinks', 'The figure does not hold']))
        self.assertEqual((problems_found, plans[0]['owner_sides']), ([], ['The owner thinks']))
        # The same pair, in either order, is not created twice.
        (self.root / '12-Tensions/Exists.md').write_text("---\nid: tension-f\ntype: tension\nbetween:\n- '[[The figure does not hold]]'\n- \"[[MGI's figures hold]]\"\n---\n# Exists\n", encoding='utf-8')
        self.assertTrue(any('already have a tension: 12-Tensions/Exists.md' in f for f in check()))


class SourceStatusTests(unittest.TestCase):
    """classify_notes.py --apply raises a created, classified and linked source to processed."""
    FOLDER_VALUE = '10-Sources/Five tips — abc'

    def setUp(self):
        import classify_notes; self.k = classify_notes
        self.t, self.root = bank(); self.addCleanup(self.t.cleanup)
        (self.root / '20-Topics/Sourdough and baking.md').write_text('---\ntype: topic\nkind: subdomain\ndomains:\n- cooking\n---\n', encoding='utf-8')
        (self.root / self.FOLDER_VALUE).mkdir()
        (self.root / self.FOLDER_VALUE / 'Reading-edition.md').write_text('x', encoding='utf-8')

    def source_item(self, status='unprocessed', materials=True):
        p = self.root / self.FOLDER_VALUE / 'Five tips.md'
        p.write_text('---\nid: source-five-tips\ntype: source\nstatus: %s\n%sdomains: []\nupdated: \'2026-11-01\'\nai_history: []\n---\n# Five tips\n'
                     % (status, 'materials:\n- path: x.pdf\n' if materials else ''), encoding='utf-8')
        return p

    def statements(self, link):
        (self.root / '11-Claims/Finding.md').write_text("---\nid: c\ntype: claim\nsources:\n- '%s'\n---\n# Finding\n" % link, encoding='utf-8')

    def run_value(self, p):
        report_data = []
        self.k.apply({str(p.relative_to(self.root)): ['Sourdough and baking']}, 'Log', {k: ACTOR[k] for k in ('agent', 'model', 'model_version', 'model_id', 'evidence')}, root=self.root, report_data=report_data)
        return p.read_text(encoding='utf-8'), report_data

    def test_lifted_when_linked(self):
        for link in ('[[%s/Five tips.md|Five tips]]' % self.FOLDER_VALUE, '[[Five tips]]'):
            p = self.source_item(); self.statements(link)
            text_value, report_data = self.run_value(p)
            self.assertIn('status: processed', text_value, link); self.assertIn('unprocessed → processed', text_value)
            self.assertIn('status set to processed', report_data[0])

    def test_remains_unprocessed_with_reason(self):
        p = self.source_item(); self.statements('[[10-Sources/Other — x/Five tips.md|Five tips]]')  # same title, another source
        text_value, report_data = self.run_value(p)
        self.assertIn('status: unprocessed', text_value); self.assertIn('no statement points to the source', report_data[0])
        p = self.source_item(materials=False); self.statements('[[Five tips]]'); (self.root / self.FOLDER_VALUE / 'Reading-edition.md').unlink()
        text_value, report_data = self.run_value(p)
        self.assertIn('status: unprocessed', text_value)
        self.assertIn('no reading edition', report_data[0]); self.assertIn('no materials', report_data[0])

    def test_other_statuses_are_untouched(self):
        self.statements('[[Five tips]]')
        for status in ('unavailable', 'processed'):
            text_value, report_data = self.run_value(self.source_item(status))
            self.assertIn('status: %s' % status, text_value); self.assertEqual(report_data, [])

    def test_owners_notes_need_the_owner(self):
        # without the owner, the owner's notes are shown in the queue but never written; nothing is half-applied.
        (self.root / '30-Own-words').mkdir()
        own = self.root / '30-Own-words/My words.md'
        own.write_text("---\nid: e\ntype: own_words\ndomains: []\nupdated: '2026-11-01'\nai_history: []\n---\n# My words\n", encoding='utf-8')
        opinion = self.root / '15-Opinions/I think.md'
        opinion.write_text("---\nid: o\ntype: opinion\norigin: own\ndomains: []\nupdated: '2026-11-01'\nai_history: []\n---\n# I think\n", encoding='utf-8')
        p = self.source_item()
        rows = {r['path']: r for r in self.k.queue_rows(root=self.root)[0]}
        self.assertTrue(rows['30-Own-words/My words.md'].get('owned_by_owner')); self.assertTrue(rows['15-Opinions/I think.md'].get('owned_by_owner'))
        self.assertNotIn('owned_by_owner', rows[str(p.relative_to(self.root))])
        actor = {k: ACTOR[k] for k in ('agent', 'model', 'model_version', 'model_id', 'evidence')}
        before = (p.read_bytes(), own.read_bytes())
        decisions = {str(p.relative_to(self.root)): ['Sourdough and baking'], '30-Own-words/My words.md': ['Sourdough and baking']}
        with self.assertRaises(SystemExit) as e:
            self.k.apply(decisions, 'Log', actor, root=self.root)
        self.assertIn("the owner's note is not classified without the owner", str(e.exception))
        self.assertEqual((p.read_bytes(), own.read_bytes()), before)
        self.assertEqual(self.k.apply(decisions, 'Log', actor, root=self.root, owner_present=True), 2)
        self.assertIn("- '[[Sourdough and baking]]'", own.read_text(encoding='utf-8'))

    def test_status_alone_is_raised_without_touching_topics(self):
        # a source that is already classified is raised by --status; its topics get no new entry.
        actor = {k: ACTOR[k] for k in ('agent', 'model', 'model_version', 'model_id', 'evidence')}
        p = self.source_item(); rel = str(p.relative_to(self.root))
        self.assertIn('no topics', self.k.raise_status(rel, 'Log', actor, root=self.root))
        p.write_text(p.read_text(encoding='utf-8').replace('domains: []', "domains:\n- cooking\ntopics:\n- '[[Sourdough and baking]]'"), encoding='utf-8')
        self.assertIn('no statement points to the source', self.k.raise_status(rel, 'Log', actor, root=self.root))
        self.assertIn('status: unprocessed', p.read_text(encoding='utf-8'))
        self.statements('[[Five tips]]')
        self.assertIn('status set to processed', self.k.raise_status(rel, 'Log', actor, root=self.root))
        text_value = p.read_text(encoding='utf-8')
        d = yaml.safe_load(text_value.split('---')[1])
        self.assertEqual(d['status'], 'processed'); self.assertEqual(d['topics'], ['[[Sourdough and baking]]'])
        self.assertEqual(len(d['ai_history']), 1); self.assertIn('unprocessed → processed', d['ai_history'][0]['scope'][0])
        self.assertIn('nothing to raise', self.k.raise_status(rel, 'Log', actor, root=self.root))

    def test_queue_skips_career_domain(self):
        """a source with the domain career (e.g. a test report behind a record) is not in the classification queue."""
        p = self.source_item()
        note_path_value = str(p.relative_to(self.root))
        self.assertIn(note_path_value, [r['path'] for r in self.k.queue_rows(root=self.root)[0]])
        p.write_text(p.read_text(encoding='utf-8').replace('domains: []', 'kind: report\ndomains:\n- career'), encoding='utf-8')
        self.assertNotIn(note_path_value, [r['path'] for r in self.k.queue_rows(root=self.root)[0]])


def text_pdf(pages, producer='Test'):
    """A small PDF with a text layer: one list of lines per page (invented data)."""
    objs = ['<< /Type /Catalog /Pages 2 0 R >>', None, '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>', '<< /Producer (%s) >>' % producer]
    kids = []
    for lines in pages:
        stream = 'BT /F1 11 Tf 72 760 Td 14 TL ' + ' '.join('(%s) Tj T*' % x.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)') for x in lines) + ' ET'
        objs.append('<< /Length %d >>\nstream\n%s\nendstream' % (len(stream), stream))
        objs.append('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>' % (len(objs)))
        kids.append('%d 0 R' % len(objs))
    objs[1] = '<< /Type /Pages /Kids [%s] /Count %d >>' % (' '.join(kids), len(kids))
    out = b'%PDF-1.4\n'; offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out)); out += ('%d 0 obj\n%s\nendobj\n' % (i, o)).encode('latin-1')
    xref = len(out)
    out += ('xref\n0 %d\n0000000000 65535 f \n' % (len(objs) + 1)).encode() + b''.join(('%010d 00000 n \n' % x).encode() for x in offsets)
    return out + ('trailer\n<< /Size %d /Root 1 0 R /Info 4 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objs) + 1, xref)).encode()


try:
    import pypdf  # noqa: F401
except ModuleNotFoundError:
    pypdf = None

POST = ['Integrity matters more when the machine does the managing.', 'Three things I have seen in 14 teams:', 'People do not follow a dashboard.']


class ReceivedAgainTests(unittest.TestCase):
    """a PDF with other bytes but the same text as a source's original is registered as received again, not saved."""

    def setUp(self):
        self.t, self.root = bank(); self.addCleanup(self.t.cleanup)

    def source(self, pages):
        data = text_pdf(pages); (self.root / '01-Inbox/Queue/abc-advice.pdf').write_bytes(data)
        q = json.loads((self.root / '01-Inbox/Queue/queue-file-abc.json').read_text(encoding='utf-8'))
        (self.root / '01-Inbox/Queue/queue-file-abc.json').write_text(json.dumps(dict(q, sha256=hashlib.sha256(data).hexdigest(), bytes=len(data))), encoding='utf-8')
        problems_found, plan = create_source_note.plan_item(self.root, SPEC, ACTOR, '2026-11-06'); self.assertEqual(problems_found, [])
        create_source_note.write_plan(plan)
        return plan['note']

    def queue(self, pages, id='queue-file-aaa000000001', producer='Other browser', message=''):
        data = text_pdf(pages, producer); (self.root / '01-Inbox/Queue/new.pdf').write_bytes(data)
        (self.root / '01-Inbox/Queue' / (id + '.json')).write_text(json.dumps(dict(id=id, kind='file', file='01-Inbox/Queue/new.pdf',
            original_name='Feed _ LinkedIn.pdf', sha256=hashlib.sha256(data).hexdigest(), bytes=len(data), received='2026-11-17', message=message)), encoding='utf-8')
        return id, data

    def test_print_lines_are_only_taken_from_the_page_edges(self):
        words, left_out = create_source_note.text_words(['04/11/2026, 09.12 Feed | LinkedIn\nFirst line\nhttps://example.org/inside\n2/3\nLast line\nhttps://example.org/feed/?trk=abc 1/2'])
        self.assertEqual(words, ['First', 'line', 'https://example.org/inside', '2/3', 'Last', 'line'])
        self.assertEqual(left_out, ['04/11/2026, 09.12 Feed | LinkedIn', 'https://example.org/feed/?trk=abc 1/2'])
        # A date without a time of day, a bare number and a sentence that mentions a date are text.
        words, left_out = create_source_note.text_words(['4 November 2026\n17\nOn 04/11/2026 we met.'])
        self.assertEqual(left_out, []); self.assertEqual(len(words), 8)

    def test_compare_texts_reports_each_place(self):
        r = create_source_note.compare_texts(['a b c d', 'e f'], ['a b', 'c x e f g'])
        self.assertFalse(r['identical']); self.assertEqual((r['pages_saved'], r['pages_received']), (2, 2))
        self.assertEqual([(x['only_saved'], x['only_received']) for x in r['differences']], [('d', 'x'), ('', 'g')])
        self.assertTrue(create_source_note.compare_texts(['a b\nc'], ['a', 'b c'])['identical'])
        self.assertFalse(create_source_note.compare_texts([''], [''])['identical'])  # no text layer: nothing was compared

    @unittest.skipIf(pypdf is None, 'requires pypdf (the validate environment)')
    def test_identical_text_is_registered_without_saving_the_file(self):
        note = self.source([['04/11/2026, 09.12 Feed | LinkedIn'] + POST + ['https://www.linkedin.com/feed/?trk=one 1/1']])
        id, data = self.queue([['17/11/2026, 10.32 Feed | LinkedIn'] + POST[:2], [POST[2], 'https://www.linkedin.com/feed/?trk=two 2/2']])
        h = hashlib.sha256(data).hexdigest()
        before = note.read_text(encoding='utf-8')
        problems_found, r = create_source_note.register_received_again(self.root, id, note, ACTOR, '2026-11-18')
        self.assertEqual(problems_found, []); self.assertTrue(r['identical']); self.assertFalse(r['registered'])
        self.assertEqual((r['pages_saved'], r['pages_received']), (1, 2))
        self.assertEqual(note.read_text(encoding='utf-8'), before)  # a dry run writes nothing
        self.assertEqual(create_source_note.known_file(self.root, h), [])
        problems_found, r = create_source_note.register_received_again(self.root, id, note, ACTOR, '2026-11-18', apply=True)
        self.assertEqual(problems_found, []); self.assertTrue(r['registered'])
        d = yaml.safe_load(note.read_text(encoding='utf-8').split('---', 2)[1])
        again = d['materials'][0]['provenance']['received_again'][0]
        self.assertEqual((again['received_sha256'], again['received_bytes'], again['text_identical'], again['original_name'], again['queue_id']),
                         (h, len(data), True, 'Feed _ LinkedIn.pdf', id))
        self.assertIn('verbatim the same', again['note']); self.assertIn('page count 1 against 2', again['note']); self.assertIn('Producer', again['note'])
        self.assertNotIn('owner_decision', again); self.assertNotIn('differences', again)
        self.assertEqual(len(d['materials']), 1)  # the file is not a material
        self.assertEqual(len(list((note.parent / 'Source-material').iterdir())), 1)
        self.assertFalse((self.root / '01-Inbox/Queue' / (id + '.json')).exists()); self.assertFalse((self.root / '01-Inbox/Queue/new.pdf').exists())
        self.assertIn('other bytes', d['ai_history'][-1]['scope'][0])
        import validate
        self.assertEqual(validate.validate_ai_history(d), [])
        # The hash step finds the receipt, and the same file cannot become a new source.
        find = create_source_note.known_file(self.root, h)
        self.assertEqual([(x['found_as'], x['source'], x['text_identical']) for x in find], [('received again, not saved', note.relative_to(self.root).as_posix(), True)])
        id2, _ = self.queue([['17/11/2026, 10.32 Feed | LinkedIn'] + POST[:2], [POST[2], 'https://www.linkedin.com/feed/?trk=two 2/2']], id='queue-file-aaa000000002')
        problems_found, plan = create_source_note.plan_item(self.root, dict(SPEC, queue=id2, title='The same post again', fname='anne-harper-again.pdf'), ACTOR, '2026-11-19')
        self.assertTrue(any('received before' in f for f in problems_found), problems_found)

    @unittest.skipIf(pypdf is None, 'requires pypdf (the validate environment)')
    def test_different_text_needs_the_owners_words(self):
        note = self.source([POST])
        id, data = self.queue([POST[:2] + ['People do not follow a dashboard, they follow a person.']], message='new version?')
        before = note.read_text(encoding='utf-8')
        problems_found, r = create_source_note.register_received_again(self.root, id, note, ACTOR, '2026-11-18')
        self.assertEqual(problems_found, []); self.assertFalse(r['identical']); self.assertIn('--owner-decision', r['next'])
        self.assertEqual(r['differences'][0]['only_received'], 'dashboard, they follow a person.')
        problems_found, r = create_source_note.register_received_again(self.root, id, note, ACTOR, '2026-11-18', apply=True)
        self.assertTrue(any('nothing registered' in f for f in problems_found), problems_found)
        self.assertEqual(note.read_text(encoding='utf-8'), before); self.assertTrue((self.root / '01-Inbox/Queue' / (id + '.json')).exists())
        problems_found, r = create_source_note.register_received_again(self.root, id, note, ACTOR, '2026-11-18', apply=True, owner_decision='Keep  the old one')
        self.assertEqual(problems_found, []); self.assertTrue(r['registered'])
        again = yaml.safe_load(note.read_text(encoding='utf-8').split('---', 2)[1])['materials'][0]['provenance']['received_again'][0]
        self.assertEqual((again['text_identical'], again['owner_decision'], again['message']), (False, 'Keep the old one', 'new version?'))
        self.assertEqual(again['differences'], [dict(only_saved='dashboard.', only_received='dashboard, they follow a person.')])
        self.assertEqual(create_source_note.known_file(self.root, hashlib.sha256(data).hexdigest())[0]['owner_decision'], 'Keep the old one')
        self.assertFalse((self.root / '01-Inbox/Queue/new.pdf').exists())

    @unittest.skipIf(pypdf is None, 'requires pypdf (the validate environment)')
    def test_identical_bytes_and_other_kinds_are_refused(self):
        note = self.source([POST])
        original = next((note.parent / 'Source-material').iterdir()).read_bytes()
        (self.root / '01-Inbox/Queue/new.pdf').write_bytes(original)
        (self.root / '01-Inbox/Queue/queue-file-aaa000000003.json').write_text(json.dumps(dict(id='queue-file-aaa000000003', kind='file', file='01-Inbox/Queue/new.pdf',
            original_name='x.pdf', sha256=hashlib.sha256(original).hexdigest(), bytes=len(original), received='2026-11-17', message='')), encoding='utf-8')
        problems_found, _ = create_source_note.register_received_again(self.root, 'queue-file-aaa000000003', note, ACTOR, '2026-11-18', apply=True)
        self.assertTrue(any('--duplicate' in f for f in problems_found), problems_found)
        (self.root / '01-Inbox/Queue/queue-link-aaa000000004.json').write_text(json.dumps(dict(id='queue-link-aaa000000004', kind='link', url='https://example.org')), encoding='utf-8')
        problems_found, _ = create_source_note.register_received_again(self.root, 'queue-link-aaa000000004', note, ACTOR, '2026-11-18', apply=True)
        self.assertTrue(any('only file entries' in f for f in problems_found), problems_found)
        self.assertEqual(create_source_note.known_file(self.root, hashlib.sha256(original).hexdigest())[0]['found_as'], 'material')


if __name__ == '__main__':
    unittest.main()
