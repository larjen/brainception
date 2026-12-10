"""Synthetic preservation tests; no real source is marked as read by a test."""
import copy
import json
import os
import re
import subprocess
import sys
from pathlib import Path
import bank_schema
import shutil
import tempfile
import unittest
from unittest.mock import patch
import yaml
from text_check import digest
from pdf_contract import inspect_reading, load_note, citation_errors, safe_markdown, inside
from pdf_publish import publish, json_bytes, note_bytes, commit_files
from citation_refs import relocate, create_citation

N = bank_schema.names()  # names in the pinned locale of the test suite
term = bank_schema.term
READY = term('ready-to-publish')
UNKNOWN = N.field('marker', 'unknown')

try:
    import pypdf  # noqa: F401
except ImportError:  # a bank whose validate environment is not built yet
    pypdf = None
NEEDS_PDF = unittest.skipIf(pypdf is None, 'requires pypdf (the validate environment)')


@NEEDS_PDF
class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / 'bank with éüñ'  # a path with non-ASCII letters
        self.folder = self.root / N.folder('sources') / 'Source — test'
        self.folder.mkdir(parents=True)
        from pypdf import PdfWriter
        self.pdf = self.folder / N.sub('source_material') / 'original.pdf'
        self.pdf.parent.mkdir()
        writer = PdfWriter()
        writer.add_blank_page(100, 100)
        with self.pdf.open('wb') as stream:
            writer.write(stream)
        self.sh = digest(self.pdf.read_bytes())
        self.source = self.folder / 'Source.md'
        self.source_data = dict(id='source-test', type='source', origin=N.field('origin', 'agent'), method=N.field('method', 'extracted'),
            created='2026-11-04', updated='2026-11-04', domains=['engineering'], kind=N.field('kind', 'article', 'source'),
            url=UNKNOWN, reference='Synthetic sample', published=UNKNOWN, status=N.field('status', 'unprocessed', 'source'),
            read_depth=N.field('read_depth', 'unknown'),
            materials=[dict(kind=term('original-file'), path=self.pdf.relative_to(self.root).as_posix(), sha256=self.sh, bytes=self.pdf.stat().st_size)])
        self.source.write_bytes(note_bytes(self.source_data, '# Source\n\nUnchanged subject description.'))
        log = self.root / N.folder('conversations') / 'Trial log.md'
        log.parent.mkdir()
        log.write_bytes(note_bytes(dict(id='conversation-test', type='conversation', origin=N.field('origin', 'agent'),
            method=N.field('method', 'generated'), created='2026-11-04', updated='2026-11-04', domains=['engineering']), '# Trial log'))
        self.actor = dict(agent='Test', model=UNKNOWN, model_version=UNKNOWN, model_id=UNKNOWN,
            evidence='Synthetic sample, not a human page check.', log='[[Trial log]]')
        self.bundle, self.reviews = self.make_bundle('first', 'Not 15, but −1.5 %.\n\nFootnote: n=63.')

    def make_bundle(self, name, text, issues=None, layer=''):
        out = self.base / name
        (out / 'docling-pages').mkdir(parents=True)
        files = {'raw-pdf.json': json_bytes(dict(source_sha256=self.sh, pages=[dict(page=1, text=layer)])),
                 'extraction.json': json_bytes(dict(tool='docling', version='synthetic-test')),
                 'docling-pages/001.json': json_bytes(dict(texts=[dict(text=text)])),
                 'docling-pages/001-reading.txt': text.encode(),
                 'docling-pages/001-all-text.txt': text.encode()}
        for name, data in files.items():
            (out / name).write_bytes(data)
        (out / 'bundle.json').write_bytes(json_bytes(dict(format='docling-bank-input-v1', source_sha256=self.sh,
            total_pages=1, artifacts={name: digest(data) for name, data in files.items()})))
        review = dict(source_sha256=self.sh, page=1, raw_file='docling-pages/001-reading.txt',
            reading_file='docling-pages/001' + term('-checked.txt'), raw_text_sha256=digest(text), reading_sha256=digest(text),
            changes=[], status=term('partly-checked') if issues else term('checked'), issues=issues or [],
            reviewer='Test', date='2026-11-04', agent='Test', model=UNKNOWN, model_version=UNKNOWN, model_id=UNKNOWN,
            observations=['Synthetic check, not a claim that the blank PDF contains the text.'], preserved_metadata=[],
            seen_as=term('image'))
        reviews = out / 'reviews.json'
        reviews.write_bytes(json_bytes({'1': review}))
        return out, reviews

    def publish(self, bundle=None, reviews=None, apply=True):
        return publish(self.root, 'Source', bundle or self.bundle, reviews or self.reviews,
                       self.actor, '2026-11-04', apply)

    def current(self):
        return self.folder / (N.file('reading_edition') + '.md')

    def test_preview_is_read_only_and_publish_is_idempotent(self):
        before = self.source.read_bytes(), self.pdf.read_bytes()
        preview = self.publish(apply=False)
        self.assertEqual(preview['status'], READY)
        self.assertFalse(self.current().exists())
        self.assertEqual(before, (self.source.read_bytes(), self.pdf.read_bytes()))
        self.publish()
        control = inspect_reading(self.root, self.current())
        self.assertEqual(control['manifest']['coverage'], term('full'))
        first = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(self.publish()['status'], term('unchanged'))
        self.assertEqual(first, {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()})

    def edit_review(self, reviews, **fields):
        data = json.loads(reviews.read_text(encoding='utf-8'))
        data['1'].update(fields)
        reviews.write_bytes(json_bytes(data))

    def test_lost_text_layer_line_blocks_until_settled(self):
        # the text layer has a line Docling has lost.
        line = 'patchy, although the crew rehearsed each step and was'
        text = 'Harbour logistics was called considered a weak point for the ferry office today.'
        layer = 'Harbour logistics was called\n' + line + '\nconsidered a weak point for the ferry office today.'
        bundle, reviews = self.make_bundle('lost', text, layer=layer)
        self.edit_review(reviews, seen_as=term('text'), observations=['Compared with the text layer.'])
        with self.assertRaisesRegex(ValueError, 'must be seen as an image'):
            self.publish(bundle, reviews, apply=False)
        self.edit_review(reviews, seen_as=term('image'), observations=['The page is seen; the column ends at the footnotes.'])
        with self.assertRaisesRegex(ValueError, 'neither inserted'):
            self.publish(bundle, reviews, apply=False)
        self.edit_review(reviews, observations=[f'The line »{line}« is not on the page image; it is cut off.'])
        self.assertEqual(self.publish(bundle, reviews, apply=False)['status'], READY)

    def test_changed_doi_blocks_publication(self):
        # a correction must not change a DOI relative to the text layer.
        text = 'Reference: Doe, J. (2019). https://doi.org/10.1234/example-0001 in the journal.'
        bundle, reviews = self.make_bundle('doi', text, layer=text)
        after = text.replace('example-0001', 'example–0001')
        self.edit_review(reviews, changes=[dict(before='example-0001', after='example–0001', reason='Dashes.')],
                         reading_sha256=digest(after))
        with self.assertRaisesRegex(ValueError, 'is not written like that in the text layer'):
            self.publish(bundle, reviews, apply=False)

    def test_multiple_provenance_records_for_one_pdf_are_preserved(self):
        duplicate = copy.deepcopy(self.source_data['materials'][0])
        duplicate['provenance'] = {'received_from': 'Another documented origin'}
        self.source_data['materials'].append(duplicate)
        self.source.write_bytes(note_bytes(self.source_data, '# Source'))
        self.publish()
        data, _ = load_note(self.source)
        self.assertEqual(len([m for m in data['materials'] if m['kind'] == term('original-file')]), 2)

    def test_raw_text_review_and_reading_mutations_are_rejected(self):
        self.publish()
        meta, _ = load_note(self.current())
        control = inspect_reading(self.root, self.current())
        base = control['manifest_path'].parent
        for p in [base / 'docling-pages/001-reading.txt', base / term('page-check.json'), self.current(), self.pdf]:
            old = p.read_bytes()
            p.write_bytes(old + b'\nchanged')
            with self.assertRaises((ValueError, json.JSONDecodeError)):
                inspect_reading(self.root, self.current())
            p.write_bytes(old)
        # Updating the reading manifest's hash alone cannot hide a changed text block.
        mf = control['manifest_path']
        data = self.current().read_text(encoding='utf-8').replace('Not 15', '15')
        self.current().write_text(data, encoding='utf-8')
        m = json.loads(mf.read_text(encoding='utf-8'))
        m['reading_sha256'] = digest(self.current().read_bytes())
        mf.write_bytes(json_bytes(m))
        with self.assertRaisesRegex(ValueError, 'block'):
            inspect_reading(self.root, self.current())

    def test_forged_stale_or_incomplete_review_never_writes(self):
        original = self.reviews.read_bytes()
        for field, wrong in [('source_sha256', 'wrong'), ('raw_text_sha256', 'wrong'), ('reading_sha256', 'wrong'), ('page', 2), ('status', term('not-rechecked')), ('date', 'unknown'), ('changes', 'not-a-list'), ('issues', False)]:
            data = json.loads(original)
            data['1'][field] = wrong
            self.reviews.write_bytes(json_bytes(data))
            with self.assertRaises(ValueError):
                self.publish()
            self.assertFalse(self.current().exists())
        self.reviews.write_bytes(json_bytes({}))
        with self.assertRaises(ValueError):
            self.publish()
        self.assertFalse(self.current().exists())

    def test_partial_issue_visible_and_cannot_be_used_as_clean_citation(self):
        out, reviews = self.make_bundle('partial', 'Number: 63.', ['The top label of the image is covered.'])
        self.publish(out, reviews)
        data, body = load_note(self.current())
        self.assertEqual(data['coverage'], term('partial'))
        self.assertIn('The top label of the image is covered.', body)
        control = inspect_reading(self.root, self.current())
        anchor = control['manifest']['blocks'][0]['anchor']
        with self.assertRaisesRegex(ValueError, 'uncertainties'):
            create_citation(control, data['id'], anchor, 'Number: 63.')

    def test_manually_read_text_can_be_restored_when_raw_page_is_empty(self):
        bundle, reviews = self.make_bundle('empty-ocr', '')
        data = json.loads(reviews.read_text(encoding='utf-8'))
        text = 'Manually read synthetic text: not −1.5 %.'
        data['1']['changes'] = [dict(before='', after=text, reason='Synthetic whole-page reconstruction from an empty raw extract.')]
        data['1']['reading_sha256'] = digest(text)
        reviews.write_bytes(json_bytes(data))
        self.publish(bundle, reviews)
        self.assertEqual(inspect_reading(self.root, self.current())['pages'][1], text)

    def test_candidate_line_names_anchor_page_and_beginning(self):
        # the refusal of a repeated quote shows each block, so the right anchor can be chosen.
        from citation_refs import candidate_line
        control = dict(blocks={'p0005-b0007': dict(page=5, plain='A  majority of society\nwants the rest ' + 'x' * 80)})
        line = candidate_line(control, 'p0005-b0007')
        self.assertTrue(line.startswith("p0005-b0007 (PDF page 5, 117 characters, begins 'A majority of society wants the rest "), line)
        self.assertTrue(line.endswith("…')"), line)

    def test_numbers_negations_and_wrong_block_citations_rejected(self):
        self.publish()
        data, _ = load_note(self.current())
        control = inspect_reading(self.root, self.current())
        anchor = control['manifest']['blocks'][0]['anchor']
        valid = create_citation(control, data['id'], anchor, 'Not 15, but −1.5 %.')
        for field, wrong in [('quote', '15, but −1.6 %.'), ('anchor', 'does-not-exist'), ('reading_sha256', 'old_text'), ('source_sha256', 'old_text'), ('review_sha256', 'old_text')]:
            with self.subTest(field=field):
                self.assertTrue(citation_errors(self.root, {**valid, field: wrong}, {data['id']: control}))

    def test_unreviewed_insert_cannot_be_hidden_by_refreshing_only_reading_hash(self):
        self.publish()
        current = inspect_reading(self.root, self.current())
        self.current().write_text(self.current().read_text(encoding='utf-8').replace('Footnote: n=63.', 'New, unchecked claim.\n\nFootnote: n=63.'), encoding='utf-8')
        mf = current['manifest_path']
        manifest = json.loads(mf.read_text(encoding='utf-8'))
        manifest['reading_sha256'] = digest(self.current().read_bytes())
        mf.write_bytes(json_bytes(manifest))
        with self.assertRaisesRegex(ValueError, 'block|outside the checked blocks'):
            inspect_reading(self.root, self.current())

    def test_own_words_with_agent_metadata_are_not_rewritten(self):
        self.publish()
        controlled = inspect_reading(self.root, self.current())
        anchor = controlled['manifest']['blocks'][0]['anchor']
        own = self.root / N.folder('own_words') / 'Owner words.md'
        own.parent.mkdir()
        meta = dict(id='own-words-test', type='own_words', origin=N.field('origin', 'agent'), method=N.field('method', 'extracted'),
            created='2026-11-04', updated='2026-11-04', domains=['engineering'], approval_reference='[[Trial log]]')
        own.write_bytes(note_bytes(meta, '# Owner words\n\n'
            + '[[' + self.current().relative_to(self.root).as_posix() + '#^' + anchor + '|Quote]]'))
        original = own.read_bytes()
        bundle, reviews = self.make_bundle('own-trial', 'Not 15, but −1.5 %.\n\nNew footnote.')
        self.publish(bundle, reviews)
        result = relocate(self.root, self.actor, '2026-11-04', True)
        self.assertEqual(len(result['protected']), 1)
        self.assertEqual(own.read_bytes(), original)

    def add_claim(self, anchor, own=False):
        p = self.root / N.folder('claims') / ('Own.md' if own else 'Trial.md')
        p.parent.mkdir(exist_ok=True)
        data = dict(id='claim-own' if own else 'claim-test', type='claim', origin=N.field('origin', 'own' if own else 'agent'),
            method=N.field('method', 'extracted'), created='2026-11-04', updated='2026-11-04', domains=['engineering'],
            status=N.field('status', 'assessed', 'claim'), source_check=N.field('source_check', 'checked'),
            confidence=N.field('confidence', 'low'), kind=N.field('kind', 'assertion', 'claim'), sources=['[[Source]]'])
        if not own:
            data['check_depth'] = N.field('check_depth', 'none')  # required on statements from sources
        link = '[[' + self.current().relative_to(self.root).as_posix() + '#^' + anchor + '|Quote]]'
        p.write_bytes(note_bytes(data, '# Trial\n\nUnchanged statement. ' + link + '\n\n## ' + N.heading('source_check') + '\n\nEarlier subject assessment.'))
        return p

    def test_new_version_preserves_old_text_ids_and_updates_exact_active_reference(self):
        self.publish()
        meta, _ = load_note(self.current())
        first = self.current().read_bytes()
        control = inspect_reading(self.root, self.current())
        old_anchor = control['manifest']['blocks'][0]['anchor']
        claim = self.add_claim(old_anchor)
        protected = self.add_claim(old_anchor, own=True)
        protected_before = protected.read_bytes()
        second, reviews = self.make_bundle('second', 'Not 15, but −1.5 %.\n\nNew footnote: n=63.')
        self.publish(second, reviews)
        now, _ = load_note(self.current())
        self.assertEqual(meta['id'], now['id'])
        self.assertEqual(meta['material_id'], now['material_id'])
        self.assertEqual(meta['created'], now['created'])
        current = inspect_reading(self.root, self.current())
        snapshot = current['manifest_path'].parent / term('reading-edition-before.txt')
        self.assertEqual(snapshot.read_bytes(), first)
        report = relocate(self.root, self.actor, '2026-11-04', True)
        self.assertEqual(len(report['updated']), 1)
        self.assertEqual(len(report['protected']), 1)
        updated, body = load_note(claim)
        self.assertIn('Unchanged statement.', body)
        self.assertEqual(updated['source_check'], N.field('source_check', 'checked'))
        self.assertEqual(updated['confidence'], N.field('confidence', 'low'))
        self.assertNotEqual(updated['text_citations'][0]['anchor'], old_anchor)
        self.assertEqual(protected.read_bytes(), protected_before)
        self.assertFalse(citation_errors(self.root, updated['text_citations'][0], {now['id']: current}))
        self.assertFalse(relocate(self.root, self.actor, '2026-11-04', True)['changed_files'])

    def test_new_original_replaces_the_reading_edition_only_on_request(self):
        # the owner has decided that a new original of the same source replaces the old one. The existing reading
        # edition is renewed as a new version, with its id and history kept, instead of a second edition beside it.
        from pypdf import PdfWriter
        self.publish()
        meta, _ = load_note(self.current())
        first = self.current().read_bytes()
        old_pdf, old_bytes = self.pdf, self.pdf.read_bytes()
        new_pdf = self.folder / N.sub('source_material') / 'new-original.pdf'
        writer = PdfWriter()
        writer.add_blank_page(120, 120)
        with new_pdf.open('wb') as stream:
            writer.write(stream)
        data, body = load_note(self.source)
        data['materials'].append(dict(kind=term('original-file'), path=new_pdf.relative_to(self.root).as_posix(),
                                      sha256=digest(new_pdf.read_bytes()), bytes=new_pdf.stat().st_size))
        self.source.write_bytes(note_bytes(data, body))
        self.pdf, self.sh = new_pdf, digest(new_pdf.read_bytes())
        bundle, reviews = self.make_bundle('new original', 'Not 15, but −1.5 %.\n\nFootnote from the new original: n=63.')
        old_reading = self.current().relative_to(self.root).as_posix()

        def replace(target=old_reading, apply=False):
            return publish(self.root, 'Source', bundle, reviews, self.actor, '2026-11-05', apply, replaces=target)

        with self.assertRaisesRegex(ValueError, 'not a material in the source note'):
            replace(self.source.relative_to(self.root).as_posix())
        old_pdf.write_bytes(old_bytes + b'\n')
        with self.assertRaisesRegex(ValueError, 'old original must still be unchanged'):
            replace()
        old_pdf.write_bytes(old_bytes)
        before = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(replace()['status'], READY)
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()})
        replace(apply=True)
        self.assertEqual(sorted(p.name for p in self.folder.glob(N.file('reading_edition') + '*.md')), [self.current().name])
        now, text = load_note(self.current())
        self.assertEqual((meta['id'], meta['material_id'], meta['created']), (now['id'], now['material_id'], now['created']))
        self.assertEqual(now['material_path'], new_pdf.relative_to(self.root).as_posix())
        self.assertIn('Footnote from the new original', text)
        current = inspect_reading(self.root, self.current())
        self.assertEqual((current['manifest_path'].parent / term('reading-edition-before.txt')).read_bytes(), first)
        source_now, _ = load_note(self.source)
        self.assertEqual(sum(1 for m in source_now['materials'] if m['path'] == old_pdf.relative_to(self.root).as_posix()), 1)
        self.assertEqual(old_pdf.read_bytes(), old_bytes)
        # Once the reading edition is based on the new file, the option has nothing left to replace.
        with self.assertRaisesRegex(ValueError, 'only used when the material does not already have a reading edition'):
            replace()

    def test_changed_quote_is_pending_not_fuzzy_replaced(self):
        self.publish()
        rd, _ = load_note(self.current())
        old = inspect_reading(self.root, self.current())
        anchor = old['manifest']['blocks'][0]['anchor']
        claim = self.add_claim(anchor)
        data, body = load_note(claim)
        data['text_citations'] = [create_citation(old, rd['id'], anchor, 'Not 15, but −1.5 %.')]
        claim.write_bytes(note_bytes(data, body))
        bundle, reviews = self.make_bundle('changed', '15, but −1.6 %.\n\nFootnote: n=63.')
        self.publish(bundle, reviews)
        report = relocate(self.root, self.actor, '2026-11-04', True)
        self.assertTrue(report['pending'])
        updated, body = load_note(claim)
        self.assertEqual(updated['text_citations'][0]['status'], term('awaiting-recheck'))
        self.assertEqual(updated['source_check'], N.field('source_check', 'checked'))  # No new subject-matter assessment.
        self.assertIn('## ' + N.text('citation_refs_recheck_heading'), body)
        self.assertFalse(relocate(self.root, self.actor, '2026-11-04', True)['changed_files'])

    def test_raw_tampering_paths_and_original_hash_fail_before_write(self):
        raw = self.bundle / 'docling-pages/001-reading.txt'
        raw.write_text('changed', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Raw result'):
            self.publish()
        self.assertFalse(self.current().exists())
        with self.assertRaises(ValueError):
            inside(self.root, '../outside')
        self.assertNotIn('[[', safe_markdown('[[false note]]'))
        self.assertNotIn('<script>', safe_markdown('<script>alert(1)</script>'))
        self.assertNotIn('![', safe_markdown('![image](file.png)'))

    def test_actual_pdf_pages_cannot_be_hidden_by_forged_bundle_count(self):
        from pypdf import PdfWriter
        writer = PdfWriter()
        writer.add_blank_page(100, 100)
        writer.add_blank_page(100, 100)
        with self.pdf.open('wb') as stream:
            writer.write(stream)
        self.sh = digest(self.pdf.read_bytes())
        self.source_data['materials'][0].update(sha256=self.sh, bytes=self.pdf.stat().st_size)
        self.source.write_bytes(note_bytes(self.source_data, '# Source'))
        bundle, reviews = self.make_bundle('wrong-count', 'Synthetic text on only one registered page.')
        with self.assertRaisesRegex(ValueError, 'actual PDF page count'):
            self.publish(bundle, reviews)
        self.assertFalse(self.current().exists())

    def test_validator_checks_live_pdf_and_bound_citations(self):
        from validate import validate
        schema_source = Path(__file__).resolve().parents[1] / '00-System/types.json'
        # In an external pre-check, the type registry is found next to the original validation module.
        if not schema_source.exists():
            import note_io
            schema_source = Path(note_io.__file__).resolve().parents[1] / '00-System/types.json'
        target = self.root / '00-System/types.json'
        target.parent.mkdir()
        shutil.copy2(schema_source, target)
        types = json.loads(target.read_text(encoding='utf-8'))
        types['domains'] = sorted(set(types['domains']) | {'engineering', 'cooking'})  # the test's own domains, in any bank
        target.write_text(json.dumps(types, ensure_ascii=False), encoding='utf-8')
        owner_id = bank_schema.write_settings(self.root, 'person-owner', 'en', locales_from=schema_source.parents[1])['owner']
        owner = self.root / N.folder('people') / 'Owner.md'
        owner.parent.mkdir()
        owner.write_bytes(note_bytes(dict(id=owner_id, type='person', kind=N.field('kind', 'owner', 'person'), origin=N.field('origin', 'unknown'),
            created='2026-11-04', updated='2026-11-04'), '# Owner'))  # people have no domains
        (self.root / '.claude/skills').mkdir(parents=True)
        (self.root / '.agents').mkdir()
        (self.root / '.agents/skills').symlink_to('../.claude/skills', target_is_directory=True)
        self.publish()
        rd, _ = load_note(self.current())
        controlled = inspect_reading(self.root, self.current())
        anchor = controlled['manifest']['blocks'][0]['anchor']
        claim = self.add_claim(anchor)
        data, body = load_note(claim)
        data['text_citations'] = [create_citation(controlled, rd['id'], anchor, 'Not 15, but −1.5 %.')]
        claim.write_bytes(note_bytes(data, body))
        self.assertFalse(validate(self.root)['errors'])
        data['text_citations'][0]['reading_sha256'] = 'outdated'
        claim.write_bytes(note_bytes(data, body))
        self.assertTrue(any('new check' in x for x in validate(self.root)['errors']))
        data['text_citations'][0]['status'] = term('awaiting-recheck')
        claim.write_bytes(note_bytes(data, body))
        result = validate(self.root)
        self.assertFalse(result['errors'])
        self.assertEqual(len(result['text_reference_warnings']), 1)
        self.current().write_text(self.current().read_text(encoding='utf-8').replace('Not 15', '15'), encoding='utf-8')
        self.assertTrue(any('PDF text check' in x for x in validate(self.root)['errors']))

    def test_transaction_rolls_back_and_detects_concurrent_edit(self):
        p = self.base / 'before.txt'
        p.write_bytes(b'old')
        q = self.base / 'new.txt'
        with self.assertRaises(RuntimeError):
            commit_files({p: b'new', q: b'new'}, {p: b'old', q: None}, lambda: (_ for _ in ()).throw(RuntimeError('check error')))
        self.assertEqual(p.read_bytes(), b'old')
        self.assertFalse(q.exists())
        with self.assertRaises(ValueError):
            commit_files({p: b'new'}, {p: b'outdated'})
        self.assertEqual(p.read_bytes(), b'old')

    def test_plain_pdf_extractor_never_silently_replaces_docling(self):
        import prepare_sources as ps
        with patch.object(ps, 'read_sections', side_effect=AssertionError('pypdf must not be used for a PDF reading edition')):
            result = ps.extract(self.root, 'Source', '2026-11-04', True, {})
        self.assertEqual(result[0]['status'], term('awaiting-docling'))
        self.assertFalse(self.current().exists())

    # checked web supplements with their own version binding.
    def supplement_bundle(self, name='supplement', **extra):
        text = 'PDF text before the box.\n\nFact box: born 1975 in Testby.\n\nPDF text after the box.'
        bundle, reviews = self.make_bundle(name, text)
        supplement = dict(id='web-1', url='https://example.org/article', retrieved='2026-11-06', sha256=digest('<html>'),
                          gap='The fact box is cut off after »Fact box«.', text='Fact box: born 1975 in Testby.', **extra)
        self.edit_review(reviews, supplements=[supplement])
        return bundle, reviews

    def test_supplement_label_does_not_repeat_saved_pdf(self):
        from pdf_contract import gap_label
        saved_pdf = N.value('phrases', 'saved_pdf')  # the phrase agents use for the saved PDF
        self.assertEqual(gap_label(f'The box is cut off in the {saved_pdf}.'), N.text('pdf_contract_gap_label_short'))
        self.assertEqual(gap_label('The box is cut off.'), N.text('pdf_contract_gap_label'))

    def test_supplement_is_marked_bound_and_page_can_be_checked(self):
        bundle, reviews = self.supplement_bundle()
        self.publish(bundle, reviews)
        data, body = load_note(self.current())
        self.assertEqual(data['coverage'], term('full'))
        self.assertIn(N.text('pdf_contract_supplement_label') + ': [example.org](https://example.org/article), ' + term('fetched')
                      + ' 2026-11-06. ' + N.text('pdf_contract_gap_label') + 'The fact box is cut off after »Fact box«.', body)
        self.assertIn(N.text('pdf_contract_supplement_end'), body)
        control = inspect_reading(self.root, self.current())
        [entry] = control['manifest']['supplements']
        self.assertEqual((entry['page'], entry['id'], entry['parts'], entry['sha256']), (1, 'web-1', [2], digest('<html>')))
        anchors = {b['part']: b['anchor'] for b in control['manifest']['blocks']}
        web = create_citation(control, data['id'], anchors[2], 'born 1975 in Testby')
        self.assertEqual((web['supplement_id'], web['supplement_sha256']), ('web-1', digest('<html>')))
        self.assertFalse(citation_errors(self.root, web, {data['id']: control}))
        bare = {k: v for k, v in web.items() if not k.startswith('supplement_')}
        self.assertTrue(any('web supplement' in e for e in citation_errors(self.root, bare, {data['id']: control})))
        pdf_quote = create_citation(control, data['id'], anchors[1], 'PDF text before the box.')
        self.assertNotIn('supplement_id', pdf_quote)
        forged = {**pdf_quote, 'supplement_id': 'web-1', 'supplement_sha256': digest('<html>')}
        self.assertTrue(any('PDF page\'s own text' in e for e in citation_errors(self.root, forged, {data['id']: control})))
        # The supplement's version cannot be changed in the manifest alone.
        mf = control['manifest_path']
        manifest = json.loads(mf.read_text(encoding='utf-8'))
        manifest['supplements'][0]['sha256'] = digest('<other html>')
        mf.write_bytes(json_bytes(manifest))
        with self.assertRaisesRegex(ValueError, 'version binding'):
            inspect_reading(self.root, self.current())

    def test_supplement_must_be_whole_paragraphs_and_match_saved_copy(self):
        bundle, reviews = self.supplement_bundle('half')
        data = json.loads(reviews.read_text(encoding='utf-8'))
        data['1']['supplements'][0]['text'] = 'born 1975'
        reviews.write_bytes(json_bytes(data))
        with self.assertRaisesRegex(ValueError, 'whole paragraphs'):
            self.publish(bundle, reviews, apply=False)
        copy_path = self.folder / N.sub('source_material') / 'web-edition.html'
        copy_path.write_text('<html> changed', encoding='utf-8')
        bundle, reviews = self.supplement_bundle('copy', path=copy_path.relative_to(self.root).as_posix())
        with self.assertRaisesRegex(ValueError, 'saved copy'):
            self.publish(bundle, reviews, apply=False)
        copy_path.write_text('<html>', encoding='utf-8')
        self.assertEqual(self.publish(bundle, reviews, apply=False)['status'], READY)
        for field, wrong in [('url', 'ftp://x'), ('retrieved', 'yesterday'), ('sha256', 'abc'), ('gap', ' ')]:
            with self.subTest(field=field):
                bundle, reviews = self.supplement_bundle('field-' + field)
                data = json.loads(reviews.read_text(encoding='utf-8'))
                data['1']['supplements'][0][field] = wrong
                reviews.write_bytes(json_bytes(data))
                with self.assertRaises(ValueError):
                    self.publish(bundle, reviews, apply=False)
        self.assertFalse(self.current().exists())

    # short browser printout from the text layer without Docling.
    LINES = ['A short post from a browser with a clean text layer on the page.',
             'The second line of the post goes on with more ordinary words here.',
             'The third line mentions numbers such as 15 percent and names such as Testby.',
             'The fourth line ends the post, so the page has enough text to read.']

    def text_pdf(self, lines, hidden=None):
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
        writer = PdfWriter()
        page = writer.add_blank_page(500, 300)
        font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'),
                                 NameObject('/BaseFont'): NameObject('/Helvetica'), NameObject('/Encoding'): NameObject('/WinAnsiEncoding')})
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
        content = 'BT /F1 10 Tf 14 TL 20 260 Td ' + ' T* '.join(f'({x}) Tj' for x in lines) + ' ET'
        if hidden:
            content += f' BT /F1 10 Tf 3 Tr 20 40 Td ({hidden}) Tj ET'
        stream = DecodedStreamObject()
        stream.set_data(content.encode('cp1252'))
        page[NameObject('/Contents')] = writer._add_object(stream)
        with self.pdf.open('wb') as out:
            writer.write(out)
        self.sh = digest(self.pdf.read_bytes())
        self.source_data['materials'][0].update(sha256=self.sh, bytes=self.pdf.stat().st_size)
        self.source.write_bytes(note_bytes(self.source_data, '# Source'))

    def text_layer_bundle(self, name, hidden=None):
        from prepare_sources import text_layer_package
        self.text_pdf(self.LINES, hidden)
        out = self.base / name
        needs = text_layer_package(self.pdf, out)
        reviews = json.loads((out / 'reviews-template.json').read_text(encoding='utf-8'))
        raw = (out / 'docling-pages/001-reading.txt').read_text(encoding='utf-8')
        reviews['1'].update(status=term('checked'), issues=[], reviewer='Test', date='2026-11-11', agent='Test',
            seen_as=term('text'), observations=['Compared with the text layer; numbers and names match.'])
        path = out / 'check.json'
        path.write_bytes(json_bytes(reviews))
        return out, path, needs, raw

    def test_short_browser_print_publishes_from_text_layer_without_docling(self):
        bundle, reviews, needs, raw = self.text_layer_bundle('text-layer')
        self.assertEqual(needs, [])
        self.assertFalse(list(bundle.glob('page-*.png')))  # no page image without a deviation
        self.assertEqual(raw, ' '.join(self.LINES))
        self.publish(bundle, reviews)
        data, body = load_note(self.current())
        self.assertTrue(data['extractor']['name'].startswith(term('PDF text layer')))
        self.assertEqual(data['coverage'], term('full'))
        self.assertIn('15 percent', body)
        control = inspect_reading(self.root, self.current())
        anchor = control['manifest']['blocks'][0]['anchor']
        self.assertFalse(citation_errors(self.root, create_citation(control, data['id'], anchor, 'numbers such as 15 percent'), {data['id']: control}))
        # The raw text in the version folder must still be the text layer itself.
        rawfile = control['manifest_path'].parent / 'docling-pages/001-reading.txt'
        rawfile.write_text(raw.replace('15 percent', '16 percent'), encoding='utf-8')
        with self.assertRaises(ValueError):
            inspect_reading(self.root, self.current())

    def test_text_removed_from_text_layer_must_be_noted(self):
        bundle, reviews, _, raw = self.text_layer_bundle('removed')
        removed = ' ' + self.LINES[2]
        after = raw.replace(removed, '')
        self.edit_review(reviews, changes=[dict(before=removed, after='', reason='Synthetic removal.')], reading_sha256=digest(after))
        with self.assertRaisesRegex(ValueError, 'removed without being mentioned'):
            self.publish(bundle, reviews, apply=False)
        self.edit_review(reviews, observations=['Compared with the text layer; the line »The third line mentions« is platform text.'])
        self.assertEqual(self.publish(bundle, reviews, apply=False)['status'], READY)

    def test_forged_text_layer_bundle_is_rejected(self):
        bundle, reviews, _, raw = self.text_layer_bundle('forged')
        forged = raw.replace('15 percent', '50 percent')
        for name in ('001-reading.txt', '001-all-text.txt'):
            (bundle / 'docling-pages' / name).write_text(forged, encoding='utf-8')
        manifest = json.loads((bundle / 'bundle.json').read_text(encoding='utf-8'))
        manifest['artifacts'] = {n: digest((bundle / n).read_bytes()) for n in manifest['artifacts']}
        (bundle / 'bundle.json').write_bytes(json_bytes(manifest))
        self.edit_review(reviews, raw_text_sha256=digest(forged), reading_sha256=digest(forged))
        with self.assertRaisesRegex(ValueError, 'not the PDF\'s text layer'):
            self.publish(bundle, reviews, apply=False)

    def test_invisible_text_in_text_layer_requires_page_image(self):
        bundle, reviews, needs, raw = self.text_layer_bundle('invisible', hidden='Hidden production line from the printer')
        self.assertEqual(needs, [1])
        self.assertTrue((bundle / 'page-001.png').exists())
        with self.assertRaisesRegex(ValueError, 'must be seen as an image'):
            self.publish(bundle, reviews, apply=False)

    # a bank without the full PDF package takes a PDF of any length from the text layer, marked.
    def long_pdf(self):
        from test_packages import _pdf, PAGE
        _pdf(self.pdf, [PAGE % n if n != 3 else '' for n in range(1, 15)])
        self.sh = digest(self.pdf.read_bytes())
        self.source_data['materials'][0].update(sha256=self.sh, bytes=self.pdf.stat().st_size)
        self.source.write_bytes(note_bytes(self.source_data, '# Source'))

    def test_pdf_without_docling_publishes_marked_and_names_who_transcribed(self):
        import apply_page_check
        from prepare_sources import text_layer_package
        from pdf_contract import WITHOUT_DOCLING, WITH_TRANSCRIPTION, TRANSCRIPTION
        self.long_pdf()
        with self.assertRaisesRegex(ValueError, 'without-docling'):
            text_layer_package(self.pdf, self.base / 'refused')
        out = self.base / 'without'
        needs = text_layer_package(self.pdf, out, True)
        self.assertIn(3, needs)
        common = dict(reviewer='Test', date='2026-12-09', agent='Test', model='Model X', model_version='1', model_id='model-x')
        pages = {str(n): dict(status=term('checked'), seen_as=term('image') if n in needs else term('text'),
                              observations=[f'Page {n}: the four lines stand as in the text layer, with the page number {n}.'])
                 for n in range(1, 15)}
        pages['3'] = dict(status=term('checked'), seen_as=term('image'), observations=['Page 3 is a grey box; the words below it are written out.'],
                          whole_page=dict(after='The words that stand on the scanned page.', reason='Transcribed from the page image.'))
        spec = self.base / 'spec.json'
        spec.write_bytes(json_bytes(dict(common=common, pages=pages)))
        reviews, texts, _, errors = apply_page_check.apply_specs(out, out / 'reviews-template.json', [spec])
        self.assertEqual(errors, [])
        check = self.base / 'check-without.json'
        check.write_bytes(json_bytes(reviews))
        # The mark cannot be taken off before publication.
        bare = copy.deepcopy(reviews); del bare['3']['transcription']
        forged = self.base / 'check-forged.json'; forged.write_bytes(json_bytes(bare))
        with self.assertRaisesRegex(ValueError, 'how the text was made'):
            self.publish(out, forged, apply=False)
        self.publish(out, check)
        data, body = load_note(self.current())
        name = data['extractor']['name']
        self.assertTrue(name.startswith(term('PDF text layer') + WITHOUT_DOCLING + WITH_TRANSCRIPTION), name)
        self.assertEqual(data['page_count'], 14)
        self.assertIn('The words that stand on the scanned page.', body)
        history = ' '.join(x for event in data['ai_history'] for x in event.get('scope', []))
        self.assertIn('Model X', history)
        control = inspect_reading(self.root, self.current())
        saved = json.loads((control['manifest_path'].parent / term('page-check.json')).read_text(encoding='utf-8'))
        self.assertEqual(saved['3']['transcription'], dict(method=TRANSCRIPTION, agent='Test', model='Model X', model_id='model-x', date='2026-12-09'))
        # Nor can the reading edition hide afterwards how it was made.
        data['extractor']['name'] = N.text('pdf_publish_extractor', tool=term('PDF text layer'))
        self.current().write_bytes(note_bytes(data, body))
        with self.assertRaises(ValueError):
            inspect_reading(self.root, self.current())

    def test_text_layer_path_refuses_pdf_without_text_layer(self):
        from prepare_sources import text_layer_package
        with self.assertRaisesRegex(ValueError, 'no text layer'):
            text_layer_package(self.pdf, self.base / 'blank')
        self.assertFalse((self.base / 'blank').exists())

