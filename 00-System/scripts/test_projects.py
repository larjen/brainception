#!/usr/bin/env python3
"""projects.py: create writes the folder with a stable id and the owner's words, status updates, close carries out the three safeguards."""
import tempfile, unittest
from pathlib import Path
import yaml
import projects


def write_plan(root, rel, text_value):
    p = Path(root) / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text_value, encoding='utf-8'); return p


def meta(p):
    return yaml.safe_load(p.read_text(encoding='utf-8').split('---', 2)[1])


class ProjectTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup); self.root = Path(td.name).resolve()
        (self.root / '36-Projects').mkdir()

    def test_create_status_and_find(self):
        p = projects.create_value(self.root, 'Article on trust', 'text', ['cooking'], 'An article.', 'Outline.', owner_ref='I want to write\nabout trust.', date_text='2026-11-08')
        self.assertEqual(p.relative_to(self.root).as_posix(), '36-Projects/Article on trust/Article on trust.md')
        d = meta(p)
        self.assertEqual((d['id'], d['type'], d['kind'], d['status'], d['goal'], d['paused_at']), ('project-article-on-trust', 'project', 'text', 'active', 'An article.', 'unknown'))
        self.assertIn("## Owner's words – 2026-11-08\n\n> I want to write\n> about trust.\n", p.read_text(encoding='utf-8'))
        with self.assertRaises(SystemExit):
            projects.create_value(self.root, 'Article on trust', 'text', ['cooking'], 'x', 'y')  # already exists
        self.assertIn("## Goal\n\nThe agent's text. An article.", p.read_text(encoding='utf-8'))
        q = projects.create_value(self.root, 'Owner goal', 'text', ['cooking'], 'I want to understand calm.', 'Read.', goal_by_owner=True)
        self.assertIn("## Goal\n\nThe owner's words. I want to understand calm.", q.read_text(encoding='utf-8'))
        with self.assertRaises(SystemExit):
            projects.create_value(self.root, 'Something else', 'ingestion', ['engineering'], 'x', 'y')  # invalid kind
        projects.status(self.root, 'Article on trust', next_step_value='Second draft.', location_value='The first draft is in the folder.', st='paused', date_text='2026-11-09')
        d = meta(p)
        self.assertEqual((d['next_step'], d['paused_at'], d['status'], d['updated']), ('Second draft.', 'The first draft is in the folder.', 'paused', '2026-11-09'))
        self.assertEqual([x['title'] for x in projects.find(self.root, ['trust'])], ['Article on trust'])
        # several words are alternatives, so a synonym does not empty the search
        self.assertEqual([(x['title'], x['matched']) for x in projects.find(self.root, ['trust', 'diet'])], [('Article on trust', ['trust'])])
        self.assertEqual(projects.find(self.root, ['diet', 'exercise']), [])

    def test_close_performs_the_three_safeguards(self):
        p = projects.create_value(self.root, 'P', 'text', ['engineering'], 'Goal.', 'Next.', date_text='2026-11-08')
        write_plan(self.root, '36-Projects/P/Finished.md', "---\nid: piece-f\ntype: piece\nkind: medium\nstatus: ready\ncreated: '2026-11-08'\nupdated: '2026-11-08'\npart_of:\n- '[[P]]'\n---\n# Finished\n")
        write_plan(self.root, '36-Projects/P/Draft.md', "---\nid: piece-u\ntype: piece\nkind: medium\nstatus: draft\npart_of:\n- '[[P]]'\n---\n# Draft\n")
        write_plan(self.root, '36-Projects/P/Log.md', "---\nid: c1\ntype: conversation\npart_of:\n- '[[P]]'\n---\n# Log\n\nSee [skill](../../.claude/skills/x/SKILL.md) and [path](<../../00-System/scripts/y.py>).\n")
        write_plan(self.root, '34-Conversations/Old.md', "---\nid: c2\ntype: conversation\ndomains:\n- engineering\npart_of:\n- '[[P]]'\n---\n# Old\n")
        write_plan(self.root, '15-Opinions/H.md', "---\nid: o\ntype: opinion\norigin: own\npracticed_in:\n- '[[P]]'\n---\n# H\n")
        with self.assertRaises(SystemExit):  # safeguard 2: the brief must be settled with the owner
            projects.close_project(self.root, 'P', 'completed', 'Close it', '[[Log]]', apply=True)
        with self.assertRaises(SystemExit):  # the owner's yes is required with --apply
            projects.close_project(self.root, 'P', 'completed', log='[[Log]]', pitch_settled=True, apply=True)
        plan = projects.close_project(self.root, 'P', 'completed', date_text='2026-11-09')  # the plan without yes, log and safeguard 2
        self.assertEqual(plan['finished_pieces_to_writing'], ['33-Writing/Medium/Finished.md'])
        self.assertEqual(plan['drafts_follow_folder'], ['36-Projects/P/Draft.md'])
        self.assertEqual(plan['part_of_becomes_related'], ['34-Conversations/Old.md'])
        self.assertTrue(p.exists())  # without --apply nothing has happened
        projects.close_project(self.root, 'P', 'completed', 'Close it', '[[Log]]', pitch_settled=True, date_text='2026-11-09', apply=True)
        self.assertFalse((self.root / '36-Projects/P').exists())
        archive_dir = self.root / '99-Archive/Projects/P'
        self.assertEqual(sorted(x.name for x in archive_dir.iterdir()), ['Draft.md', 'Log.md', 'P.md'])
        d = meta(archive_dir / 'P.md')
        self.assertEqual((d['status'], d['updated']), ('completed', '2026-11-09'))
        self.assertIn("## Closed – 2026-11-09\n\nThe agent's text. The project is closed with status completed on the owner's word: »Close it«. Finished pieces have been moved to `33-Writing/`: [[Finished]].", (archive_dir / 'P.md').read_text(encoding='utf-8'))
        f = meta(self.root / '33-Writing/Medium/Finished.md')
        self.assertNotIn('part_of', f)
        g = meta(self.root / '34-Conversations/Old.md')
        self.assertEqual((g.get('part_of'), g['related']), (None, ['[[P]]']))
        self.assertEqual(meta(self.root / '15-Opinions/H.md')['practiced_in'], ['[[P]]'])  # the owner's note untouched
        self.assertIn('[skill](../../../.claude/skills/x/SKILL.md) and [path](<../../../00-System/scripts/y.py>)', (archive_dir / 'Log.md').read_text(encoding='utf-8'))  # links follow one level deeper
        with self.assertRaises(SystemExit):
            projects.status(self.root, 'P', next_step_value='x')  # archived

    def test_close_rejects_foreign_type_in_folder(self):
        projects.create_value(self.root, 'Q', 'bank', ['engineering'], 'Goal.', 'Next.')
        write_plan(self.root, '36-Projects/Q/Source.md', "---\nid: k\ntype: source\n---\n# Source\n")
        with self.assertRaises(SystemExit):
            projects.close_project(self.root, 'Q', 'abandoned', 'yes', '[[Log]]', pitch_settled=True)


    def test_material_files_follow_the_folder(self):
        # a Markdown working file in Material/ is not a note and does not block the closing.
        projects.create_value(self.root, 'M', 'bank', ['engineering'], 'Goal.', 'Next.')
        write_plan(self.root, '36-Projects/M/Material/notes.md', "# Loose notes\n")
        projects.close_project(self.root, 'M', 'abandoned', 'yes', '[[Log]]', pitch_settled=True, apply=True)
        self.assertEqual((self.root / '99-Archive/Projects/M/Material/notes.md').read_text(encoding='utf-8'), '# Loose notes\n')  # no navigation added

    def test_refused_closing_moves_nothing(self):
        # a clash on the second piece must not leave the first one moved.
        projects.create_value(self.root, 'R', 'text', ['engineering'], 'Goal.', 'Next.')
        for name in ('A', 'B'):
            write_plan(self.root, '36-Projects/R/%s.md' % name, "---\nid: piece-%s\ntype: piece\nstatus: ready\npart_of:\n- '[[R]]'\n---\n# %s\n" % (name.lower(), name))
        write_plan(self.root, '33-Writing/B.md', "---\nid: piece-b2\ntype: piece\nstatus: ready\n---\n# B\n")
        with self.assertRaises(SystemExit) as e:
            projects.close_project(self.root, 'R', 'completed', 'yes', '[[Log]]', pitch_settled=True, apply=True)
        self.assertIn('B.md', str(e.exception))
        self.assertTrue((self.root / '36-Projects/R/A.md').exists())
        self.assertFalse((self.root / '33-Writing/A.md').exists())
        self.assertEqual(meta(self.root / '36-Projects/R/R.md')['status'], 'active')

    def test_rename_moves_folder_redirects_links_and_writes_renamed(self):
        # a rename on the owner's word keeps the id, the old title as alias, and every link working.
        import json
        from unittest import mock
        p = projects.create_value(self.root, 'Old name', 'dialogue', ['engineering'], 'Goal.', 'Next.', owner_ref='I want to know more.', date_text='2026-11-08')
        write_plan(self.root, '36-Projects/Old name/Log.md', "---\nid: c1\ntype: conversation\npart_of:\n- '[[Old name]]'\n---\n# Log\n\nAbout [[Old name]].\n")
        write_plan(self.root, '36-Projects/Old name/Material/notes.md', "# Loose notes\n")
        out = write_plan(self.root, '34-Conversations/Outside.md', "---\nid: c2\ntype: conversation\nrelated:\n- '[[Old name]]'\n---\n# Outside\n\nSee [[Old name]], [[36-Projects/Old name/Old name|the project]] and [[36-Projects/Old name/Log]].\n")
        write_plan(self.root, '11-Claims/Taken.md', "---\nid: claim-o\ntype: claim\n---\n# Taken\n")
        reg = write_plan(self.root, '00-System/types.json', '{\n  "relations": ["part_of"],\n  "renamed": {\n    "36-Projects/Old name/Sketch": "36-Projects/Old name/Log",\n    "Start": "README"\n  },\n  "rule_start": {}\n}\n')
        before = {q: q.read_text(encoding='utf-8') for q in (p, out, reg)}
        with mock.patch.object(projects, 'navigation') as nav:
            for bad in ('Old name', 'Taken', 'With/slash', 'Question?'):
                with self.assertRaises(SystemExit):
                    projects.rename_project(self.root, 'Old name', bad, 'Rename it', apply=True)
            plan = projects.rename_project(self.root, 'Old name', 'New name')  # the plan changes nothing
            self.assertEqual(plan['relinked_outside_folder'], ['34-Conversations/Outside.md'])
            self.assertEqual(plan['id'], 'project-old-name')
            self.assertEqual({q: q.read_text(encoding='utf-8') for q in before}, before)
            with self.assertRaises(SystemExit):  # only on the owner's word
                projects.rename_project(self.root, 'Old name', 'New name', apply=True)
            self.assertEqual({q: q.read_text(encoding='utf-8') for q in before}, before)
            projects.rename_project(self.root, 'Old name', 'New name', 'let us rename the old project', date_text='2026-12-05', apply=True)
            self.assertTrue(nav.called)  # the navigation and the project overview follow the rename
        self.assertFalse((self.root / '36-Projects/Old name').exists())
        new = self.root / '36-Projects/New name/New name.md'
        d = meta(new); text = new.read_text(encoding='utf-8')
        self.assertEqual((d['id'], d['aliases'], d['updated']), ('project-old-name', ['Old name'], '2026-12-05'))
        self.assertIn('\n# New name\n', text)
        self.assertIn('> I want to know more.', text)  # the owner's brief is untouched
        self.assertIn("## Renamed – 2026-12-05\n\nThe agent's text. The project was called »Old name« and is now called »New name«; renamed on the owner's word: »let us rename the old project«.", text)
        log = self.root / '36-Projects/New name/Log.md'
        self.assertEqual(meta(log)['part_of'], ['[[New name]]'])
        self.assertIn('About [[New name]].', log.read_text(encoding='utf-8'))
        self.assertEqual((self.root / '36-Projects/New name/Material/notes.md').read_text(encoding='utf-8'), '# Loose notes\n')
        self.assertEqual(meta(out)['related'], ['[[New name]]'])
        self.assertIn('See [[New name]], [[36-Projects/New name/New name|the project]] and [[36-Projects/New name/Log]].', out.read_text(encoding='utf-8'))
        types = json.loads(reg.read_text(encoding='utf-8'))
        self.assertEqual(list(types), ['relations', 'renamed', 'rule_start'])
        self.assertEqual(types['renamed'], {'Old name': '36-Projects/New name/New name', '36-Projects/Old name/Old name': '36-Projects/New name/New name',
                                            '36-Projects/Old name/Sketch': '36-Projects/New name/Log', 'Start': 'README'})
        self.assertIn('  "renamed": {\n    "Old name": ', reg.read_text(encoding='utf-8'))  # only the block is rewritten, in the file's own form


    def test_failed_rename_is_undone_and_the_owners_notes_need_the_owner(self):
        # a step that fails leaves the bank as it was, and a link in the owner's own note changes only when the owner has seen it.
        from unittest import mock
        p = projects.create_value(self.root, 'Old name', 'dialogue', ['engineering'], 'Goal.', 'Next.', owner_ref='I want to know more.', date_text='2026-11-08')
        log = write_plan(self.root, '36-Projects/Old name/Log.md', "---\nid: c1\ntype: conversation\npart_of:\n- '[[Old name]]'\n---\n# Log\n\nAbout [[Old name]].\n")
        out = write_plan(self.root, '34-Conversations/Outside.md', "---\nid: c2\ntype: conversation\n---\n# Outside\n\nSee [[Old name]].\n")
        reg = write_plan(self.root, '00-System/types.json', '{\n  "renamed": {\n    "Start": "README"\n  }\n}\n')
        state = lambda: {q.relative_to(self.root).as_posix(): q.read_bytes() for q in sorted(self.root.rglob('*')) if q.is_file()}
        before = state()
        real_move = projects.move
        calls = []

        def failing_move(root, src, dst):  # the folder moves, the note inside it cannot be renamed
            calls.append(src)
            if len(calls) == 2:
                raise OSError('disk full')
            return real_move(root, src, dst)

        with mock.patch.object(projects, 'navigation') as nav:
            with mock.patch.object(projects, 'move', side_effect=failing_move):
                with self.assertRaises(SystemExit) as stopped:
                    projects.rename_project(self.root, 'Old name', 'New name', 'rename it', apply=True)
            self.assertIn('undone', str(stopped.exception))
            self.assertEqual(len(calls), 3)  # two moves forward, one back
            self.assertEqual(state(), before)  # links, note, folder and registry are as they were read
            self.assertFalse((self.root / '36-Projects/New name').exists())
            self.assertFalse(nav.called)
            # A heading that is not there is found before anything is written.
            p.write_text(p.read_text(encoding='utf-8').replace('# Old name', '# Something else'), encoding='utf-8')
            odd = state()
            with self.assertRaises(SystemExit):
                projects.rename_project(self.root, 'Old name', 'New name', 'rename it', apply=True)
            self.assertEqual(state(), odd)
            p.write_bytes(before['36-Projects/Old name/Old name.md'])
            # The owner's own note with a link to the project: named in the plan, and --apply needs the owner to have seen it.
            own = write_plan(self.root, '15-Opinions/My opinion.md', "---\nid: o1\ntype: opinion\norigin: own\n---\n# My opinion\n\nSee [[Old name]].\n")
            before = state()
            plan = projects.rename_project(self.root, 'Old name', 'New name')
            self.assertEqual(plan['owners_notes_with_changed_link'], ['15-Opinions/My opinion.md'])
            self.assertIn('15-Opinions/My opinion.md', plan['closed_without_owner'])
            self.assertEqual(len(plan['required_with_apply']), 2)
            with self.assertRaises(SystemExit) as stopped:
                projects.rename_project(self.root, 'Old name', 'New name', 'rename it', apply=True)
            self.assertIn('15-Opinions/My opinion.md', str(stopped.exception))
            self.assertEqual(state(), before)
            projects.rename_project(self.root, 'Old name', 'New name', 'rename it', apply=True, owner_present=True)
        self.assertIn('See [[New name]].', own.read_text(encoding='utf-8'))
        self.assertIn('See [[New name]].', out.read_text(encoding='utf-8'))
        self.assertTrue((self.root / '36-Projects/New name/New name.md').is_file())
        self.assertFalse(log.exists())

    def test_an_update_leaves_untouched_front_matter_lines_as_they_stood(self):
        # status, close and rename write through note_io, so only the changed fields change, where they stand
        import note_io
        note_io.fallbacks.clear()
        front = ("id: project-p\ntype: project\norigin: agent\nkind: text\nstatus: active\ngoal: \"A goal: with colon\"\n"
                 "next_step: First step.\npaused_at: unknown\ncreated: 2026-11-08\nupdated: '2026-11-08'\ndomains: [engineering]\n"
                 "aliases:\n  - \"Old name\"\nai_history:\n- {agent: x, date: '2026-11-08'}\n")
        p = write_plan(self.root, '36-Projects/P/P.md', '---\n' + front + '---\n# P\n\nText.   \n\n\n## Navigation\n\nx\n')
        projects.status(self.root, 'P', next_step_value='Second step.', date_text='2026-11-09')
        text = p.read_text(encoding='utf-8')
        self.assertEqual(text.split('---\n')[1], front.replace('next_step: First step.', 'next_step: Second step.').replace("updated: '2026-11-08'", "updated: '2026-11-09'"))
        self.assertIn('# P\n\nText.   \n\n\n## Navigation', text)  # the body is not normalised
        self.assertEqual(note_io.take_fallbacks(), [])
        # a list field keeps its own lines and gets the new entry; a removed field takes only its own lines with it
        projects.set_fields(p, {'aliases': ['Old name', 'Newer name'], 'paused_at': None}, date_text='2026-11-09')
        after = p.read_text(encoding='utf-8').split('---\n')[1]
        expected = front.replace('next_step: First step.', 'next_step: Second step.').replace("updated: '2026-11-08'", "updated: '2026-11-09'")
        expected = expected.replace('paused_at: unknown\n', '').replace('  - "Old name"\n', '  - "Old name"\n  - Newer name\n')
        self.assertEqual(after, expected)
        # a new field comes last; nothing else moves
        projects.set_fields(p, {'paused_at': 'Here.'}, date_text='2026-11-09')
        self.assertEqual(p.read_text(encoding='utf-8').split('---\n')[1], expected + 'paused_at: Here.\n')
        self.assertEqual(note_io.take_fallbacks(), [])

if __name__ == '__main__':
    unittest.main()
