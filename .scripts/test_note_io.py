#!/usr/bin/env python3
"""Tests for the shared note writer: a note that is read and written keeps the fields that were not changed."""
import contextlib, io, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import yaml
import note_io

NOTE = """---
id: claim-x
type: claim
created: '2026-10-30'
updated: '2026-10-31'
topics:
- '[[Topic]]'
materials:
- kind: original-file
  path: 10-Sources/X/Source-material/x.pdf
  provenance: {received: '2026-10-30', note: a flow mapping the dump would write as a block}
- kind: transcript
  path: 10-Sources/X/Source-material/x.txt
ai_history:
- date: '2026-10-30'
  action: extraction
  evidence: A very long reason that a dump with width 110 would wrap onto a second line if the whole front matter were written again.
  scope:
  - a
endorsement: provisional
---
# X

Body text.
"""


def changed(before, after):
    """The front matter lines that differ between two notes."""
    a, b = before.split('---', 2)[1].split('\n'), after.split('---', 2)[1].split('\n')
    return sorted(set(a) ^ set(b))


class FieldByField(unittest.TestCase):
    def setUp(self):
        note_io.fallbacks.clear()

    def test_round_trip_is_identical_and_a_full_dump_is_not(self):
        d, body = note_io.split_note(NOTE)
        self.assertEqual(note_io.note_bytes(d, body).decode('utf-8'), NOTE)
        self.assertNotEqual(note_io.note_bytes(dict(d), body).decode('utf-8'), NOTE)  # a plain dict is dumped in full
        m, b = note_io.load(NOTE)
        self.assertEqual(note_io.dump(m, b).decode('utf-8'), NOTE)
        self.assertEqual(note_io.fallbacks, [])

    def test_only_changed_fields_change(self):
        d, body = note_io.split_note(NOTE)
        d['updated'] = '2026-12-05'
        d['read_depth'] = 'full'  # a new field comes where the tool put it: last
        d['ai_history'] = list(d['ai_history']) + [dict(date='2026-12-05', action='source-check', scope=['b'])]
        d['materials'][1]['sha256'] = 'abc'  # one entry of a list changes; the other keeps its lines
        out = note_io.note_bytes(d, body).decode('utf-8')
        self.assertEqual(changed(NOTE, out), sorted([
            "updated: '2026-10-31'", "updated: '2026-12-05'", 'read_depth: full', '  sha256: abc',
            "- date: '2026-12-05'", '  action: source-check', '  - b']))
        self.assertIn('provenance: {received:', out)  # the untouched entry is not reflowed
        self.assertIn('if the whole front matter were written again.\n', out)  # nor the old history entry
        self.assertTrue(out.rstrip().endswith('Body text.'))
        got = yaml.safe_load(out.split('---', 2)[1])
        self.assertTrue(note_io.same(got, dict(d)))
        self.assertEqual(list(got)[-1], 'read_depth')
        self.assertEqual(note_io.fallbacks, [])

    def test_removed_field_and_removed_entry(self):
        d, body = note_io.split_note(NOTE)
        del d['endorsement']
        d['materials'] = d['materials'][1:]
        out = note_io.note_bytes(d, body).decode('utf-8')
        self.assertEqual(changed(NOTE, out), sorted([
            'endorsement: provisional', '- kind: original-file', '  path: 10-Sources/X/Source-material/x.pdf',
            "  provenance: {received: '2026-10-30', note: a flow mapping the dump would write as a block}"]))

    def test_types_and_order_count(self):
        self.assertFalse(note_io.same(1, True))
        self.assertFalse(note_io.same({'a': 1, 'b': 2}, {'b': 2, 'a': 1}))
        self.assertTrue(note_io.same(note_io.Front({'a': [1]}), {'a': [1]}))
        d, body = note_io.split_note(NOTE)
        d['topics'] = ['[[Topic]]']  # the same value set again is not a change
        self.assertEqual(note_io.note_bytes(d, body).decode('utf-8'), NOTE)

    def test_unsafe_front_matter_is_dumped_in_full_and_said(self):
        odd = NOTE.replace('id: claim-x\n', '# a comment before the first field\nid: claim-x\n')
        d, body = note_io.split_note(odd)
        d['updated'] = '2026-12-05'
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            out = note_io.note_bytes(d, body).decode('utf-8')
        self.assertEqual(out, note_io.note_bytes(dict(d), body).decode('utf-8'))
        self.assertEqual(len(note_io.fallbacks), 1)
        self.assertIn('written in full', err.getvalue())
        self.assertEqual(len(note_io.take_fallbacks()), 1)  # a tool takes the reasons for its JSON result
        self.assertEqual((note_io.fallbacks, note_io.take_fallbacks()), ([], []))

    def test_front_can_be_dumped_by_yaml(self):
        d, _ = note_io.split_note(NOTE)
        self.assertTrue(yaml.safe_dump(d).startswith('ai_history:'))
        self.assertIn('claim-x', yaml.dump(d, Dumper=getattr(yaml, 'CSafeDumper', yaml.SafeDumper)))


if __name__ == '__main__':
    unittest.main()