ENGLISH = r"""
import io, json, sys
from pathlib import Path
from pypdf import PdfWriter
import bank_schema
from bank_schema import term
from text_check import digest
from pdf_publish import publish, json_bytes, note_bytes
from source_paths import material_folder
N, root, base = bank_schema.names(), Path(sys.argv[1]), Path(sys.argv[2])
folder = root / N.folder('sources') / 'Source — test'
pdf = folder / N.sub('source_material') / 'original.pdf'
pdf.parent.mkdir(parents=True)
writer, stream = PdfWriter(), io.BytesIO()
writer.add_blank_page(100, 100)
writer.write(stream)
pdf.write_bytes(stream.getvalue())
sh, unknown = digest(pdf.read_bytes()), N.field('marker', 'unknown')
common = dict(created='2026-11-30', updated='2026-11-30', domains=['engineering'], origin=N.field('origin', 'agent'))
(folder / 'Source.md').write_bytes(note_bytes(dict(common, id='source-test', type='source', method=N.field('method', 'extracted'),
    kind=N.field('kind', 'article', 'source'), url=unknown, reference='Synthetic', published=unknown,
    status=N.field('status', 'unprocessed', 'source'), read_depth=N.data['depth']['read_depth']['unknown'],
    materials=[dict(kind=term('original-file'), path=pdf.relative_to(root).as_posix(), sha256=sh, bytes=pdf.stat().st_size)]),
    '# Source\n\nSynthetic.'))
log = root / N.folder('conversations') / 'Trial log.md'
log.parent.mkdir()
log.write_bytes(note_bytes(dict(common, id='conversation-test', type='conversation', method=N.field('method', 'generated')), '# Trial log'))
text = 'Not 15, but 12 per cent.'
files = {'raw-pdf.json': json_bytes(dict(source_sha256=sh, pages=[dict(page=1, text='')])),
         'extraction.json': json_bytes(dict(tool='docling', version='synthetic')),
         'docling-pages/001.json': json_bytes(dict(texts=[dict(text=text)])),
         'docling-pages/001-reading.txt': text.encode(), 'docling-pages/001-all-text.txt': text.encode()}
(base / 'bundle/docling-pages').mkdir(parents=True)
for name, data in files.items():
    (base / 'bundle' / name).write_bytes(data)
(base / 'bundle/bundle.json').write_bytes(json_bytes(dict(format='docling-bank-input-v1', source_sha256=sh, total_pages=1,
    artifacts={name: digest(data) for name, data in files.items()})))
who = dict(agent='Test', model=unknown, model_version=unknown, model_id=unknown)
(base / 'reviews.json').write_bytes(json_bytes({'1': dict(who, source_sha256=sh, page=1, raw_file='docling-pages/001-reading.txt',
    reading_file='docling-pages/001' + term('-checked.txt'), raw_text_sha256=digest(text), reading_sha256=digest(text), changes=[],
    status=term('checked'), issues=[], reviewer='Test', date='2026-11-30', observations=['Synthetic check.'],
    preserved_metadata=[], seen_as=term('image'))}))
actor = dict(who, evidence='Synthetic trial, no human page check.', log='[[Trial log]]')
(base / 'actor.json').write_bytes(json_bytes(actor))
out = publish(root, 'Source', base / 'bundle', base / 'reviews.json', actor, '2026-11-30', True)
print(json.dumps(dict(status=out['status'], paths=sorted(p.relative_to(root).as_posix() for p in root.rglob('*')),
    material=[material_folder(root / N.folder('sources') / x).relative_to(root).as_posix() for x in ('A/A.md',)])))
"""


