#!/usr/bin/env python3
"""Git as an option: vcs.py says whether a bank is a repository, and the scripts that used Git fall back
without it: the scoped searches read the notes themselves, validation checks the whole bank, and empty-trash moves
files to the trash folder instead of deleting what no history could give back."""
import datetime, json, subprocess, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bank_schema
import vcs
import scope_check
import validate
import empty_trash
from bank_schema import term

NAMES = bank_schema.names()


def write(root, rel, text):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding='utf-8')
    return p


def git(root, *args):
    subprocess.run(['git', '-C', str(root), '-c', 'user.name=T', '-c', 'user.email=t@example.org', *args],
                   check=True, capture_output=True)


class Repository(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_folder_without_git_is_no_repository(self):
        self.assertFalse(vcs.repository(self.root))
        self.assertFalse(vcs.has_commit(self.root))

    def test_a_repository_and_its_first_commit(self):
        git(self.root, 'init', '-q')
        self.assertTrue(vcs.repository(self.root))
        self.assertFalse(vcs.has_commit(self.root))
        write(self.root, 'a.md', 'x'); git(self.root, 'add', 'a.md'); git(self.root, 'commit', '-q', '-m', 'x')
        self.assertTrue(vcs.has_commit(self.root))

    def test_a_bank_inside_another_repository_is_not_one_itself(self):
        git(self.root, 'init', '-q')
        bank = self.root / 'bank'; bank.mkdir()
        self.assertFalse(vcs.repository(bank))

    def test_without_the_git_command_nothing_fails(self):
        original = vcs.installed
        vcs.installed = lambda: False
        try:
            git(self.root, 'init', '-q')
            self.assertIsNone(vcs.run(self.root, 'status'))
            self.assertFalse(vcs.repository(self.root))
        finally:
            vcs.installed = original


class ScopedSearchWithoutGit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        write(self.root, 'A/One.md', "---\nid: person-one\n---\nSee [[Gone]].\n")
        write(self.root, 'A/Two.md', "---\nid: 'person-one'\n---\nText.\n")
        write(self.root, 'A/Three.md', '---\nid: person-three\nnested:\n  id: person-one\n---\n')
        write(self.root, '.archive/Hidden.md', '---\nid: person-one\n---\n[[Gone]]\n')

    def tearDown(self):
        self.tmp.cleanup()

    def test_ids_and_referrers_are_found_by_reading_the_notes(self):
        self.assertEqual(scope_check.ids_with(self.root, ['person-one']), {'person-one': {'A/One.md', 'A/Two.md'}})
        self.assertEqual(scope_check.referrers(self.root, ['Gone.md']), {'A/One.md'})

    def test_validation_checks_the_whole_bank(self):
        notes, pdfs, reason = validate.scope_with_reason(self.root)
        self.assertIsNone(notes)
        self.assertIn('not under Git', reason)


class TrashWithoutGit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.log = NAMES.folder('conversations') + '/Old batch – Agent 2026-11-01.md'
        write(self.root, self.log, '---\ntype: conversation\ncreated: 2026-11-01\n---\nx\n')

    def tearDown(self):
        self.tmp.cleanup()

    def test_files_are_moved_to_the_trash_folder_and_registered(self):
        plan = empty_trash.delete_value(self.root, [self.log], 'yes', '[[Log]]', '2026-12-15')
        trash = term('.archive/trash') + '/2026-12-15'
        self.assertEqual(plan['moved_to'], trash)
        self.assertTrue((self.root / self.log).exists())  # the dry run changes nothing
        empty_trash.delete_value(self.root, [self.log], 'yes', '[[Log]]', '2026-12-15', apply=True)
        self.assertFalse((self.root / self.log).exists())
        self.assertTrue((self.root / trash / self.log).is_file())
        reg = json.loads((self.root / empty_trash.REGISTER).read_text(encoding='utf-8'))
        self.assertEqual(reg['deleted'][0]['moved_to'], trash)
        self.assertNotIn('commit_before', reg['deleted'][0])
        self.assertEqual(reg['clean_ups'][0]['moved_to'], trash)

    def test_the_first_clean_up_counts_from_the_setup(self):
        write(self.root, bank_schema.SETTINGS, json.dumps({'owner': 'person-owner', 'content_language': 'en'}))
        write(self.root, NAMES.folder('people') + '/Owner.md', "---\nid: person-owner\ncreated: '2026-12-01'\n---\n")
        self.assertFalse(empty_trash.status(self.root, datetime.date(2026, 12, 10))['overdue'])
        self.assertTrue(empty_trash.status(self.root, datetime.date(2027, 1, 15))['overdue'])


if __name__ == '__main__':
    unittest.main()
