#!/usr/bin/env python3
"""Counterpoint: append only in the owner's notes – no reformatting of metadata or text."""
import unittest
from counterpoint_note import add, check_results

ACTOR = dict(agent='Claude Code', model='Claude Opus 5.5', model_version='unknown', model_id='claude-opus-5-5',
           evidence='A very long justification that yaml.safe_dump with width 110 would wrap if the metadata were dumped again in full.',
           log='[[Log]]')
NOTE = """---
id: opinion-x
type: opinion
origin: own
created: '2026-10-30'
updated: '2026-10-31'
topics:
- '[[Topic]]'
ai_history:
- date: '2026-10-30'
  action: counterpoint
  note_id: opinion-x
  evidence: A very long justification that yaml.safe_dump with width 110 would wrap if the metadata were dumped again in full.
  scope:
  - a
endorsement: provisional
---
# X

## Verbatim wording

> The owner's words.

## Counterpoint

Agent's counterpoint, 2026-10-30 (A). The owner has not taken a position on it.

- old line

## History and documentation

- something
"""


class CounterpointTests(unittest.TestCase):
    def new_item(self, text=NOTE):
        return add(text, 'B', '- new line [[Y]]', ACTOR, '2026-11-06', "Agent's counterpoint added under Counterpoint (B).")

    def test_only_additions(self):
        after_value = self.new_item()
        self.assertEqual(check_results(NOTE, after_value), [])
        self.assertIn("updated: '2026-11-06'", after_value)
        for line_text in NOTE.splitlines():
            if not line_text.startswith('updated:'):
                self.assertIn(line_text, after_value.splitlines())
        bag = after_value.split('## Counterpoint')[1].split('## History')[0]
        self.assertIn("- old line\n\nAgent's counterpoint, 2026-11-06 (B).", bag)
        self.assertIn('- new line [[Y]]\n\n', bag)

    def test_long_line_is_not_wrapped(self):
        after_value = self.new_item()
        self.assertEqual(after_value.count('evidence: A very long justification that yaml.safe_dump with width 110 would wrap if the metadata were dumped again in full.'), 2)
        self.assertIn('evidence: A very long justification', after_value.split('endorsement:')[0].split("- date: '2026-11-06'")[1])

    def test_rejects_rewrite(self):
        after_value = self.new_item().replace("> The owner's words.", "> The owner's words, nicer.")
        self.assertTrue(any('changed' in f for f in check_results(NOTE, after_value)))

    def test_rejects_reformatted_metadata(self):
        import yaml
        from pdf_publish import note_bytes
        from pdf_contract import load_note
        import tempfile, pathlib
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td) / 'n.md'; p.write_text(NOTE, encoding='utf-8')
            d, body = load_note(p)
        # a note read and written again keeps its front matter; a full dump of the same data reflows it
        self.assertEqual(note_bytes(d, body).decode('utf-8'), NOTE)
        after_value = note_bytes(dict(d), body).decode('utf-8')
        self.assertTrue(check_results(NOTE, after_value))

    def test_rejects_addition_outside_counterpoint(self):
        after_value = self.new_item().replace('- something\n', '- something\n- smuggled\n')
        self.assertTrue(any('outside Counterpoint' in f for f in check_results(NOTE, after_value)))

    def test_only_owner_notes(self):
        with self.assertRaises(ValueError):
            self.new_item(NOTE.replace('origin: own', 'origin: agent').replace('endorsement: provisional\n', ''))

    def test_creates_counterpoint(self):
        without_items = NOTE.split('## Counterpoint')[0] + NOTE.split('- old line\n\n')[1]
        after_value = self.new_item(without_items)
        self.assertEqual(check_results(without_items, after_value), [])
        self.assertTrue(after_value.rstrip().endswith('- new line [[Y]]'))


if __name__ == '__main__':
    unittest.main()