@NEEDS_PDF
class EnglishBank(unittest.TestCase):
    def test_folders_made_when_a_pdf_is_published_are_english(self):
        # Run in its own process under the English locale, whatever the suite is pinned to; setup does not make these folders.
        with tempfile.TemporaryDirectory() as tmp:
            root, scripts = Path(tmp) / 'bank', Path(__file__).resolve().parent
            run = lambda *a: subprocess.run([sys.executable, *a], cwd=scripts, capture_output=True, text=True, encoding='utf-8',
                                            env=dict(os.environ, BANK_TEST_LOCALE='en'))
            r = run('-c', ENGLISH, str(root), str(Path(tmp) / 'input'))
            self.assertEqual(r.returncode, 0, r.stderr)
            out = json.loads(r.stdout)
            self.assertEqual(out['status'], 'published')
            self.assertEqual(out['material'], ['10-Sources/A/Source-material'])
            self.assertTrue(any(re.search(r'/Text-extracts/[^/]+/versions/[0-9a-f]+/reading-manifest\.json$', p) for p in out['paths']), out['paths'])
            import render_locale
            danish = render_locale.bounded(list(render_locale.name_map(scripts.parent, 'da', 'en', protect=False)))
            self.assertEqual([p for p in out['paths'] if danish.search(p)], [])
            # --all must find the reading edition under its English name.
            reading = next((root / '10-Sources').glob('*/Reading-edition.md'))
            reading.write_text(reading.read_text(encoding='utf-8') + '\nChanged.\n', encoding='utf-8')
            r = run('reregister_reading.py', '--all', '--date', '2026-11-30', '--actor-file', str(Path(tmp) / 'input/actor.json'), '--root', str(root))
            self.assertIn(reading.relative_to(root).as_posix(), r.stdout, r.stderr)


class SupplementOrigin(unittest.TestCase):
    """a supplement may have been received from the owner; without the field it was fetched, and the manifest is unchanged."""
    def item(self, **extra):
        return dict(id='attachment', url='https://example.org/x', retrieved='2026-11-14', sha256=digest('b'), gap='The image is missing.', text='Caption.', **extra)

    def test_origin(self):
        from pdf_contract import supplement_blocks
        text_value = 'PDF text.\n\nCaption.'
        [without_items] = supplement_blocks(text_value, {'supplements': [self.item()]})
        self.assertNotIn('origin', without_items)
        [received] = supplement_blocks(text_value, {'supplements': [self.item(origin=term('received'))]})
        self.assertEqual(received['origin'], term('received'))
        with self.assertRaisesRegex(ValueError, 'origin'):
            supplement_blocks(text_value, {'supplements': [self.item(origin='found')]})


if __name__ == '__main__':
    unittest.main()
