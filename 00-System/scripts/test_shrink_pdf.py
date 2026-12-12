#!/usr/bin/env python3
"""Tests for shrink_pdf.py and shrink_image_text.py with small invented PDFs.

Shrinking requires pikepdf (the PDF environment), the rendering check pypdfium2 (the validate environment).
If the file runs in an environment without pikepdf, it reruns the shrink tests itself in the PDF environment
via local_env.py, so `run_tests.py shrink` tests both. Writes only in temporary folders.
"""
import io, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bank_schema

N = bank_schema.names()
T = bank_schema.term

try:
    import pikepdf
    from PIL import Image
except ImportError:
    pikepdf = None


def photo(size, mode='RGB'):
    """Photo-like image without text: smooth colours and a little noise, so the JPEG does not become trivially small."""
    import random
    random.seed(7)
    w, h = size
    small = Image.new('RGB', (64, 48))
    small.putdata([(random.randint(0, 255), random.randint(0, 255), random.randint(0, 255)) for _ in range(64 * 48)])
    img = small.resize(size, Image.BICUBIC)
    noise = Image.effect_noise(size, 40).convert('RGB')
    img = Image.blend(img, noise, 0.25)
    return img.convert(mode)


def jpeg_bytes(img, quality=95):
    b = io.BytesIO(); img.save(b, 'JPEG', quality=quality); return b.getvalue()


def pdf_with_jpeg(size=(2400, 1600), mode='RGB', extra=None):
    """Page 1 with text in a standard font, page 2 with a JPEG photo and a line of text on top."""
    pdf = pikepdf.new()
    font = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica))
    cs = {'RGB': pikepdf.Name.DeviceRGB, 'L': pikepdf.Name.DeviceGray, 'CMYK': pikepdf.Name.DeviceCMYK}[mode]
    xo = pikepdf.Stream(pdf, jpeg_bytes(photo(size, mode)))
    xo.Type, xo.Subtype, xo.Filter = pikepdf.Name.XObject, pikepdf.Name.Image, pikepdf.Name.DCTDecode
    xo.Width, xo.Height, xo.ColorSpace, xo.BitsPerComponent = size[0], size[1], cs, 8
    for k, v in (extra or {}).items():
        xo[k] = v
    p1 = pdf.add_blank_page()
    p1.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font))
    p1.Contents = pdf.make_stream(b'BT /F1 12 Tf 72 720 Td (Front page with text) Tj ET')
    p2 = pdf.add_blank_page()
    p2.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font), XObject=pikepdf.Dictionary(Im0=xo))
    p2.Contents = pdf.make_stream(b'q 540 0 0 360 36 400 cm /Im0 Do Q BT /F1 24 Tf 72 300 Td (Heading above photo) Tj ET')
    b = io.BytesIO(); pdf.save(b); return b.getvalue()


