#!/usr/bin/env python3
"""The PDF facts cache in prepare_sources.py: an unchanged hash is read from the cache; a changed hash, a new pypdf version
and --no-cache read the PDF again, and errors are not cached."""
import json, tempfile, unittest
from pathlib import Path
from unittest import mock
import prepare_sources as ps
from bank_schema import term, own_term
from local_env import LOCAL  # the local folder (.local) as the scripts name it


class PdfCacheTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup)
        self.root = Path(td.name); (self.root / LOCAL).mkdir()
        self.cache = self.root / LOCAL / 'cache' / own_term('pdf-facts.json')  # the machine's cache, in the bank's own names
        self.pdf = self.root / 'a.pdf'; self.pdf.write_bytes(b'%PDF-1.4 test')
        self.version = '5.0'
        p = mock.patch('importlib.metadata.version', side_effect=lambda name: self.version); p.start(); self.addCleanup(p.stop)
        ps.PDF_CACHE = None; self.addCleanup(setattr, ps, 'PDF_CACHE', None)
        self.calls = 0

    def facts(self, path):
        self.calls += 1
        return {'pages': 2, 'chars': 500, 'poor_pages': []}

    def run_check(self, digest, use_count=True):
        ps.PDF_CACHE = None; ps.pdf_cache(self.root, use_count=use_count)
        with mock.patch.object(ps, 'pdf_facts', side_effect=self.facts):
            out = ps.cached_pdf_facts(self.root, self.pdf, digest)
        ps.save_pdf_cache()
        return out

    def test_unchanged_hash_read_from_cache(self):
        self.assertEqual(self.run_check('h1'), {'pages': 2, 'chars': 500, 'poor_pages': []})
        self.run_check('h1')
        self.assertEqual(self.calls, 1)
        self.assertTrue(self.cache.is_file())

    def test_changed_hash_and_new_pypdf_reads_again(self):
        self.run_check('h1'); self.run_check('h2')
        self.version = '6.0'; self.run_check('h2')
        self.assertEqual(self.calls, 3)

    def test_without_cache_reads_again(self):
        self.run_check('h1'); self.run_check('h1', use_count=False)
        self.assertEqual(self.calls, 2)

    def test_errors_are_not_saved(self):
        ps.PDF_CACHE = None; ps.pdf_cache(self.root)
        with mock.patch.object(ps, 'pdf_facts', side_effect=ValueError('broken')):
            with self.assertRaises(ValueError):
                ps.cached_pdf_facts(self.root, self.pdf, 'h1')
        ps.save_pdf_cache()
        self.assertFalse(self.cache.exists())

    def test_broken_cache_file_is_empty(self):
        f = self.cache; f.parent.mkdir(); f.write_text('{not json', encoding='utf-8')
        self.run_check('h1')
        self.assertEqual(self.calls, 1)
        self.assertIn('h1|pypdf 5.0|poor %d' % ps.POOR, json.loads(f.read_text(encoding='utf-8')))


if __name__ == '__main__':
    unittest.main()
