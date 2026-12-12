"""The extra packages are the owner's choice: local_env.py shows, adds and removes them, validation runs in
whichever PDF package is there, and a PDF prepared without Docling is marked, down to the page an agent transcribed.
Synthetic data; nothing is fetched."""
import json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_env
from bank_schema import term

try:
    import pypdf, pypdfium2  # noqa: F401
    PDF = True
except ImportError:
    PDF = False


def fake_environment(root, name):
    py = local_env.interpreter(local_env.local_dir(root) / local_env.DEFAULT['environments'][name]['path'])
    py.parent.mkdir(parents=True)
    py.write_text('', encoding='utf-8')
    return py


class Packages(unittest.TestCase):
    def state(self, root):
        return {r['package']: r for r in local_env.packages(root)}

    def test_nothing_installed_is_not_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            local_env.init(root)
            self.assertEqual([(r['installed'], r['partly']) for r in local_env.packages(root)], [(False, False)] * 2)
            rows = local_env.status(root)
            self.assertEqual({r['ok'] for r in rows}, {None})
            self.assertTrue(all('--add ' + r['package'] in r['note'] for r in rows), rows)

    def test_full_package_needs_its_models_and_the_light_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            local_env.init(root)
            fake_environment(root, 'docling')
            self.assertEqual(self.state(root)['pdf-full']['missing'], ['models'])
            (local_env.model_folders(root)[0] / 'model.safetensors').write_text('x', encoding='utf-8')
            self.assertTrue(self.state(root)['pdf-full']['installed'])
            self.assertEqual(local_env.PACKAGES['pdf-full']['needs'], ['pdf-light'])

    def test_validation_runs_in_the_package_that_is_there(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            local_env.init(root)
            self.assertEqual(local_env.env_for('validate', root)[0], 'pdf')
            fake_environment(root, 'docling')
            self.assertEqual(local_env.env_for('validate', root)[0], 'docling')
            fake_environment(root, 'pdf')
            self.assertEqual(local_env.env_for('validate', root)[0], 'pdf')
            self.assertEqual(local_env.env_for('ocr', root)[0], 'docling')

    def test_remove_deletes_environment_and_models_and_keeps_the_rest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            local_env.init(root)
            fake_environment(root, 'pdf'); fake_environment(root, 'docling')
            for folder in local_env.model_folders(root):
                (folder / 'sub').mkdir(); (folder / 'sub' / 'model.bin').write_text('x' * 10, encoding='utf-8')
            work = local_env.local_dir(root) / local_env.term('work/docling') / 'kept.txt'
            work.write_text('x', encoding='utf-8')
            with self.assertRaises(SystemExit) as refused:
                local_env.remove('pdf-light', root)
            self.assertIn('--remove pdf-full', str(refused.exception.code))
            out = local_env.remove('pdf-full', root)
            self.assertEqual(len(out['deleted']), 3)
            state = self.state(root)
            self.assertFalse(state['pdf-full']['installed'] or state['pdf-full']['partly'])
            self.assertTrue(state['pdf-light']['installed'])
            self.assertTrue(all(f.is_dir() and not any(f.iterdir()) for f in local_env.model_folders(root)))
            self.assertTrue(work.is_file() and (local_env.local_dir(root) / 'pdf-config.json').is_file())
            local_env.remove('pdf-light', root)
            self.assertFalse(self.state(root)['pdf-light']['installed'])

    def test_add_builds_what_the_package_needs_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            built = []
            with mock.patch.object(local_env, 'build', side_effect=lambda name, python=None, root=None: built.append((name, python)) or {}), \
                 mock.patch.object(local_env, 'fetch_models', side_effect=lambda root=None: built.append(('models', None)) or {}), \
                 mock.patch.object(local_env, 'status', return_value=[dict(ok=True)]):
                out = local_env.add('pdf-full', '/a/python3.12', root)
            self.assertEqual(built, [('pdf', None), ('docling', '/a/python3.12'), ('models', None)])
            self.assertTrue(out['ok'])

    def test_a_python_without_venv_is_said_in_plain_words_and_nothing_is_installed(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            real = local_env.subprocess.run
            calls = []

            def run(cmd, **kw):
                calls.append(cmd)
                if cmd[1:3] == ['-c', 'import venv, ensurepip']:
                    return mock.Mock(returncode=1)
                if 'venv' in cmd or 'pip' in cmd:
                    raise AssertionError('nothing may be built or installed: %r' % (cmd,))
                return real(cmd, **kw)
            with mock.patch.object(local_env.subprocess, 'run', run):
                with self.assertRaises(SystemExit) as stop:
                    local_env.build('pdf', python=sys.executable, root=root)
            self.assertIn('venv and ensurepip are missing', str(stop.exception))
            self.assertIn('Nothing was installed', str(stop.exception))

    def test_a_role_without_its_package_names_the_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            local_env.init(Path(tmp))
            with mock.patch.object(local_env, 'ROOT', Path(tmp)), mock.patch.object(sys, 'argv', ['local_env.py', '--run', 'docling', '--', 'x.py']), \
                 mock.patch.object(local_env, 'env_for', side_effect=lambda role, root=None: local_env.__dict__['_env_for'](role, Path(tmp))):
                with self.assertRaises(SystemExit) as stopped:
                    local_env.main()
            self.assertIn('--add pdf-full', str(stopped.exception.code))


local_env._env_for = local_env.env_for


def _pdf(path, texts):
    """One page per text; an empty text gives a page without a text layer."""
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    writer = PdfWriter()
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'),
                             NameObject('/BaseFont'): NameObject('/Helvetica')})
    fref = writer._add_object(font)
    for text in texts:
        page = writer.add_blank_page(400, 300)
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): fref})})
        stream = DecodedStreamObject()
        lines = ' '.join(f'1 0 0 1 20 {260 - 16 * i} Tm ({line}) Tj' for i, line in enumerate(text.split('\n'))) if text else ''
        stream.set_data((f'BT /F1 11 Tf {lines} ET' if text else '0.9 g 20 20 360 260 re f').encode('latin-1'))
        page[NameObject('/Contents')] = writer._add_object(stream)
    with open(path, 'wb') as out:
        writer.write(out)