@unittest.skipIf(pikepdf is None, 'requires the PDF environment; run via local_env.py --run pdf')
class ShrinkJpeg(unittest.TestCase):
    def setUp(self):
        import shrink_pdf
        self.s = shrink_pdf

    def test_large_jpeg_is_downscaled_and_text_kept(self):
        data = pdf_with_jpeg()
        info = self.s.shrink_info(data)
        self.assertEqual((info['count'], info['pages']), (1, [2]))
        j, = info['jpegs']
        self.assertEqual((j['width'], j['height'], j['new_width'], j['new_height'], j['pages']), (2400, 1600, 2000, 1333, [2]))
        self.assertLess(len(info['new']), len(data))
        self.assertEqual(self.s.text_and_pages(data), self.s.text_and_pages(info['new']))
        self.assertIn('Heading above photo', self.s.text_and_pages(info['new'])[0][1])
        with pikepdf.open(io.BytesIO(info['new'])) as pdf:
            page = pdf.pages[1]
            img = page.Resources.XObject.Im0
            self.assertEqual((str(img.Filter), int(img.Width), int(img.Height), str(img.ColorSpace)), ('/DCTDecode', 2000, 1333, '/DeviceRGB'))
            self.assertEqual(str(page.Resources.Font.F1.BaseFont), '/Helvetica')
            self.assertEqual(page.Contents.read_bytes(), b'q 540 0 0 360 36 400 cm /Im0 Do Q BT /F1 24 Tf 72 300 Td (Heading above photo) Tj ET')
        self.assertEqual(self.s.shrink_details(data)[1:], (1, [2]))

    def test_cmyk_jpeg_keeps_colour_space(self):
        info = self.s.shrink_info(pdf_with_jpeg(mode='CMYK'))
        self.assertEqual(len(info['jpegs']), 1)
        with pikepdf.open(io.BytesIO(info['new'])) as pdf:
            img = pdf.pages[1].Resources.XObject.Im0
            self.assertEqual(str(img.ColorSpace), '/DeviceCMYK')
            self.assertEqual(pikepdf.PdfImage(img).as_pil_image().mode, 'CMYK')

    def test_small_or_special_jpegs_are_untouched(self):
        self.assertEqual(self.s.shrink_info(pdf_with_jpeg(size=(2000, 1500)))['jpegs'], [])
        decode = pikepdf.Array([1, 0, 1, 0, 1, 0])
        self.assertEqual(self.s.shrink_info(pdf_with_jpeg(extra={'/Decode': decode}))['jpegs'], [])

    def test_report_must_clear_each_jpeg(self):
        data = pdf_with_jpeg()
        info = self.s.shrink_info(data)
        new, pages, jpegs = info['new'], info['pages'], info['jpegs']
        self.assertIn('not checked', self.s.image_text_problem(None, data, new, pages, jpegs))
        obj = jpegs[0]['object']
        rep = dict(format=T('shrink-image-text-v1'), original_sha256=self.s.sha(data), candidate_sha256=self.s.sha(new),
                   pages=[dict(page=2, status=T('equal'))])
        with tempfile.TemporaryDirectory() as tmp:
            r = Path(tmp) / 'r.json'
            r.write_text(json.dumps(rep), encoding='utf-8')
            self.assertIn('not checked for text', self.s.image_text_problem(r, data, new, pages, jpegs))
            rep['jpeg_images'] = [dict(object=obj, sha256=self.s.sha(jpegs[0]['raw']), status=T('carries text'))]
            r.write_text(json.dumps(rep), encoding='utf-8')
            self.assertIn('carries text', self.s.image_text_problem(r, data, new, pages, jpegs))
            rep['jpeg_images'][0]['sha256'] = '0' * 64; rep['jpeg_images'][0]['status'] = T('no text')
            r.write_text(json.dumps(rep), encoding='utf-8')
            self.assertIn('not checked for text', self.s.image_text_problem(r, data, new, pages, jpegs))
            rep['jpeg_images'][0]['sha256'] = self.s.sha(jpegs[0]['raw'])
            r.write_text(json.dumps(rep), encoding='utf-8')
            self.assertIsNone(self.s.image_text_problem(r, data, new, pages, jpegs))
            rep['pages'][0]['status'] = T('differs'); r.write_text(json.dumps(rep), encoding='utf-8')
            self.assertIn('differs', self.s.image_text_problem(r, data, new, pages, jpegs))
            # one passed report from another engine settles it.
            ok = Path(tmp) / 'ok.json'; good = json.loads(r.read_text(encoding='utf-8')); good['pages'][0]['status'] = T('equal'); ok.write_text(json.dumps(good), encoding='utf-8')
            self.assertIsNone(self.s.image_text_problem([r, ok], data, new, pages, jpegs))
            self.assertIn('r.json', self.s.image_text_problem([r], data, new, pages, jpegs))

    def test_method_names_jpeg_only_when_used(self):
        jpeg = N.text('shrink_pdf_method_jpeg', max_side=2000, quality=self.s.JPEG_Q)
        self.assertNotIn(jpeg, self.s.method())
        self.assertIn(jpeg, self.s.method(1))
        self.assertIn('text layer', self.s.method(1))

    def test_material_with_processing_is_not_shrunk(self):
        # a derived PDF already has a processing record; a second block would be a duplicate key that hides one of them.
        note = ('---\nid: test-note\nupdated: \'2026-01-01\'\nmaterials:\n- kind: pdf\n  path: "orig.pdf"\n  bytes: 10\n  sha256: deadbeef\n'
                "  processing:\n    method: 'split off by the journal'\n    date: '2026-01-01'\n- kind: pdf\n  path: \"other.pdf\"\n  bytes: 3\n  sha256: beef\n---\nbody text\n")
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'n.md'
            p.write_text(note, encoding='utf-8')
            self.assertTrue(self.s.has_processing([p], 'orig.pdf'))
            self.assertFalse(self.s.has_processing([p], 'other.pdf'))
            with self.assertRaises(ValueError):
                self.s.update_note(p, 'orig.pdf', 'new.pdf', b'x' * 10, b'yyy', '2026-11-12')
            self.assertEqual(p.read_text(encoding='utf-8'), note)

    def test_update_note_rewrites_sha256_even_before_bytes(self):
        # sha256 must be updated regardless of order, and the processing block must not end up inside provenance.
        note = ('---\n'
                "id: test-note\n"
                "updated: '2026-01-01'\n"
                'materials:\n'
                '- kind: ' + T('transcript') + '\n'
                '  path: "orig.pdf"\n'
                '  bytes: 10\n'
                '  sha256: deadbeef\n'
                '  provenance:\n'
                '    tool: prepare_sources 1\n'
                "    date: '2026-01-01'\n"
                '---\n'
                'body text\n')
        import yaml as _yaml
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'n.md'
            p.write_text(note, encoding='utf-8')
            old_data, new_data = b'x' * 10, b'yyy'
            self.s.update_note(p, 'orig.pdf', 'new.pdf', old_data, new_data, '2026-11-12')
            text = p.read_text(encoding='utf-8')
            meta = _yaml.safe_load(text.split('---', 2)[1])
            m, = meta['materials']
            self.assertEqual(m['path'], 'new.pdf')
            self.assertEqual(m['sha256'], self.s.sha(new_data))
            self.assertEqual(m['bytes'], len(new_data))
            self.assertEqual(m['provenance']['tool'], 'prepare_sources 1')
            self.assertEqual(m['processing']['original_sha256'], self.s.sha(old_data))
            self.assertEqual(meta['updated'], '2026-11-12')


