#!/usr/bin/env python3
"""Tidy-up: history is moved without loss, the latest check stays, own notes are not touched."""
import tempfile
import unittest
from pathlib import Path
import tidy_history

NOTE = """---
id: claim-test-1
type: claim
origin: agent
sources:
- '[[Source]]'
source_check: checked
ai_history:
- date: '2026-10-29'
  action: extraction
---
# Test

The statement itself.

## Scope

Only in tests.

## Source check – 2026-10-26

Old check.

## Source search – 2026-10-25

- [[99-Archive/x.txt]]

## Merged – 2026-10-28

Old wording.

## Source check – 2026-10-30

New check.
"""
ACTOR = dict(agent='Testagent', model='unknown', log='[[Log]]')


class CleanUpTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = Path(self.td.name).resolve()
        tidy_history.ROOT = self.root
        (self.root / '11-Claims').mkdir()

    def tearDown(self):
        self.td.cleanup()

    def write(self, text, name='Test.md'):
        p = self.root / '11-Claims' / name
        p.write_text(text, encoding='utf-8')
        return p

    def test_moves_history_and_keeps_latest_control(self):
        p = self.write(NOTE)
        before = p.read_text(encoding='utf-8')
        row = tidy_history.run([p], apply=True, date='2026-11-05', actor=ACTOR)[0]
        self.assertEqual(row['status'], 'moved')
        after = p.read_text(encoding='utf-8')
        self.assertIn('The statement itself.', after)
        self.assertIn('## Scope', after)
        self.assertIn('New check.', after)
        self.assertNotIn('Old check.', after)
        self.assertNotIn('## Source search – 2026-10-25', after)
        self.assertIn('history: .history/notes/claim-test-1.md', after)
        self.assertNotIn('.history/notes/claim-test-1.md>)', after)  # no dead link in the body text
        hist = (self.root / '.history/notes/claim-test-1.md').read_text(encoding='utf-8')
        for moved in ['## Source check – 2026-10-26\n\nOld check.\n', '## Source search – 2026-10-25\n\n- [[99-Archive/x.txt]]\n',
                      '## Merged – 2026-10-28\n\nOld wording.\n']:
            self.assertIn(moved, hist)
            self.assertIn(moved, before)
        # Frontmatter is unchanged except for the inserted line.
        self.assertEqual(after.split('\n---\n', 1)[0].replace('history: .history/notes/claim-test-1.md\n', ''),
                         before.split('\n---\n', 1)[0])

    def test_second_run_is_noop(self):
        p = self.write(NOTE)
        tidy_history.run([p], apply=True, date='2026-11-05', actor=ACTOR)
        once = p.read_bytes()
        row = tidy_history.run([p], apply=True, date='2026-11-06', actor=ACTOR)[0]
        self.assertEqual(row['status'], 'unchanged')
        self.assertEqual(p.read_bytes(), once)

    def test_own_and_endorsed_notes_are_untouched(self):
        for extra in ['origin: own', 'endorsement: confirmed']:
            with self.subTest(extra=extra):
                text = NOTE.replace('origin: agent', extra if extra.startswith('origin') else 'origin: agent\n' + extra)
                p = self.write(text, 'Own.md')
                row = tidy_history.run([p], apply=True, date='2026-11-05', actor=ACTOR)[0]
                self.assertEqual(row['status'], 'unchanged')
                self.assertEqual(p.read_text(encoding='utf-8'), text)

    def test_note_without_history_is_untouched(self):
        text = NOTE.split('## Source check – 2026-10-26')[0] + '## Source check – 2026-10-30\n\nNew check.\n'
        p = self.write(text)
        self.assertEqual(tidy_history.run([p])[0]['status'], 'unchanged')

class BodyTextTests(unittest.TestCase):
    def test_trace_and_lists_drop_dead_link_content_stays(self):
        import tidy_history
        raw = ("---\nid: source-x\ntype: source\nhistory: .history/notes/source-x.md\n---\n# X\n\nSummary.\n\n"
               "## Extracted claims\n\n- [[A]]\n\n## Source check – 2026-10-27\n\nHolds.\n\n## Source search – 2026-10-25\n\n- [[trace.txt]]\n\n"
               "## History and documentation\n\n[Earlier](<../../.history/notes/source-x.md>)\n").encode()
        meta, p = tidy_history.plan_body(raw, '10-Sources')
        self.assertEqual(p['body'], '# X\n\nSummary.\n\n## Source check – 2026-10-27\n\nHolds.\n')
        self.assertEqual([m.split('\n')[0] for m in p['moved']], ['## Extracted claims', '## Source search – 2026-10-25'])
        self.assertEqual(len(p['dropped']), 1)

    def test_history_link_to_visible_file_stays(self):
        import tidy_history
        raw = "---\nid: s\ntype: source\n---\n# X\n\n## History and documentation\n\n[Earlier source note](<Historical-notes/K/Source note.md>)\n".encode()
        self.assertIsNone(tidy_history.plan_body(raw, '10-Sources')[1])

    def test_own_notes_are_untouched(self):
        import tidy_history
        raw = "---\nid: o\ntype: opinion\norigin: own\n---\n# O\n\n## Source search – 2026-10-25\n\n- x\n".encode()
        self.assertIsNone(tidy_history.plan_body(raw, '15-Opinions')[1])


