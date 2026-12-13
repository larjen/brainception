#!/usr/bin/env python3
"""navigation.affected tolerates a changed file whose previous version in Git has invalid frontmatter."""
import subprocess, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from navigation import affected


class AffectedTests(unittest.TestCase):
    def test_invalid_old_frontmatter_is_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            f = root / 'skill.md'
            f.write_text('---\nname: a\ndescription: Use (text layer: the text layer) here\n---\n# a\n', encoding='utf-8')
            git = ['git', '-C', str(root), '-c', 'user.name=t', '-c', 'user.email=t@t']
            subprocess.run(git[:3] + ['init', '-q'], check=True)
            subprocess.run(git + ['add', '.'], check=True)
            subprocess.run(git + ['commit', '-q', '-m', 'x'], check=True)
            f.write_text('---\nname: a\ndescription: Valid\n---\n# a\n', encoding='utf-8')
            bank = SimpleNamespace(root=root, nodes={}, incoming={})
            self.assertEqual(affected(bank, [f]), [])


if __name__ == '__main__':
    unittest.main()
