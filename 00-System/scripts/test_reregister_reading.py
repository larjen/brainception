import hashlib, json, subprocess, tempfile, unittest
from pathlib import Path
import reregister_reading as g
import bank_schema
from bank_schema import term

N = bank_schema.names()
SOURCES, CLAIMS = N.folder('sources'), N.folder('claims')
EXTRACTS, READING = N.sub('text_extracts'), N.file('reading_edition')
PAGE_CHECK = term('page-check.json')

def h(b): return hashlib.sha256(b).hexdigest()

class ReregisterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        folder_value = self.root / SOURCES / 'Source — abc'; (folder_value / EXTRACTS / 'mat-1').mkdir(parents=True)
        self.reads = folder_value / (READING + '.md')
        extracts = f'{SOURCES}/Source — abc/{EXTRACTS}/mat-1/'
        self.reads.write_text(f"---\nid: source-text-1\ntype: source_text\nformat: {term('source-extract-v3')}\nsource_ids:\n- source-1\nmaterial_id: mat-1\n"
                             f"material_path: x.pdf\nmaterial_sha256: abc\ntext_manifest: {extracts}{term('reading-manifest.json')}\n"
                             f"review_manifest: {extracts}{PAGE_CHECK}\npage_count: 1\ncoverage: {term('full')}\ndomains:\n- career\n---\n# Text\n\nVerbatim text.\n", encoding='utf-8')
        self.old_text = h(self.reads.read_bytes())
        self.kn = folder_value / 'Source.md'
        self.kn.write_text(f"---\nid: source-1\ntype: source\nmaterials:\n- kind: {term('full-source-text')}\n  path: \"{SOURCES}/Source — abc/{READING}.md\"\n  sha256: {self.old_text}\n  bytes: {len(self.reads.read_bytes())}\n---\n# Source\n", encoding='utf-8')
        self.mf = folder_value / EXTRACTS / 'mat-1' / term('reading-manifest.json')
        self.mf.write_text(json.dumps({'reading_id': 'source-text-1', 'reading_sha256': self.old_text}), encoding='utf-8')
        (self.root / CLAIMS).mkdir()
        self.claim = self.root / CLAIMS / 'P.md'
        self.claim.write_text(f"---\nid: claim-1\ntype: claim\ntext_citations:\n- reading_id: source-text-1\n  anchor: a\n  quote: Verbatim text.\n  reading_sha256: {self.old_text}\n  source_sha256: abc\n  review_sha256: r\n---\n# P\n", encoding='utf-8')
        subprocess.run(['git', 'init', '-q'], cwd=self.root, check=True)
        subprocess.run(['git', '-c', 'user.email=t@t', '-c', 'user.name=t', 'add', '-A'], cwd=self.root, check=True)
        subprocess.run(['git', '-c', 'user.email=t@t', '-c', 'user.name=t', 'commit', '-q', '-m', 'start'], cwd=self.root, check=True)
        self.actor = dict(agent='T', model='M', model_version=N.field('marker', 'unknown'), model_id='m', evidence='e', log='[[L]]')
        self.number_map = dict(reading_editions=0, material_register=0, ai_history=0, manifest=0, text_references=0)

    def tearDown(self): self.tmp.cleanup()

    def test_metadata_change_reregistered_all_three_places(self):
        self.reads.write_text(self.reads.read_text(encoding='utf-8').replace('- career', '- gardening'), encoding='utf-8')
        new_item = h(self.reads.read_bytes())
        g.reregister(self.root, self.reads, '2026-11-08', self.actor, self.number_map)
        self.assertEqual(self.number_map, dict(reading_editions=1, material_register=1, ai_history=1, manifest=1, text_references=1))
        self.assertIn(f'sha256: {new_item}', self.kn.read_text(encoding='utf-8')); self.assertNotIn(self.old_text, self.kn.read_text(encoding='utf-8'))
        man = json.loads(self.mf.read_text(encoding='utf-8')); self.assertEqual(man['reading_sha256'], new_item)
        self.assertEqual(man['reregistrations'][0]['previous_reading_sha256'], self.old_text); self.assertEqual(man['reregistrations'][0]['log'], '[[L]]')
        self.assertIn(f'reading_sha256: {new_item}', self.claim.read_text(encoding='utf-8'))

    def test_text_change_rejected(self):
        self.reads.write_text(self.reads.read_text(encoding='utf-8').replace('Verbatim text.', 'Changed text.'), encoding='utf-8')
        with self.assertRaises(ValueError): g.reregister(self.root, self.reads, '2026-11-08', self.actor, self.number_map)
        self.assertIn(self.old_text, self.kn.read_text(encoding='utf-8'))

    def test_changed_identity_field_rejected(self):
        self.reads.write_text(self.reads.read_text(encoding='utf-8').replace('material_sha256: abc', 'material_sha256: def'), encoding='utf-8')
        with self.assertRaises(ValueError): g.reregister(self.root, self.reads, '2026-11-08', self.actor, self.number_map)

    def test_unchanged_file_touches_nothing(self):
        g.reregister(self.root, self.reads, '2026-11-08', self.actor, self.number_map)
        self.assertEqual(self.number_map['reading_editions'], 0)