class CheckTests(unittest.TestCase):
    def test_source_check_out_of_statement(self):
        import tidy_history
        raw = "---\nid: c\ntype: claim\n---\n# C\n\nStatement.\n\n## Source check – 2026-10-29\n\nHolds.\n\n## Connections\n\n- x\n".encode()
        meta, p = tidy_history.plan_check(raw, '11-Claims')
        self.assertEqual(p['body'], '# C\n\nStatement.\n\n## Connections\n\n- x\n')
        self.assertEqual(p['moved'], '## Source check – 2026-10-29\n\nHolds.\n\n')

    def test_triage_becomes_body_text(self):
        import tidy_history
        raw = ("---\nid: t\ntype: tension\n---\n# T\n\n[[Start]] › [[E]] · **Tension**\n\nGeneric text.\n\n"
               "## Triage – 2026-10-27\n\nReal disagreement: A against B.\n").encode()
        meta, p = tidy_history.plan_check(raw, '12-Tensions')
        self.assertEqual(p['body'], '# T\n\nReal disagreement: A against B.\n')
        self.assertIn('## Earlier body text\n\nGeneric text.', p['moved'])
        self.assertNotIn('[[Start]]', p['moved'])

    def test_own_notes_are_untouched(self):
        import tidy_history
        raw = "---\nid: o\ntype: opinion\norigin: own\n---\n# O\n\n## Source check\n\nx\n".encode()
        self.assertIsNone(tidy_history.plan_check(raw, '15-Opinions')[1])

    def test_documentation_reads_evidence_file_not_history(self):
        # The text of a source check backs check_depth: it lies in the note's evidence file, and history alone is no evidence.
        import tempfile, depth_levels
        with tempfile.TemporaryDirectory() as td:
            check = '## Source check – 2026-10-29\n\n»five words or more stand here«, page 3.\n'
            e = Path(td) / '.evidence/c.md'; e.parent.mkdir(parents=True); e.write_text('> Evidence.\n\n' + check, encoding='utf-8')
            h = Path(td) / '.history/notes/c.md'; h.parent.mkdir(parents=True); h.write_text('# Moved\n\n' + check, encoding='utf-8')
            d = {'evidence_file': '.evidence/c.md', 'history': '.history/notes/c.md', 'text_citations': None}
            doc = depth_levels.documentation(td, d, '# C\n')
            self.assertTrue(depth_levels.has_location(d, doc))
            self.assertEqual(len(depth_levels.source_check_sections(doc)), 1)
            only_history = {'history': '.history/notes/c.md', 'text_citations': None}
            self.assertFalse(depth_levels.has_location(only_history, depth_levels.documentation(td, only_history, '# C\n')))

    def test_check_goes_to_the_evidence_file_and_the_note_names_it(self):
        import tempfile, tidy_history, traces
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve(); (root / '11-Claims').mkdir()
            note = root / '11-Claims/C.md'
            note.write_text("---\nid: c\ntype: claim\nai_history: []\n---\n# C\n\nStatement.\n", encoding='utf-8')
            actor = dict(agent='A', model='M', log='[[Log]]')
            new, rel = traces.add_evidence(note, '## Source check – 2026-10-29\n\nHolds, page 3.\n', '2026-10-29', actor, root=root)
            self.assertEqual(rel, '.evidence/c.md')
            self.assertIn('evidence_file: .evidence/c.md\nai_history:', note.read_text(encoding='utf-8'))
            text = (root / rel).read_text(encoding='utf-8')
            self.assertIn('evidence_of: c\n', text); self.assertIn('## Source check – 2026-10-29\n\nHolds, page 3.\n', text)
            traces.add_evidence(note, '## Source check – 2026-11-02\n\nHolds again.\n', '2026-11-02', actor, root=root)
            text = (root / rel).read_text(encoding='utf-8')
            self.assertEqual(text.count('## Source check'), 2); self.assertEqual(note.read_text(encoding='utf-8').count('evidence_file:'), 1)
            self.assertFalse((root / '.history').exists())
            self.assertEqual(tidy_history.plan_check(b"---\nid: c\ntype: claim\n---\n# C\n\n## Source check\n\nx\n", '11-Claims')[1]['place'], 'evidence')
            self.assertEqual(tidy_history.plan_check(b"---\nid: t\ntype: tension\n---\n# T\n\nOld.\n\n## Triage\n\nNew.\n", '12-Tensions')[1]['place'], 'history')


if __name__ == '__main__':
    unittest.main()