try:
    import pypdfium2  # noqa: F401
    from PIL import Image as _Image, ImageOps
except ImportError:
    pypdfium2 = None


class FakeOCR:
    provenance = {'engine': 'fake'}

    def __init__(self, text=''):
        self.text = text

    def read(self, image):
        return {'text': self.text}


@unittest.skipIf(pypdfium2 is None, 'requires pypdfium2 (the validate environment)')
class ImageTextCheck(unittest.TestCase):
    def setUp(self):
        import shrink_image_text
        self.b = shrink_image_text
        self.tmp = tempfile.TemporaryDirectory(); self.d = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def manifest(self, candidate_image):
        from text_check import digest
        img = _Image.new('RGB', (300, 200), (30, 90, 200))
        orig, cand, jpg = self.d / 'o.pdf', self.d / 'c.pdf', self.d / 'b.jpg'
        img.save(orig, 'PDF', resolution=72); candidate_image(img).save(cand, 'PDF', resolution=72); img.save(jpg, 'JPEG')
        m = dict(format=T('shrink-candidate-v1'), original_path='x.pdf', original_file=str(orig), original_sha256=digest(orig.read_bytes()),
                 candidate_file=str(cand), candidate_sha256=digest(cand.read_bytes()), pages=[1],
                 jpeg_images=[dict(object='5 0', pages=[1], file=str(jpg), sha256=digest(jpg.read_bytes()))])
        p = self.d / 'm.json'; p.write_text(json.dumps(m), encoding='utf-8'); return p

    def test_image_words_ignore_punctuation(self):
        self.assertEqual(self.b.image_words('— . , ( )'), [])
        self.assertEqual(self.b.image_words('… A1 é'), ['A1', 'é'])

    def test_photo_without_text_passes(self):
        r = self.b.run(self.manifest(lambda im: im.copy()), 'rapidocr', None, ocr=FakeOCR(''))
        self.assertEqual(r['result'], T('equal'))
        self.assertEqual(r['jpeg_images'][0]['status'], T('no text'))
        self.assertEqual(r['pages'][0]['pixel_mean_diff'], 0)

    def test_text_in_image_blocks(self):
        r = self.b.run(self.manifest(lambda im: im.copy()), 'rapidocr', None, ocr=FakeOCR('SALES 2018'))
        self.assertEqual((r['result'], r['jpeg_images'][0]['status']), (T('differs'), T('carries text')))

    def test_changed_rendering_blocks_even_with_equal_ocr(self):
        r = self.b.run(self.manifest(ImageOps.invert), 'rapidocr', None, ocr=FakeOCR(''))
        self.assertEqual((r['result'], r['pages'][0]['status']), (T('differs'), T('differs')))
        self.assertIn('pixel_problem', r['pages'][0])

    def test_changed_jpeg_file_is_refused(self):
        m = self.manifest(lambda im: im.copy())
        (self.d / 'b.jpg').write_bytes(b'x')
        with self.assertRaises(ValueError):
            self.b.run(m, 'rapidocr', None, ocr=FakeOCR(''))