# ---: the page check's machine reasons ---------------------------------------------------------------------
try:
    import pypdf, pypdfium2  # noqa: F401
    PDF_TOOLS = True
except ImportError:  # the page comparison needs the docling environment
    PDF_TOOLS = False


@unittest.skipUnless(PDF_TOOLS, 'requires pypdf and pypdfium2 (the docling environment)')
class PageCheckTests(unittest.TestCase):
    WRONG = N.text('page_compare_text_as_image')  # a reason the page comparison no longer gives for this page

    def setUp(self):
        import test_pdf_integration as t
        from pdf_contract import inspect_reading
        from citation_refs import create_citation
        import yaml
        self.t = t
        # The fixture of the integration tests, used as a helper and not run as tests here.
        self.fx = t.IntegrationTests('test_preview_is_read_only_and_publish_is_idempotent'); self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.root, self.actor = self.fx.root, dict(self.fx.actor)
        self.lines = list(self.fx.LINES)
        self.fx.text_pdf(self.lines)
        self.line = 'patchy, although the crew rehearsed each step and was'

    def publish(self, layer_extra=None, **review):
        """A published one-page reading edition with a claim that cites it, committed."""
        from pdf_contract import inspect_reading
        from citation_refs import create_citation
        import yaml
        text = ' '.join(self.lines)
        layer = '\n'.join(self.lines[:2] + ([layer_extra] if layer_extra else []) + self.lines[2:])
        bundle, reviews = self.fx.make_bundle('package', text, layer=layer)
        fields = dict(image_needed=self.WRONG, postprocessing=dict(program='pdf_postprocess', version=5, page_compare=dict(version=1, pdf=True)),
                      observations=['The page is seen: four lines of body text, no graphics.'])
        fields.update(review)
        self.fx.edit_review(reviews, **fields)
        self.fx.publish(bundle, reviews)
        self.reads = self.fx.current()
        control = inspect_reading(self.root, self.reads)
        data, _ = self.t.load_note(self.reads)
        citation = create_citation(control, data['id'], control['manifest']['blocks'][0]['anchor'], 'numbers such as 15 percent')
        self.claim = self.root / CLAIMS / 'P.md'; self.claim.parent.mkdir(exist_ok=True)
        self.claim.write_text('---\n' + yaml.safe_dump(dict(id='claim-1', type='claim', text_citations=[citation]), allow_unicode=True, sort_keys=False, width=1000) + '---\n# P\n', encoding='utf-8')
        self.review_path = control['manifest_path'].parent / PAGE_CHECK
        self.manifest_path = control['manifest_path']
        self.old_sha = h(self.review_path.read_bytes())
        self.commit()
        return control

    def commit(self):
        subprocess.run(['git', 'init', '-q'], cwd=self.root, check=True)
        subprocess.run(['git', '-c', 'user.email=t@t', '-c', 'user.name=t', 'add', '-A'], cwd=self.root, check=True)
        subprocess.run(['git', '-c', 'user.email=t@t', '-c', 'user.name=t', 'commit', '-q', '-m', 'start'], cwd=self.root, check=True)

    def run_it(self, apply=False, observations=None, facts=None):
        return g.reregister_page_check(self.root, self.reads, '2026-12-05', self.actor, apply, observations, facts)

    def files(self):
        return {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file() and '.git' not in p.parts}

    def test_report_without_apply_writes_nothing(self):
        self.publish(); before = self.files()
        r = self.run_it()
        self.assertEqual(r['status'], 'ready'); self.assertEqual(r['comparison_version'], 2); self.assertEqual(r['stored_comparison_versions'], [1])
        self.assertEqual(r['pages'], [dict(page=1, image_needed=dict(before=self.WRONG, after=None))])
        self.assertEqual(before, self.files())

    def test_apply_is_traceable_and_the_contract_still_holds(self):
        from pdf_contract import inspect_reading, citation_errors
        import yaml
        self.publish(); reading_before = self.reads.read_bytes()
        r = self.run_it(apply=True)
        self.assertEqual(r['status'], 'reregistered'); self.assertEqual(r['text_references'], 1)
        review = json.loads(self.review_path.read_text(encoding='utf-8'))['1']
        self.assertIsNone(review['image_needed']); self.assertEqual(review['postprocessing']['page_compare'], dict(version=2, pdf=True))
        self.assertEqual(review['postprocessing']['version'], 5)
        new_sha = h(self.review_path.read_bytes()); self.assertEqual(r['review_sha256'], new_sha)
        man = json.loads(self.manifest_path.read_text(encoding='utf-8'))
        self.assertEqual(man['artifacts'][PAGE_CHECK], new_sha)
        entry = man['reregistrations'][-1]
        self.assertEqual((entry['kind'], entry['previous_review_sha256'], entry['review_sha256'], entry['log']), ('page-check', self.old_sha, new_sha, self.actor['log']))
        self.assertEqual(entry['pages'][0]['image_needed'], dict(before=self.WRONG, after=None))
        self.assertEqual((entry['previous_comparison_versions'], entry['comparison_version']), ([1], 2))
        self.assertEqual(self.reads.read_bytes(), reading_before)  # the reading edition and its hash are untouched
        control = inspect_reading(self.root, self.reads)
        citation = yaml.safe_load(self.claim.read_text(encoding='utf-8').split('---')[1])['text_citations'][0]
        self.assertEqual(citation['review_sha256'], new_sha)
        self.assertFalse(citation_errors(self.root, citation, {citation['reading_id']: control}))
        history = self.t.load_note(self.fx.source)[0]['ai_history'][-1]
        self.assertEqual((history['action'], history['date'], history['log']), ('migration', '2026-12-05', self.actor['log']))
        self.commit()
        self.assertEqual(self.run_it(apply=True)['status'], 'unchanged')  # nothing more to lift

    def test_true_reason_is_left_alone(self):
        self.publish(image_needed=None); before = self.files()
        self.assertEqual(self.run_it(apply=True)['status'], 'unchanged')
        self.assertEqual(before, self.files())

    def test_reason_that_is_not_the_comparisons_is_left_alone(self):
        # An image marker in the raw text or graphics on the page do not come from the page comparison.
        self.publish(image_needed='Docling has found an image on the page'); before = self.files()
        self.assertEqual(self.run_it(apply=True)['status'], 'unchanged')
        self.assertEqual(before, self.files())

    def test_same_reason_in_another_language_is_no_change(self):
        other = next(x for x in bank_schema.available_locales(bank_schema.SYSTEM_ROOT) if x != N.words['locale'])
        reason = bank_schema.locale(bank_schema.SYSTEM_ROOT, other)['texts']['page_compare_reason_invisible']
        self.publish(image_needed=reason); before = self.files()
        facts = {1: dict(invisible=['Hidden production line'], invisible_words=['Hidden', 'production', 'line'])}
        self.assertEqual(self.run_it(apply=True, facts=facts)['status'], 'unchanged')
        self.assertEqual(before, self.files())

    def test_changed_text_or_uncommitted_page_check_is_refused(self):
        self.publish()
        self.review_path.write_text(self.review_path.read_text(encoding='utf-8').replace(self.WRONG, 'corrected by hand'), encoding='utf-8')
        with self.assertRaises(ValueError): self.run_it(apply=True)
        subprocess.run(['git', 'checkout', '-q', '--', '.'], cwd=self.root, check=True)
        self.reads.write_text(self.reads.read_text(encoding='utf-8').replace('15 percent', '16 percent'), encoding='utf-8')
        with self.assertRaises(ValueError): self.run_it(apply=True)

    def test_page_only_compared_as_text_needs_a_new_check(self):
        self.publish(image_needed=None, seen_as=term('text'), observations=['Compared with the text layer; numbers and names match.'])
        before = self.files()
        facts = {1: dict(invisible=['Hidden production line'], invisible_words=['Hidden', 'production', 'line'])}
        r = self.run_it(apply=True, facts=facts)
        self.assertEqual(r['status'], 'refused'); self.assertIn('a new page check is needed', r['errors'][0])
        self.assertEqual(before, self.files())

    def spec(self, observations):
        path = self.fx.base / 'obs.json'
        path.write_text(json.dumps({'pages': {'1': dict(observations=observations, reason='The old remark repeated a wrong reason.')}}, ensure_ascii=False), encoding='utf-8')
        return path

    def test_corrected_observation_keeps_the_old_one_and_the_contract(self):
        old = [f'The page is seen. The line »{self.line}« is not on the page image; it is invisible text from an OCR layer.']
        self.publish(layer_extra=self.line, observations=old, image_needed=None)
        # A remark that no longer mentions the line the text layer has is refused: publication would refuse it too.
        r = self.run_it(apply=True, observations=self.spec(['The page is seen: four lines of body text.']))
        self.assertEqual(r['status'], 'refused'); self.assertTrue(any('neither inserted' in e for e in r['errors']))
        new = [f'The page is seen. The line »{self.line}« is in the text layer, but not on the page image.']
        r = self.run_it(apply=True, observations=self.spec(new))
        self.assertEqual(r['status'], 'reregistered')
        self.assertEqual(json.loads(self.review_path.read_text(encoding='utf-8'))['1']['observations'], new)
        entry = json.loads(self.manifest_path.read_text(encoding='utf-8'))['reregistrations'][-1]['pages'][0]['observations']
        self.assertEqual((entry['before'], entry['after']), (old, new)); self.assertTrue(entry['reason'])

    def test_specification_must_name_a_page_and_a_reason(self):
        self.publish()
        path = self.fx.base / 'obs.json'
        for bad in ({'pages': {'2': dict(observations=['x'], reason='y')}}, {'pages': {'1': dict(observations=['x'])}}, {'pages': {'1': dict(observations=[], reason='y')}}):
            path.write_text(json.dumps(bad), encoding='utf-8')
            with self.assertRaises(ValueError): self.run_it(apply=True, observations=path)


if __name__ == '__main__':
    unittest.main()
