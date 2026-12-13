"""Preservation and failure tests for the text layer; synthetic data only."""
import unittest
from bank_schema import term
from text_check import normalize, page_coverage, coverage, digest, quote_match

class TextTests(unittest.TestCase):
    def test_dehyphenation_requires_independent_document_word(self):
        text,report=normalize('A work-\nplace. A fu-\nture.',document='Workplace is a word.',join_hyphens=True)
        self.assertEqual(text,'A workplace. A fu-\nture.')
        self.assertEqual(len(report['changes']),1)
        self.assertEqual(len(report['unresolved']),1)
    def test_normalization_keeps_numbers_and_negation(self):
        text,report=normalize('ﬁrms did not get −1,5 % /f_lights.',join_hyphens=True)
        self.assertEqual(text,'firms did not get −1,5 % flights.')
        self.assertEqual(len(report['changes']),2)
    def test_same_ocr_cannot_certify_complete_page(self):
        p=page_coverage('Same text.','Same text.',source_sha256='a',page=1)
        self.assertEqual(coverage([p]),term('partial'))
    def test_review_is_bound_to_exact_text_and_source(self):
        review=dict(source_sha256='a',page=1,native_sha256=digest('Text.'),ocr_sha256=digest('Text.'),reviewer='A checker',date='2026-11-02',status=term('checked'))
        p=page_coverage('Text.','Text.',review,'a',1)
        self.assertEqual(coverage([p]),term('full'))
        for native,ocr,source in [('Changed.','Text.','a'),('Text.','Changed.','a'),('Text.','Text.','b')]:
            self.assertEqual(coverage([page_coverage(native,ocr,review,source,1)]),term('partial'))
    def test_nonempty_page_cannot_be_certified_as_blank(self):
        review=dict(source_sha256='a',page=1,native_sha256=digest('Text.'),ocr_sha256=None,reviewer='A checker',date='2026-11-02',status=term('no-text'))
        self.assertEqual(coverage([page_coverage('Text.',None,review,'a',1)]),term('partial'))
    def test_quotes_keep_order_numbers_and_negation(self):
        self.assertTrue(quote_match('We found […] no effect.','We found in this group no effect.')['match'])
        for quote in ['We found effect.','We found 15 %.','effect. […] We found']:
            self.assertFalse(quote_match(quote,'We found 1,5 %. We found no effect.')['match'])

if __name__=='__main__':unittest.main()
