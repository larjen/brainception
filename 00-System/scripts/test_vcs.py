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


class FirstCommit(unittest.TestCase):
    """--stage-setup: a bank cloned from the brain's repository gets every file setup touched into its first commit."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        git(self.root, 'init', '-q')
        # the brain as it is cloned: system files that Git already tracks
        for name in ('AGENTS.md', '00-System/scripts/a.py', '00-System/templates/Template – claim.md', '00-System/templates/Template – source.md'):
            write(self.root, name, 'brain\n')
        git(self.root, 'add', '-A'); git(self.root, 'commit', '-q', '-m', 'the brain')

    def tearDown(self):
        self.tmp.cleanup()

    def set_up(self):
        write(self.root, vcs.SETTINGS, '{}\n')                      # new
        write(self.root, '13-People/The owner.md', 'x\n')           # new, in a new folder
        write(self.root, 'AGENTS.md', 'rendered\n')                 # changed
        for f in sorted((self.root / '00-System/templates').iterdir()):  # the set of another locale moved to its subfolder
            write(self.root, '00-System/templates/en/' + f.name, f.read_text(encoding='utf-8')); f.unlink()

    def test_new_changed_and_moved_files_are_all_staged(self):
        self.assertIn('not set up', vcs.stage_setup(self.root)['error'])
        self.set_up()
        r = vcs.stage_setup(self.root)
        self.assertEqual((r['new'], r['changed'], r['deleted'], r['left_unstaged']), (4, 1, 2, []))
        git(self.root, 'commit', '-q', '-m', 'set up')
        self.assertEqual(vcs.output(self.root, 'status', '--porcelain'), '')

    def test_it_refuses_after_the_first_commit_and_outside_a_repository(self):
        self.set_up()
        vcs.stage_setup(self.root); git(self.root, 'commit', '-q', '-m', 'set up')
        write(self.root, 'AGENTS.md', 'another agent is working here\n')
        r = vcs.stage_setup(self.root)
        self.assertIn('first commit is already made', r['error'])
        self.assertEqual(vcs.output(self.root, 'diff', '--cached', '--name-only'), '')  # nothing was staged
        with tempfile.TemporaryDirectory() as other:
            self.assertIn('not a Git repository', vcs.stage_setup(Path(other))['error'])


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
