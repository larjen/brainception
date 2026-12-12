#!/usr/bin/env python3
"""refresh.py runs the generators that exist, in both modes, and reports a failing one."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import refresh

ROOT = Path(__file__).resolve().parents[2]


class Refresh(unittest.TestCase):
    def test_every_program_exists(self):
        for cmd in refresh.WRITE + refresh.CHECK:
            self.assertTrue((ROOT / '00-System/scripts' / cmd[0]).is_file(), cmd[0])

    def test_help_runs_nothing(self):
        r = subprocess.run([sys.executable, str(ROOT / '00-System/scripts/refresh.py'), '--help'], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(r.returncode, 0)
        self.assertIn('--check', r.stdout)

    def test_a_failing_program_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            scripts = Path(tmp) / '00-System/scripts'
            scripts.mkdir(parents=True)
            for cmd in refresh.CHECK:
                (scripts / cmd[0]).write_text('import sys\nprint(\'{"not_up_to_date": []}\')\n', encoding='utf-8')
            rows, ok = refresh.run(tmp, check=True)
            self.assertTrue(ok)
            self.assertEqual([r['output'] for r in rows], [{'not_up_to_date': []}] * len(refresh.CHECK))
            (scripts / refresh.CHECK[-1][0]).write_text('import sys\nprint(\'{"not_up_to_date": ["A.md"]}\')\nsys.exit(1)\n', encoding='utf-8')
            rows, ok = refresh.run(tmp, check=True)
            self.assertFalse(ok)
            self.assertEqual(rows[-1]['output'], {'not_up_to_date': ['A.md']})


if __name__ == '__main__':
    unittest.main()
