"""A page with a very heavy drawing keeps its text layer; synthetic data only."""
import io
import unittest

import pdf_limits


def heavy_page_pdf(drawing_operations):
    """One page with a Helvetica text line after `drawing_operations` tiny line segments."""
    from pypdf import PdfWriter
    from pypdf.generic import (ContentStream, DecodedStreamObject, DictionaryObject, NameObject)
    writer = PdfWriter()
    page = writer.add_blank_page(width=200, height=200)
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'),
                             NameObject('/BaseFont'): NameObject('/Helvetica')})
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
    drawing = b'0 0 m 1 1 l S\n' * drawing_operations
    stream = DecodedStreamObject()
    stream.set_data(drawing + b'BT /F1 12 Tf 10 100 Td (Acknowledgments) Tj ET\n')
    page[NameObject('/Contents')] = writer._add_object(stream)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


class PdfLimitTests(unittest.TestCase):
    def setUp(self):
        try:
            import pypdf
        except ModuleNotFoundError:
            self.skipTest('pypdf is not installed; the test runs in the validate environment')
        self.pypdf = pypdf
        if not hasattr(pypdf, 'overwrite_configuration'):
            self.skipTest('this pypdf has no parsing limit')
        self.before = pypdf.get_configuration().stream_parsing_work_maximum_count

    def tearDown(self):
        self.pypdf.overwrite_configuration(stream_parsing_work_maximum_count=self.before)

    def test_limit_is_raised_and_never_lowered(self):
        self.pypdf.overwrite_configuration(stream_parsing_work_maximum_count=1000)
        self.assertEqual(pdf_limits.raise_parsing_limit(), pdf_limits.PARSING_WORK_MAXIMUM)
        self.pypdf.overwrite_configuration(stream_parsing_work_maximum_count=pdf_limits.PARSING_WORK_MAXIMUM * 2)
        self.assertEqual(pdf_limits.raise_parsing_limit(), pdf_limits.PARSING_WORK_MAXIMUM * 2)

    def test_heavy_page_keeps_its_text(self):
        from pypdf import PdfReader
        from pypdf.errors import LimitReachedError
        data = heavy_page_pdf(drawing_operations=2000)
        self.pypdf.overwrite_configuration(stream_parsing_work_maximum_count=5000)
        with self.assertRaises(LimitReachedError):
            PdfReader(io.BytesIO(data)).pages[0].extract_text()
        self.pypdf.overwrite_configuration(stream_parsing_work_maximum_count=5000)
        pdf_limits.raise_parsing_limit()
        self.assertIn('Acknowledgments', PdfReader(io.BytesIO(data)).pages[0].extract_text())

    def test_text_layer_extraction_raises_the_limit(self):
        import tempfile
        from pathlib import Path
        import pdf_three_layers
        self.pypdf.overwrite_configuration(stream_parsing_work_maximum_count=5000)
        with tempfile.TemporaryDirectory() as folder:
            pdf = Path(folder) / 'heavy.pdf'
            pdf.write_bytes(heavy_page_pdf(drawing_operations=2000))
            raw = pdf_three_layers.extract(pdf)
        self.assertIn('Acknowledgments', raw['pages'][0]['text'])


if __name__ == '__main__':
    unittest.main()
