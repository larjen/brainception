import unittest
from source_paths import valid_publication, valid_url_basis
from split_pages import page_list


class Publication(unittest.TestCase):
    # year and year-month are allowed.
    def test_allowed_forms(self):
        for v in ('unknown', '1990', 2025, '2026-10', '2026-11-03'):
            self.assertTrue(valid_publication(v), v)

    def test_rejected_forms(self):
        for v in ('1985; reprinted March 1999', '2016, autumn', '2026-13', '2026-02-30', '26', '2026-1', ''):
            self.assertFalse(valid_publication(v), v)


class UrlBasis(unittest.TestCase):
    def test_core_values_with_remark(self):
        for v in ('pdf-footer', 'pdf-host-page', 'pdf-link', 'pdf-text, protocol added',
                  'pdf-metadata (prism:doi)', "pdf-footer, query part cut off in the PDF",
                  'web-search, the page text compared', 'web-search, the page did not respond', 'owner-link (queue-link-83bba08c8c46)'):
            self.assertTrue(valid_url_basis(v), v)

    def test_unknown(self):
        for v in ('researchgate', 'pdf-text-layer', 'PDF-footer', 'websearch', 'web', ''):
            self.assertFalse(valid_url_basis(v), v)


class Separate(unittest.TestCase):
    # split out the article's pages.
    def test_page_ranges(self):
        self.assertEqual(page_list('13-19', 41), list(range(13, 20)))
        self.assertEqual(page_list('3, 5-6', 10), [3, 5, 6])

    def test_invalid_intervals(self):
        for spec in ('0-2', '40-42', '5-3', '2,2'):
            with self.assertRaises(ValueError):
                page_list(spec, 41)


if __name__ == '__main__':
    unittest.main()