PAGE = 'This is page %d of a long report about a subject.\nIt has two lines of text on every page it prints.\nAnd a third line so the page is not short at all.\nA fourth line follows the third line here as well.'


@unittest.skipUnless(PDF, 'requires pypdf and pypdfium2 (the package pdf-light)')
class WithoutDocling(unittest.TestCase):
    def package(self, tmp, without_docling):
        from prepare_sources import text_layer_package
        pdf = Path(tmp) / 'long.pdf'
        if not pdf.exists():
            _pdf(pdf, [PAGE % n if n != 3 else '' for n in range(1, 15)])
        out = Path(tmp) / ('with' if without_docling else 'plain')
        return text_layer_package(pdf, out, without_docling), out

    def test_a_long_pdf_with_a_page_without_text_is_refused_on_the_ordinary_route(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError) as refused:
                self.package(tmp, False)
            self.assertIn('--without-docling', str(refused.exception))

    def test_package_is_marked_and_the_page_without_text_is_to_be_transcribed(self):
        from pdf_contract import TRANSCRIPTION
        with tempfile.TemporaryDirectory() as tmp:
            need, out = self.package(tmp, True)
            extraction = json.loads((out / 'extraction.json').read_text(encoding='utf-8'))
            self.assertIs(extraction['without_docling'], True)
            self.assertEqual(extraction['transcribe_pages'], [3])
            reviews = json.loads((out / 'reviews-template.json').read_text(encoding='utf-8'))
            self.assertEqual(len(reviews), 14)
            self.assertEqual([p for p, r in reviews.items() if 'transcription' in r], ['3'])
            self.assertEqual(reviews['3']['transcription']['method'], TRANSCRIPTION)
            self.assertIn(3, need)
            self.assertTrue((out / 'page-003.png').is_file())
            self.assertEqual((out / 'docling-pages' / '003-reading.txt').read_text(encoding='utf-8'), '')

    def review(self, tmp, seen):
        import apply_page_check
        _, out = self.package(tmp, True)
        reviews = json.loads((out / 'reviews-template.json').read_text(encoding='utf-8'))
        spec = dict(reviewer='Agent', date='2026-12-09', agent='Agent', model='Model X', model_version='1', model_id='model-x',
                    seen_as=seen, status=term('checked'), observations=['The page is a grey box with the words written below.'],
                    whole_page=dict(after='The words on the scanned page.', reason='Transcribed from the page image.'))
        return apply_page_check.page_review(out, reviews['3'], spec, 3, reviews['3']['source_sha256']), reviews, out

    def test_page_check_names_who_transcribed_the_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            (review, text, _, _), _, _ = self.review(tmp, term('image'))
            self.assertEqual(text, 'The words on the scanned page.')
            self.assertEqual({k: review['transcription'][k] for k in ('agent', 'model', 'model_id', 'date')},
                             dict(agent='Agent', model='Model X', model_id='model-x', date='2026-12-09'))

    def test_a_transcribed_page_cannot_be_compared_as_text(self):
        import apply_page_check
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(apply_page_check.SpecError):
                self.review(tmp, term('text'))

    def test_the_marks_cannot_be_left_out(self):
        from pdf_contract import (marking_errors, extractor_tool, TEXT_LAYER_EXTRACTOR, WITHOUT_DOCLING, WITH_TRANSCRIPTION, NAMES)
        with tempfile.TemporaryDirectory() as tmp:
            (review, _, _, _), reviews, out = self.review(tmp, term('image'))
            extraction = json.loads((out / 'extraction.json').read_text(encoding='utf-8'))
            unfinished = dict(reviews)
            self.assertTrue(any('agent' in e for e in marking_errors(extraction, unfinished)))  # the template names nobody
            done = dict(reviews, **{'3': review})
            self.assertEqual(marking_errors(extraction, done), [])
            name = NAMES.text('pdf_publish_extractor', tool=extractor_tool(extraction, done))
            self.assertTrue(name.startswith(TEXT_LAYER_EXTRACTOR + WITHOUT_DOCLING + WITH_TRANSCRIPTION), name)
            self.assertEqual(marking_errors(extraction, done, name), [])
            plain = NAMES.text('pdf_publish_extractor', tool=TEXT_LAYER_EXTRACTOR)
            self.assertTrue(marking_errors(extraction, done, plain))  # a reading edition that hides how it was made
            self.assertTrue(marking_errors(dict(extraction, without_docling=False), done))  # a transcription outside a marked package
            ordinary = {p: {k: v for k, v in r.items() if k != 'transcription'} for p, r in done.items()}
            self.assertTrue(marking_errors(extraction, ordinary))  # the mark taken off the page
            self.assertTrue(marking_errors(dict(tool=extraction['tool']), ordinary, name))  # a mark the extraction does not have
            self.assertEqual(marking_errors(dict(tool=extraction['tool']), ordinary, plain), [])


if __name__ == '__main__':
    unittest.main()
