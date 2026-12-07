"""Form and preservation tests on synthetic data; no real source is quality-approved."""
from pathlib import Path
import re
import unittest
import test_pdf_integration
from pdf_publish import note_bytes
from pdf_contract import inspect_reading, load_note, digest
from citation_refs import relocate, create_citation
from source_form import publish_form, inspect_generic
from source_tables import render_table
import bank_schema
from bank_schema import term

N = bank_schema.names()
READING = N.file('reading_edition')


def page_heading(page):
    return N.text('pdf_contract_page_heading', page=page)


def short_note(title):
    """A short source note in the template's form; the title follows the fixture's source note."""
    return ('# %s\n\nShort agent summary.\n\n## %s\n\nSynthetic sample.\n\n## %s\n\n[Read](%s.md)\n\n## %s\n\nNot a real source.'
            % (title, N.heading('citation'), N.heading('read_source'), READING, N.heading('assessment')))


@test_pdf_integration.NEEDS_PDF
class FormTests(unittest.TestCase):
    setUp = test_pdf_integration.IntegrationTests.setUp
    make_bundle = test_pdf_integration.IntegrationTests.make_bundle
    publish = test_pdf_integration.IntegrationTests.publish
    current = test_pdf_integration.IntegrationTests.current
    add_claim = test_pdf_integration.IntegrationTests.add_claim

    @property
    def title(self):
        return self.source.stem

    @property
    def short(self):
        return short_note(self.title)

    def test_clean_pdf_has_no_visible_ids_and_exports_without_frontmatter(self):
        self.publish()
        rd, body = load_note(self.current())
        self.assertNotRegex(body, r'(?m)^\^|Historical text references|ai_history:')
        self.assertIn('## ' + page_heading(1), body)
        exported = (self.root / rd['text_export']).read_text(encoding='utf-8')
        self.assertFalse(exported.startswith('---'))
        self.assertEqual(exported, body.lstrip('\n'))
        control = inspect_reading(self.root, self.current())
        anchor = control['manifest']['blocks'][0]['anchor']
        claim = self.add_claim(anchor)
        result = relocate(self.root, self.actor, '2026-11-04', True)
        self.assertEqual(len(result['updated']), 1)
        self.assertIn('#%s|' % page_heading(1), claim.read_text(encoding='utf-8'))
        self.assertNotIn('#^v3-', claim.read_text(encoding='utf-8').split('---', 2)[2])
        self.assertFalse(relocate(self.root, self.actor, '2026-11-04', True)['changed_files'])

    def test_short_note_keeps_source_and_reading_identity_and_exact_history(self):
        before = self.source.read_bytes()
        old_description = load_note(self.source)[1].strip().split('\n\n')[-1]
        pdf = self.pdf.read_bytes()
        result = __import__('pdf_publish').publish(self.root, self.title, self.bundle, self.reviews,
                    self.actor, '2026-11-04', True, source_note=self.short)
        data, body = load_note(self.source)
        self.assertEqual(data['id'], self.source_data['id'])
        self.assertEqual(data['status'], self.source_data['status'])
        hist = self.root / data['source_history']
        self.assertEqual(hist.with_name(term('Source-note-before.txt')).read_bytes(), before)
        self.assertIn(old_description, hist.read_text(encoding='utf-8'))
        self.assertIn('Short agent summary.', body)
        self.assertEqual(pdf, self.pdf.read_bytes())
        self.assertEqual(publish_form(self.root, self.title, self.short, self.actor, '2026-11-04', True)['status'], term('unchanged'))

    def test_text_export_cannot_drift_and_fake_table_values_are_rejected(self):
        bundle, reviews = self.make_bundle('table', '| Group | Number |\n| --- | --- |\n| A | −1.5 % |\n| B | |\n\nNote: n=63.')
        self.publish(bundle, reviews)
        rd, body = load_note(self.current())
        self.assertIn('| A | −1.5 % |', body)
        self.assertIn('| B | |', body)
        export = self.root / rd['text_export']
        export.write_text(export.read_text(encoding='utf-8').replace('−1.5', '1.5'), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'text export'):
            inspect_reading(self.root, self.current())

    def make_nonpdf(self, content):
        self.pdf.unlink()
        raw = self.pdf.parent / 'original.txt'
        raw.write_text(content, encoding='utf-8')
        self.source_data['materials'][0].update(path=raw.relative_to(self.root).as_posix(),sha256=digest(raw.read_bytes()))
        rd = dict(id='source-text-example',type='source_text',format=term('source-extract-v1'),origin='agent',
            method=N.field('method', 'extracted'),created='2026-11-03',updated='2026-11-03',domains=['engineering'],source_ids=['source-test'],
            material_id='mat-test',material_path=raw.relative_to(self.root).as_posix(),material_sha256=digest(content),
            coverage=term('partial'),language='en',extractor={'name':'txt','version':'1'})
        self.current().write_bytes(note_bytes(rd, '# '+self.title+' – text\n\n## 00:01:00\n\n'+content+' ^p0001-b0001\n'))
        self.source_data['materials'].append(dict(kind=term('full-source-text'),path=self.current().relative_to(self.root).as_posix(),sha256=digest(self.current().read_bytes())))
        self.source.write_bytes(note_bytes(self.source_data, '# '+self.title+'\n\nEarlier wording.'))
        return rd

    def test_generic_preserves_words_timestamps_quality_and_provenance(self):
        old = self.make_nonpdf('Not 63 but 62. Naïve café, “quoted”.')
        before = self.current().read_bytes()
        preview = publish_form(self.root, self.title, self.short, self.actor, '2026-11-04', False)
        self.assertEqual(before,self.current().read_bytes())
        publish_form(self.root, self.title, self.short, self.actor, '2026-11-04', True)
        rd, body = load_note(self.current())
        for k in ['id','created','material_id','coverage','material_sha256']:
            self.assertEqual(old[k],rd[k])
        self.assertIn('00:01:00',body)
        self.assertIn('Not 63 but 62. Naïve café, “quoted”.',body)
        self.assertNotIn('^p0001',body)
        inspect_generic(self.root,self.current())
        self.assertEqual(publish_form(self.root,self.title,self.short,self.actor,'2026-11-04',True)['status'],term('unchanged'))
        self.current().write_text(self.current().read_text(encoding='utf-8').replace('62.', '64.'), encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'form change'):
            inspect_generic(self.root,self.current())

    def test_generic_old_reference_stops_before_any_bank_write(self):
        self.make_nonpdf('Verbatim text.')
        self.add_claim('p0001-b0001')
        before = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        with self.assertRaisesRegex(ValueError, 'active block links'):
            publish_form(self.root, self.title, self.short, self.actor, '2026-11-04', True)
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()})

    def test_page_reference_becomes_readable_navigation(self):
        self.publish()
        claim = self.add_claim(term('pdf-page-') + '1')
        report = relocate(self.root, self.actor, '2026-11-04', True)
        self.assertEqual(len(report['updated']), 1)
        self.assertIn('#%s|' % page_heading(1), load_note(claim)[1])

    def test_history_preserves_local_wiki_and_relative_pdf_targets(self):
        self.publish()
        data, body = load_note(self.source)
        body += '\n\n[[%s|Open the reading edition]]\n\n[Original](%s/original.pdf)\n' % (READING, self.pdf.parent.name)
        self.source.write_bytes(note_bytes(data, body))
        original = self.source.read_bytes()
        publish_form(self.root, self.title, self.short, self.actor, '2026-11-04', True)
        data, _ = load_note(self.source)
        history = self.root / data['source_history']
        self.assertEqual(history.with_name(term('Source-note-before.txt')).read_bytes(), original)
        _, text = load_note(history)
        self.assertIn('[[' + self.current().relative_to(self.root).as_posix() + '|Open the reading edition]]', text)
        self.assertIn('../../%s/original.pdf' % self.pdf.parent.name, text)
        from source_paths import resolve_link
        self.assertEqual(resolve_link(self.root, self.current().relative_to(self.root).as_posix(), history), self.current())

    def test_title_and_protected_source_cannot_change(self):
        self.publish()
        with self.assertRaisesRegex(ValueError,'title'):
            publish_form(self.root,self.title,self.short.replace('# %s\n' % self.title,'# Wrong\n'),self.actor,'2026-11-04',True)
        d,body=load_note(self.source)
        d['origin']=N.field('origin', 'own')
        self.source.write_bytes(note_bytes(d,body))
        with self.assertRaisesRegex(ValueError,'protected'):
            publish_form(self.root,self.title,self.short,self.actor,'2026-11-04',True)


class TableTests(unittest.TestCase):
    def test_wide_tables_preserve_blank_zero_and_signs_and_repeat_row_label(self):
        data={'title':'Table B.1','columns':['Group','A','B','C','D','E'],
              'rows':[['Total','1.0 %','','0','−0.7','9,092']], 'notes':['Note: n=63.']}
        result=render_table(data,3)
        self.assertEqual(result.count('| Total |'),3)
        self.assertIn('| Total | 1.0 % |  |',result)
        self.assertIn('| Total | 0 | −0.7 |',result)
        self.assertIn('| Total | 9,092 |',result)
        self.assertEqual(result.count('Note: n=63.'),1)

    def test_pipe_linebreaks_and_wrong_cell_counts(self):
        result=render_table({'columns':['Topic','Value'],'rows':[['A|B','x\ny']]})
        self.assertIn('A\\|B',result)
        self.assertIn('x<br>y',result)
        with self.assertRaises(ValueError):
            render_table({'columns':['A','B'],'rows':[['A']]})
        with self.assertRaises(ValueError):
            render_table({'columns':['A','B'],'rows':[['A',0]]})


if __name__ == '__main__':
    unittest.main()
