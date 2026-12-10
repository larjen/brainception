import unittest
try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = None
import os
import signal
import ocr_image
from ocr_image import post_lookup, adjustments, read_safely, OCRCrash, _isolated, _shift
from bank_schema import term


@unittest.skipUnless(Image, 'requires Pillow (environment ocr or docling)')
class LookupTests(unittest.TestCase):
    def spread(self):
        img = Image.new('RGB', (200, 100), 'white')
        d = ImageDraw.Draw(img)
        for x0 in (10, 110):  # text blocks on each book page, white spine around x=100
            for y in range(10, 90, 8):
                d.rectangle((x0, y, x0 + 80, y + 4), fill='black')
        return img

    def test_split_finds_white_spine(self):
        parts = post_lookup(self.spread(), split_spread=True)
        self.assertEqual([p[0] for p in parts], [term('left'), term('right')])
        self.assertTrue(90 <= parts[0][1].width <= 110)

    def test_rotate_then_split(self):
        turned = self.spread().rotate(270, expand=True)  # the spread lies rotated on the page
        parts = post_lookup(turned, rotation=90, split_spread=True)
        self.assertEqual(parts[0][1].height, 100)
        self.assertTrue(90 <= parts[0][1].width <= 110)

    def test_manual_spine_and_no_split(self):
        self.assertEqual(post_lookup(self.spread(), split_spread=True, spine_value=0.25)[0][1].width, 50)
        self.assertEqual(post_lookup(self.spread())[0][0], term('whole'))
        with self.assertRaises(ValueError):
            post_lookup(self.spread(), split_spread=True, spine_value=1.5)



def crash(engine, models, language, threads, image, conn):
    """Subprocess that crashes with SIGSEGV, as RapidOCR can."""
    os.kill(os.getpid(), signal.SIGSEGV)


class FakeOCR:
    engine, models, language, threads = 'rapidocr', '.', 'eng', 1


@unittest.skipUnless(Image, 'requires Pillow (environment ocr or docling)')
class CrashTests(unittest.TestCase):
    def test_adjusted_images(self):
        img = Image.new('RGB', (1461, 2086), 'white')
        names = [(n, im.size) for n, im, *_ in adjustments(img)]
        self.assertEqual(names[0], ('unchanged', (1461, 2086)))
        for n, (w, h) in names[1:]:
            self.assertEqual((w % 32, h % 32), (0, 0))
        self.assertLessEqual(max(names[2][1]), 2000)

    def test_positions_mapped_back(self):
        r = _shift({'lines': [{'bbox': [26, 36, 126, 56], 'polygon': [[26, 36], [126, 56]]}]}, 16, 16, 0.5, 0.5)
        self.assertEqual(r['lines'][0]['bbox'], [20, 40, 220, 80])
        self.assertEqual(r['lines'][0]['polygon'], [[20, 40], [220, 80]])

    def test_width_and_height_scale_separately(self):
        r = _shift({'lines': [{'bbox': [10, 10, 20, 20], 'polygon': [[10, 10]]}]}, 0, 0, 0.5, 0.25)
        self.assertEqual(r['lines'][0]['bbox'], [20, 40, 40, 80])
        self.assertEqual(r['lines'][0]['polygon'], [[20, 40]])
        img = Image.new('RGB', (1461, 2086), 'white')
        name, im, dx, dy, sx, sy = list(adjustments(img))[2]
        self.assertEqual((sx, sy), (im.size[0] / 1461, im.size[1] / 2086))

    def test_crash_is_isolated_in_child_process(self):
        result, code = _isolated(FakeOCR(), Image.new('RGB', (10, 10)), timeout=60, target=crash)
        self.assertIsNone(result)
        self.assertEqual(code, -signal.SIGSEGV)

    def test_retry_after_crash_and_clear_error(self):
        calls = []
        def fake(ocr, image, timeout=900, target=None):
            calls.append(image.size)
            if len(calls) == 1:
                return None, -11
            return {'lines': [{'bbox': [0, 0, 10, 10]}], 'text': 'x', 'width': image.width, 'height': image.height}, None
        original = ocr_image._isolated
        try:
            ocr_image._isolated = fake
            r = read_safely(FakeOCR(), Image.new('RGB', (100, 50), 'white'))
            self.assertEqual((r['width'], r['height']), (100, 50))
            self.assertEqual(r['guard']['crash'][0]['return_code'], -11)
            self.assertTrue(r['guard']['read_as'].startswith('white border'))
            ocr_image._isolated = lambda *a, **k: (None, -11)
            with self.assertRaises(OCRCrash) as ctx:
                read_safely(FakeOCR(), Image.new('RGB', (100, 50), 'white'))
            self.assertIn('--engine tesseract', str(ctx.exception))
        finally:
            ocr_image._isolated = original



try:
    import docling_core
    import pypdfium2
except ImportError:
    docling_core = None

CRASH = """
import os, signal, sys
sys.path.insert(0, sys.argv[3])
import pypdfium2
from pdf_docling import prepare
pdf = pypdfium2.PdfDocument.new(); pdf.new_page(200, 200); pdf.save(sys.argv[1])
class Crasher:
    def convert(self, *a, **k):
        os.kill(os.getpid(), signal.SIGSEGV)
prepare(sys.argv[1], sys.argv[2], {}, converter=(Crasher(), {'ocr': 'rapidocr'}))
"""


@unittest.skipUnless(docling_core, 'requires the docling environment')
class DoclingCrashTests(unittest.TestCase):
    def test_crash_leaves_page_and_advice(self):
        import json, subprocess, sys, tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'raw'
            p = subprocess.run([sys.executable, '-c', CRASH, str(Path(tmp) / 'a.pdf'), str(out),
                                str(Path(__file__).resolve().parent)], capture_output=True, text=True, encoding='utf-8')
            self.assertEqual(p.returncode, -signal.SIGSEGV)
            marker = json.loads((out / term('page-in-progress.json')).read_text(encoding='utf-8'))
            self.assertEqual(marker['page'], 1)
            self.assertIn('do_ocr', marker['instructions'])
            self.assertIn('Fatal Python error', (out / term('crash.txt')).read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