class RemoveDuplicateRewrite(unittest.TestCase):
    """remove_pdf_duplicates.rewrite finds the quoted path that shrink_pdf.py writes and updates its material item."""
    def test_quoted_path_and_hash_before_path(self):
        from remove_pdf_duplicates import rewrite
        note = ('materials:\n- kind: original\n  sha256: aaa\n  path: "A — 1/b-2.pdf"\n  bytes: 10\n  processing:\n'
                "    original_path: 'A — 1/b-2.pdf'\n- kind: original\n  path: A — 1/c.pdf\n  sha256: ccc\n  bytes: 3\n"
                'Text [[A — 1/b-2.pdf]].\n')
        out = rewrite(note, 'A — 1/b-2.pdf', 'A — 1/b.pdf', 'bbb', 7)
        self.assertIn('  sha256: bbb\n  path: "A — 1/b.pdf"\n  bytes: 7\n', out)
        self.assertIn("original_path: 'A — 1/b-2.pdf'", out)
        self.assertIn('  path: A — 1/c.pdf\n  sha256: ccc\n  bytes: 3\n', out)
        self.assertIn('[[A — 1/b.pdf]]', out)

    def test_path_first_in_item(self):
        from remove_pdf_duplicates import rewrite
        out = rewrite('materials:\n- path: x-2.pdf\n  sha256: a\n  bytes: 1\n', 'x-2.pdf', 'x.pdf', 'b', 2)
        self.assertEqual(out, 'materials:\n- path: "x.pdf"\n  sha256: b\n  bytes: 2\n')


if __name__ == '__main__':
    if pikepdf is None and os.environ.get('SHRINK_TEST_IN_PDF'):
        sys.exit('The PDF environment lacks pikepdf; the shrink tests cannot run')
    if pikepdf is None and not os.environ.get('SHRINK_TEST_IN_PDF'):
        import local_env
        if not local_env.interpreter(local_env.env_for('pdf')[1]).exists():
            # A bank whose PDF environment is not built yet: the shrink tests are skipped.
            print('The PDF environment is not built; the shrink tests are skipped.')
            sys.exit(0 if unittest.main(argv=[sys.argv[0], 'ImageTextCheck'], exit=False).result.wasSuccessful() else 1)
        # The shrink tests require the PDF environment; run them there and the rest here.
        r = subprocess.run([sys.executable, str(HERE / 'local_env.py'), '--run', 'pdf', '--', str(Path(__file__).resolve()), 'ShrinkJpeg'],
                           env=dict(os.environ, SHRINK_TEST_IN_PDF='1'))
        res = unittest.main(argv=[sys.argv[0], 'ImageTextCheck'], exit=False).result
        sys.exit(0 if r.returncode == 0 and res.wasSuccessful() else 1)
    unittest.main()
