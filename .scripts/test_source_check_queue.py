#!/usr/bin/env python3
"""Tests of the source-check queue rule for statements without support in a fully read source."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from source_check_queue import without_evidence

SOURCE = {'type': 'source', 'read_depth': 'full'}
STATEMENT = {'type': 'claim', 'source_check': 'deviation', 'check_depth': 'none',
          'ai_history': [{'action': 'source-check'}]}


class WithoutEvidence(unittest.TestCase):
    def test_checked_against_fully_read_source_is_skipped(self):
        self.assertTrue(without_evidence(STATEMENT, SOURCE))
        self.assertTrue(without_evidence(STATEMENT, dict(SOURCE, read_depth='main-text')))

    def test_source_not_fully_read_stays_in_queue(self):
        self.assertFalse(without_evidence(STATEMENT, dict(SOURCE, read_depth='excerpt')))
        self.assertFalse(without_evidence(STATEMENT, {'type': 'source'}))

    def test_other_outcomes_or_no_check_stay_in_queue(self):
        self.assertFalse(without_evidence(dict(STATEMENT, source_check='checked'), SOURCE))
        self.assertFalse(without_evidence(dict(STATEMENT, check_depth='passage'), SOURCE))
        self.assertFalse(without_evidence(dict(STATEMENT, ai_history=[{'action': 'extraction'}]), SOURCE))


if __name__ == '__main__':
    unittest.main()
