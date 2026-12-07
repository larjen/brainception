"""The text-layer route requires a page image for images of any size and for vector graphics. Synthetic data."""
import sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_sources import graphics_reason, VECTOR

try:
    import pypdfium2  # noqa: F401
    PDFIUM = True
except ImportError:
    PDFIUM = False


class BasicTests(unittest.TestCase):
    def test_pure_text_page_requires_nothing(self):
        self.assertIsNone(graphics_reason(dict(figures=0, images=0, paths_drawn=1)))

    def test_small_image_requires_page_image(self):
        self.assertIn('images', graphics_reason(dict(figures=0, images=1, paths_drawn=0)))

    def test_vector_graphics_requires_page_image(self):
        self.assertIn('vector graphics', graphics_reason(dict(figures=0, images=0, paths_drawn=VECTOR)))
        self.assertIsNone(graphics_reason(dict(figures=0, images=0, paths_drawn=VECTOR - 1)))


def _pdf(path, rects):
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    writer = PdfWriter()
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'),
                             NameObject('/BaseFont'): NameObject('/Helvetica')})
    fref = writer._add_object(font)
    for n in rects:
        page = writer.add_blank_page(300, 200)
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): fref})})
        bars = ' '.join(f'{10 + (i % 20) * 12} {20 + (i // 20) * 10} 8 6 re f' for i in range(n))
        stream = DecodedStreamObject()
        stream.set_data(f'BT /F1 12 Tf 20 170 Td (Figure 1) Tj ET {bars}'.encode('latin-1'))
        page[NameObject('/Contents')] = writer._add_object(stream)
    with open(path, 'wb') as out:
        writer.write(out)


@unittest.skipUnless(PDFIUM, 'requires pypdfium2 (role docling or validate)')
class PageGraphicsTests(unittest.TestCase):
    def test_diagram_paths_are_counted(self):
        from prepare_sources import page_graphics
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / 'a.pdf'
            _pdf(pdf, [0, 80])
            g = page_graphics(pdf)
        self.assertIsNone(graphics_reason(g[1]))
        self.assertGreaterEqual(g[2]['paths_drawn'], VECTOR)
        self.assertIn('vector graphics', graphics_reason(g[2]))


if __name__ == '__main__':
    unittest.main()
