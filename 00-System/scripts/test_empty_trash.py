#!/usr/bin/env python3
"""Empty the trash: protection, deletion with a register and monthly status."""
import datetime, json, tempfile, unittest
from pathlib import Path
import empty_trash as t

TODAY = datetime.date(2026, 12, 15)


def write_plan(root, rel, text_value):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text_value, encoding='utf-8')
    return p


class EmptyTrash(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.root = Path(self.tmp.name)
        write_plan(r, '03-Bank/Purpose.md', '---\nid: f\n---\n# Purpose\n')
        write_plan(r, '03-Bank/Plan 9 – something.md', '---\nid: p\ncreated: 2026-11-01\n---\n**Status:** completed.\n')
        write_plan(r, '03-Bank/Improvements.md', '# Improvements\n')
        write_plan(r, '34-Conversations/Old batch – Agent 2026-11-01.md', '---\ntype: conversation\ncreated: 2026-11-01\n---\nx\n')
        write_plan(r, '34-Conversations/Owner decision – Agent 2026-11-01.md', '---\ntype: conversation\ncreated: 2026-11-01\n---\nx\n')
        write_plan(r, '34-Conversations/New log – Agent 2026-12-10.md', '---\ntype: conversation\ncreated: 2026-12-10\n---\nx\n')
        write_plan(r, '15-Opinions/My opinion.md', "---\nid: h\norigin: own\nai_history:\n- log: '[[Owner decision – Agent 2026-11-01]]'\n---\nText.\n")
        write_plan(r, '11-Claims/Statement.md', '---\nid: claim-u\nhistory: .archive/history/notes/claim-u.md\n---\nText.\n')
        write_plan(r, '.archive/history/notes/claim-u.md', '---\nid: claim-u-history\nupdated: 2026-11-05\nsnapshot_of: claim-u\nnote_path: 11-Claims/Statement.md\n---\nold\n')
        write_plan(r, '03-Bank/curation/used.json', '{}')
        write_plan(r, '03-Bank/curation/unused.json', '{}')
        write_plan(r, '00-System/scripts/something.py', "REG='03-Bank/curation/used.json'\n")
        write_plan(r, '.claude/skills/x/SKILL.md', '# x\n')
        write_plan(r, '99-Archive/Old topics/Money.md', '---\nid: topic-money\n---\n')
        write_plan(r, '11-Claims/Debt.md', "---\nid: claim-g\ntopics:\n- '[[Money]]'\n---\nText.\n")

    def tearDown(self):
        self.tmp.cleanup()

    def path_list(self, category):
        return [x['path'] for x in t.queue_candidates(self.root, 30, TODAY)['categories'][category]]

    def test_protection_and_age(self):
        k = t.queue_candidates(self.root, 30, TODAY)
        logs = [x['path'] for x in k['categories'][t.term('conversation-log')]]
        self.assertEqual(logs, ['34-Conversations/Old batch – Agent 2026-11-01.md'])  # new log is too young
        reasons = {x['path']: x['protected_because'] for x in k['protected_items']}
        self.assertEqual(reasons['34-Conversations/Owner decision – Agent 2026-11-01.md'], ['owned_by_owner'])
        self.assertIn(t.term('core'), reasons['03-Bank/Purpose.md'])
        self.assertEqual(reasons['03-Bank/curation/used.json'], ['script'])
        self.assertEqual(reasons['99-Archive/Old topics'], ['relation'])
        self.assertIn('03-Bank/curation/unused.json', self.path_list(t.term('unused-register')))
        self.assertIn('03-Bank/Plan 9 – something.md', self.path_list(t.term('plan-and-proposal')))
        self.assertEqual(self.path_list(t.term('note-history')), [])  # documentation for the source check
        self.assertEqual(reasons['.archive/history/notes/claim-u.md'], [t.term('documentation')])

    def test_paths_looked_up_with_term_are_protected(self):
        # The path itself is only in the locale file; a file and a folder must both count as used.
        file, folder = t.term('03-Bank/curation/duplicate-rulings.json'), t.term('.archive/history/curation')
        write_plan(self.root, file, '{}')
        write_plan(self.root, folder + '/review.json', '{}')
        before = t.script_text(self.root)
        self.assertFalse(t.protection(self.root, file, set(), before) or t.protection(self.root, folder + '/review.json', set(), before))
        write_plan(self.root, '00-System/scripts/reader.py', "A = term('03-Bank/curation/duplicate-rulings.json')\nB = term('.archive/history/curation')\n")
        after = t.script_text(self.root)
        self.assertIn('script', t.protection(self.root, file, set(), after))
        self.assertIn('script', t.protection(self.root, folder + '/review.json', set(), after))

    def test_delete_rejects_protected_and_requires_yes(self):
        with self.assertRaises(SystemExit):
            t.delete_value(self.root, ['34-Conversations/Owner decision – Agent 2026-11-01.md'], 'yes', '[[Log]]', '2026-12-15', True)
        with self.assertRaises(SystemExit):
            t.delete_value(self.root, ['11-Claims/Statement.md'], 'yes', '[[Log]]', '2026-12-15', True)  # subject note
        with self.assertRaises(SystemExit):
            t.delete_value(self.root, ['03-Bank/Plan 9 – something.md'], '', '[[Log]]', '2026-12-15', True)
        self.assertTrue((self.root / '34-Conversations/Owner decision – Agent 2026-11-01.md').exists())

    def test_a_folder_is_protected_by_a_file_the_owner_links_to(self):
        # The owner's note links to one original in an archive folder; the whole folder is then not clutter.
        write_plan(self.root, '99-Archive/Originals/a/own-words-1.txt', 'owner text\n')
        write_plan(self.root, '99-Archive/Originals/a/other.txt', 'x\n')
        write_plan(self.root, '30-Own-words/My words.md', '---\nid: o\ntype: own_words\norigin: own\n---\n[[99-Archive/Originals/a/own-words-1.txt|own-words-1]]\n')
        k = t.queue_candidates(self.root, 30, TODAY)
        reasons = {x['path']: x['protected_because'] for x in k['protected_items']}
        self.assertEqual(reasons['99-Archive/Originals'], ['owned_by_owner'])
        with self.assertRaises(SystemExit):
            t.delete_value(self.root, ['99-Archive/Originals'], 'yes', '[[Log]]', '2026-12-15', True)
        self.assertTrue((self.root / '99-Archive/Originals/a/other.txt').exists())

    def test_archived_notes_outside_the_folder_protect_it(self):
        # only archived notes point to the old topics; the validator checks them, so the folder is kept.
        write_plan(self.root, '99-Archive/Older topics/Sleep.md', "---\nid: topic-sleep\nrelated:\n- '[[Rest]]'\n---\n")
        write_plan(self.root, '99-Archive/Older topics/Rest.md', '---\nid: topic-rest\n---\n')
        self.assertIn('99-Archive/Older topics', self.path_list(t.term('archive-folder')))  # its own notes pointing to each other do not keep it
        write_plan(self.root, '99-Archive/Sources without original/Article.md', "---\nid: source-a\ntopics:\n- '[[Sleep]]'\nai_history:\n- log: '[[Rest]]'\n---\n")
        k = t.queue_candidates(self.root, 30, TODAY)
        reasons = {x['path']: x['protected_because'] for x in k['protected_items']}
        self.assertEqual(reasons['99-Archive/Older topics'], ['relation'])
        self.assertIn('99-Archive/Sources without original', [x['path'] for x in k['categories'][t.term('archive-folder')]])
        with self.assertRaises(SystemExit) as e:
            t.delete_value(self.root, ['99-Archive/Older topics'], 'yes', '[[Log]]', '2026-12-15', True)
        self.assertIn('relation', str(e.exception))
        self.assertTrue((self.root / '99-Archive/Older topics/Sleep.md').exists())

    def test_system_note_without_status_line_is_core(self):
        # a current system note is not a plan; only a note that states its own status is a candidate.
        write_plan(self.root, '03-Bank/Import status.md', '---\nid: s\ncreated: 2026-10-01\n---\n# Import status\n\nNumbers and tables.\n')
        k = t.queue_candidates(self.root, 30, TODAY)
        reasons = {x['path']: x['protected_because'] for x in k['protected_items']}
        self.assertEqual(reasons['03-Bank/Import status.md'], [t.term('core')])
        self.assertEqual(self.path_list(t.term('plan-and-proposal')), ['03-Bank/Plan 9 – something.md'])
        with self.assertRaises(SystemExit) as e:
            t.delete_value(self.root, ['03-Bank/Import status.md'], 'yes', '[[Log]]', '2026-12-15', True)
        self.assertIn(t.term('core'), str(e.exception))
        self.assertTrue((self.root / '03-Bank/Import status.md').exists())

    def test_nothing_in_the_program_folder_is_a_candidate(self):
        # 00-System/ is the program: a rule note is core, and even a page there that states a status is never offered
        # or deleted. Plans are the bank's own and lie in 03-Bank/.
        write_plan(self.root, '00-System/Ontology.md', '---\nid: o\ncreated: 2026-10-01\n---\n# Ontology\n')
        write_plan(self.root, '00-System/Old plan.md', '---\nid: g\ncreated: 2026-10-01\n---\n**Status:** completed.\n')
        k = t.queue_candidates(self.root, 30, TODAY)
        offered = [x['path'] for v in k.values() if isinstance(v, list) for x in v if isinstance(x, dict)]
        self.assertEqual([x for x in offered if x.startswith('00-System/')], [])
        self.assertEqual(t.protection(self.root, '00-System/Ontology.md', set(), ''), [t.term('core')])
        for rel in ('00-System/Old plan.md', '00-System/Ontology.md'):
            with self.assertRaises(SystemExit) as e:
                t.delete_value(self.root, [rel], 'yes', '[[Log]]', '2026-12-15', True)
            self.assertIn('outside the clean-up areas', str(e.exception))
            self.assertTrue((self.root / rel).exists())

    def test_delete_refuses_what_git_could_not_give_back(self):
        import subprocess
        git = lambda *a: subprocess.run(['git', '-c', 'user.name=T', '-c', 'user.email=t@example.org', '-C', str(self.root), *a], capture_output=True, text=True, encoding='utf-8')
        git('init', '-q'); git('add', '-A'); git('commit', '-q', '-m', 'x')
        log = '34-Conversations/Old batch – Agent 2026-11-01.md'
        (self.root / log).write_text('---\ntype: conversation\ncreated: 2026-11-01\n---\nchanged\n', encoding='utf-8')
        with self.assertRaises(SystemExit) as e:
            t.delete_value(self.root, [log], 'yes', '[[Log]]', '2026-12-15', True)
        self.assertIn('commit first', str(e.exception))
        self.assertTrue((self.root / log).exists())
        git('add', log); git('commit', '-q', '-m', 'y')
        t.delete_value(self.root, [log], 'yes', '[[Log]]', '2026-12-15', True)
        self.assertFalse((self.root / log).exists())

    def test_delete_rejects_note_history(self):
        with self.assertRaises(SystemExit):
            t.delete_value(self.root, ['.archive/history/notes/claim-u.md'], 'yes', '[[Log]]', '2026-12-15', True)
        self.assertIn('history:', (self.root / '11-Claims/Statement.md').read_text(encoding='utf-8'))

    def test_delete_records(self):
        as_list = ['34-Conversations/Old batch – Agent 2026-11-01.md', '03-Bank/curation/unused.json']
        plan = t.delete_value(self.root, as_list, 'yes, delete them', '[[Log]]', '2026-12-15')
        self.assertFalse(plan['apply'])
        self.assertTrue((self.root / as_list[0]).exists())  # dry run changes nothing
        t.delete_value(self.root, as_list, 'yes, delete them', '[[Log]]', '2026-12-15', apply=True)
        self.assertFalse(any((self.root / x).exists() for x in as_list))
        reg = json.loads((self.root / t.REGISTER).read_text(encoding='utf-8'))
        self.assertEqual(len(reg['deleted']), 2)
        self.assertEqual(reg['clean_ups'][0]['owners_yes'], 'yes, delete them')
        name_list, path_list = t.deleted(self.root)
        self.assertIn('old batch – agent 2026-11-01', name_list)
        self.assertIn(as_list[0], path_list)

    def test_status_expires_after_30_days(self):
        self.assertTrue(t.status(self.root, TODAY)['overdue'])
        t.acknowledge(self.root, 'no thanks, nothing today', '[[Log]]', '2026-12-01')
        self.assertFalse(t.status(self.root, TODAY)['overdue'])
        self.assertTrue(t.status(self.root, datetime.date(2026, 12, 31))['overdue'])

    def test_new_bank_is_not_overdue_on_day_one(self):
        # never emptied counts from the bank's first commit; without Git the age is unknown and the old answer stands.
        import subprocess
        git = lambda *a: subprocess.run(['git', '-C', str(self.root), '-c', 'user.name=T', '-c', 'user.email=t@example.org', *a], capture_output=True, check=True)
        git('init', '-q')
        self.assertFalse(t.status(self.root, TODAY)['overdue'])  # no commit yet
        (self.root / 'a.txt').write_text('x', encoding='utf-8'); git('add', 'a.txt'); git('commit', '-q', '-m', 'start')
        today = datetime.date.today()
        self.assertFalse(t.status(self.root, today)['overdue'])
        self.assertTrue(t.status(self.root, today + datetime.timedelta(days=40))['overdue'])


if __name__ == '__main__':
    unittest.main()
