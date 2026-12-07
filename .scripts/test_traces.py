#!/usr/bin/env python3
"""Traces: logs land in the right place, the actor points to the log, and history is written unchanged."""
import json
import tempfile
import unittest
from pathlib import Path
import yaml
import bank_schema
import traces
from bank_schema import term
from source_paths import resolve_link

NAMES = bank_schema.names()
CONVERSATION, BATCH = term('conversation'), term('batch')
CONVERSATIONS = NAMES.folder('conversations')
CLAIMS = NAMES.folder('claims')
OWN = NAMES.field('origin', 'own')
UNKNOWN = NAMES.field('marker', 'unknown')

NOTE = """---
id: claim-x
type: claim
origin: agent
ai_history:
- date: '2026-10-29'
---
# X

New wording.
"""


class TraceTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = Path(self.td.name).resolve()

    def tearDown(self):
        self.td.cleanup()

    def log(self, category_name):
        return traces.new_log(category_name, 'Test of ' + category_name, '2026-11-05', 'Testagent', UNKNOWN, UNKNOWN, 'Not stated.',
                            owner_words='"verbatim"', root=self.root)

    def test_invalid_domain_rejected_before_writing(self):
        # An unknown domain is rejected before the log is written.
        with self.assertRaises(ValueError):
            traces.new_log(CONVERSATION, 'X', '2026-11-11', 'Test', UNKNOWN, UNKNOWN, 'Not stated.', domains=['system'], root=self.root)
        self.assertFalse((self.root / CONVERSATIONS).exists())

    def test_title_with_file_name_characters_is_refused(self):
        # the title becomes the file name, so a colon or a question mark is caught before the log is written.
        for title in ('The source queue: transformation', 'What is strategy?'):
            with self.assertRaisesRegex(ValueError, 'must not contain'):
                traces.new_log(CONVERSATION, title, '2026-11-11', 'Test', UNKNOWN, UNKNOWN, 'Not stated.', root=self.root)
        self.assertFalse((self.root / CONVERSATIONS).exists())
        rel, _ = traces.new_log(CONVERSATION, 'The source queue - transformation', '2026-11-11', 'Test', UNKNOWN, UNKNOWN, 'Not stated.', root=self.root)
        self.assertTrue((self.root / rel).is_file())

    def test_log_can_get_its_domains_afterwards(self):
        # the setup log is written before the bank has a domain; the first domain is set with the tool, not by hand.
        rel, _ = traces.new_log(CONVERSATION, 'Setup', '2026-11-11', 'Test', UNKNOWN, UNKNOWN, 'Not stated.', root=self.root)
        before = (self.root / rel).read_text(encoding='utf-8')
        with self.assertRaises(ValueError):
            traces.set_domains(rel, ['does-not-exist'], '2026-11-12', root=self.root)
        self.assertEqual((self.root / rel).read_text(encoding='utf-8'), before)
        if not traces.valid_domains(self.root):  # a new bank has no domain yet
            (self.root / '00-System').mkdir(exist_ok=True)
            (self.root / '00-System/types.json').write_text(json.dumps({'domains': ['test-domain']}), encoding='utf-8')
        valid = sorted(traces.valid_domains(self.root))[:1]
        traces.set_domains(rel, valid, '2026-11-12', root=self.root)
        d = yaml.safe_load((self.root / rel).read_text(encoding='utf-8').split('---')[1])
        self.assertEqual((d['domains'], d['updated']), (valid, '2026-11-12'))
        self.assertEqual((self.root / rel).read_text(encoding='utf-8').split('---', 2)[2], before.split('---', 2)[2])

    def test_position_can_get_history(self):
        # type position is a job position, not a stance, and may get history.
        note = self.root / NAMES.folder('career') / 'Position.md'; note.parent.mkdir(parents=True)
        note.write_text(NOTE.replace('type: claim', 'type: position').replace('claim-x', 'position-x'), encoding='utf-8')
        actor = self.log(CONVERSATION)[1]
        traces.add_history(note, 'Old wording.\n', '2026-11-11', actor, root=self.root, check_removed=True)
        is_own = self.root / NAMES.folder('career') / 'Own.md'
        is_own.write_text(NOTE.replace('origin: agent', 'origin: ' + OWN).replace('claim-x', 'own-x'), encoding='utf-8')
        with self.assertRaises(ValueError):
            traces.add_history(is_own, 'Old wording.\n', '2026-11-11', actor, root=self.root)

    def test_places_and_actor_link_resolve(self):
        for category_name, folder in [(CONVERSATION, CONVERSATIONS), (BATCH, term('.archive/history/conversations'))]:
            with self.subTest(category_name=category_name):
                rel, actor = self.log(category_name)
                self.assertEqual(rel.parent.as_posix(), folder)
                meta = yaml.safe_load((self.root / rel).read_text(encoding='utf-8').split('---', 2)[1])
                self.assertEqual(meta['type'], 'conversation')
                target = actor['log'][2:-2]
                found = resolve_link(self.root, target, self.root / CLAIMS / 'x.md',
                                     {(rel.name).casefold(): [self.root / rel]} if category_name == CONVERSATION else None)
                self.assertEqual(found, self.root / rel)
                with self.assertRaises(FileExistsError):
                    self.log(category_name)

    def test_append_keeps_existing_text(self):
        rel, _ = self.log(CONVERSATION)
        before = (self.root / rel).read_text(encoding='utf-8')
        traces.append(rel, 'Source 1', 'Read.', root=self.root)
        after = (self.root / rel).read_text(encoding='utf-8')
        self.assertTrue(after.startswith(before.rstrip('\n')))
        self.assertTrue(after.endswith('## Source 1\n\nRead.\n'))

    def test_history_requires_removed_text_and_protects_own_notes(self):
        (self.root / CLAIMS).mkdir()
        note = self.root / CLAIMS / 'X.md'
        note.write_text(NOTE, encoding='utf-8')
        _, actor = self.log(BATCH)
        with self.assertRaises(ValueError):
            traces.add_history(note, 'New wording.', '2026-11-05', actor, root=self.root, check_removed=True)
        new, rel = traces.add_history(note, '## Earlier\n\nOld wording.\n', '2026-11-05', actor, root=self.root, check_removed=True)
        self.assertIn('history: ' + term('.archive/history/notes/') + 'claim-x.md', new)
        self.assertIn('Old wording.', (self.root / rel).read_text(encoding='utf-8'))
        self.assertNotIn('Old wording.', note.read_text(encoding='utf-8'))
        own = self.root / CLAIMS / 'Own.md'
        own.write_text(NOTE.replace('origin: agent', 'origin: ' + OWN), encoding='utf-8')
        with self.assertRaises(ValueError):
            traces.add_history(own, 'x', '2026-11-05', actor, root=self.root)
        self.assertEqual(own.read_text(encoding='utf-8'), NOTE.replace('origin: agent', 'origin: ' + OWN))


if __name__ == '__main__':
    unittest.main()
