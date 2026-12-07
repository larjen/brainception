#!/usr/bin/env python3
"""Project folders: the validator's folder rules, logs in the project folder, navigation through the project,
the project overview and the clean-up candidates."""
import datetime, json, tempfile, unittest
from pathlib import Path
import yaml
import navigation as nav
import browse_overviews, traces, empty_trash
import validate as v
import bank_schema


def write_plan(root, rel, text_value):
    p = Path(root) / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text_value, encoding='utf-8'); return p


PROJECT_NOTE = "---\nid: project-p\ntype: project\norigin: agent\nmethod: generated\ncreated: '2026-11-08'\nupdated: '2026-11-08'\ndomains:\n- engineering\nstatus: active\nkind: bank\ngoal: The folder works\nnext_step: Try the log\npaused_at: unknown\n---\n# P\n\nBrief.\n"
LOG = "---\nid: conversation-log-p\ntype: conversation\nkind: dialogue\norigin: agent\nmethod: generated\ncreated: '2026-11-08'\nupdated: '2026-11-08'\ndomains:\n- engineering\npart_of:\n- '[[P]]'\n---\n# Log about P\n\nAgent: Test.\n"
DRAFT = "---\nid: piece-u\ntype: piece\nkind: medium\nstatus: draft\norigin: agent\ncreated: '2026-11-08'\nupdated: '2026-11-08'\ndomains:\n- engineering\npart_of:\n- '[[P]]'\n---\n# Draft\n"


class ProjectFoldersTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup); self.root = Path(td.name).resolve()
        write_plan(self.root, '00-System/types.json', json.dumps({'relations': ['by', 'sources', 'topics', 'part_of', 'related']}))
        write_plan(self.root, '20-Topics/AI and technology.md', '---\nid: d\ntype: topic\nkind: domain\ndomains:\n- engineering\n---\n# AI and technology\n')
        write_plan(self.root, '36-Projects/P/P.md', PROJECT_NOTE)
        write_plan(self.root, '36-Projects/P/Log about P.md', LOG)
        write_plan(self.root, '36-Projects/P/Draft.md', DRAFT)

    def note_list(self):
        return {p: v.load(p) for p in self.root.rglob('*.md') if '00-System' not in p.parts}

    def test_validator_approves_folder_and_reports_violation(self):
        self.assertEqual(v.validate_project_folders(self.root, self.note_list()), ([], []))
        write_plan(self.root, '36-Projects/Q/Other.md', PROJECT_NOTE.replace('project-p', 'project-q'))                  # not named like the folder
        write_plan(self.root, '36-Projects/R/R.md', PROJECT_NOTE.replace('project-p', 'project-r'))
        write_plan(self.root, '36-Projects/R/Source.md', "---\nid: k\ntype: source\n---\n# Source\n")                 # foreign type
        write_plan(self.root, '36-Projects/R/Without.md', LOG.replace('conversation-log-p', 'c2').replace("part_of:\n- '[[P]]'\n", ''))  # without part_of
        write_plan(self.root, '36-Projects/Loose.md', PROJECT_NOTE.replace('project-p', 'project-l'))                       # loose project note
        write_plan(self.root, '36-Projects/F/F.md', PROJECT_NOTE.replace('project-p', 'project-f').replace('status: active', 'status: completed'))
        write_plan(self.root, '99-Archive/Projects/A/A.md', PROJECT_NOTE.replace('project-p', 'project-a').replace('status: active', 'status: completed'))
        write_plan(self.root, '99-Archive/Projects/A/T.md', DRAFT.replace('piece-u', 'piece-t').replace('draft', 'ready').replace('[[P]]', '[[A]]'))
        problems_found, warning_list = v.validate_project_folders(self.root, self.note_list())
        self.assertEqual(problems_found, [
            "36-Projects/Q: the project note must have the folder's name; found Other.md",
            '36-Projects/R: Without.md is missing part_of to the project [[R]]',
            '36-Projects/R: Source.md has type source; a project folder holds only project, piece and conversation',
            '99-Archive/Projects/A: T.md is a finished piece (ready) in an archived project folder; move it to 33-Writing/'])
        self.assertEqual(warning_list, [
            '36-Projects/F: the project is completed, but the folder is not archived in 99-Archive/Projects/',
            '36-Projects/Loose.md: loose project note without a project folder; move it to 36-Projects/Loose/'])
        self.assertEqual(v.project_folder(self.root, self.root / '36-Projects/P/P.md'), self.root / '36-Projects/P')
        self.assertIsNone(v.project_folder(self.root, self.root / '36-Projects/Loose.md'))

    def test_log_in_project_folder_with_part_of_and_section_above_navigation(self):
        rel, actor = traces.new_log('conversation', 'Talk about P – Test 2026-11-08', '2026-11-08', 'Test', 'unknown', 'unknown', 'Not stated.',
                                  root=self.root, project_title='P', kind='dialogue')
        self.assertEqual(rel.as_posix(), '36-Projects/P/Talk about P – Test 2026-11-08.md')
        meta = yaml.safe_load((self.root / rel).read_text(encoding='utf-8').split('---', 2)[1])
        self.assertEqual((meta['kind'], meta['part_of']), ('dialogue', ['[[P]]']))
        self.assertEqual(actor['log'], '[[Talk about P – Test 2026-11-08]]')
        with self.assertRaises(ValueError):
            traces.new_log('conversation', 'X', '2026-11-08', 'Test', 'unknown', 'unknown', 'Not stated.', root=self.root, project_title='Does not exist')
        with self.assertRaises(ValueError):
            traces.new_log('batch', 'X', '2026-11-08', 'Test', 'unknown', 'unknown', 'Not stated.', root=self.root, project_title='P')
        p = self.root / rel
        p.write_text(p.read_text(encoding='utf-8') + '\n## Navigation\n\n- [[Topic overview]] – domains and subdomains\n', encoding='utf-8')
        traces.append(rel, 'New section', 'Text.', root=self.root)
        t = p.read_text(encoding='utf-8')
        self.assertLess(t.index('## New section\n\nText.'), t.index('## Navigation'))
        self.assertTrue(t.rstrip().endswith('– domains and subdomains'))

    def test_navigation_goes_through_project(self):
        bank = nav.Bank(self.root)
        log = nav.new_text(bank, 'Log about P')
        self.assertIn('# Log about P\n\n[[README|Start]] › [[AI and technology]] › [[P]] · **Conversation · dialogue**\n', log)
        self.assertNotIn('part of', log)  # the project is in the breadcrumb
        project_title = nav.new_text(bank, 'P')
        self.assertIn('**Project · bank · active**', project_title)
        self.assertIn('### Pieces\n\n- [[Draft]] · Piece · Medium · draft', project_title)
        self.assertIn('### Conversations\n\n- [[Log about P]] · Conversation · dialogue · 2026-11-08', project_title)

    def test_project_overview(self):
        write_plan(self.root, '36-Projects/F/F.md', PROJECT_NOTE.replace('project-p', 'project-f').replace('status: active', 'status: completed'))
        t = {p.name: t for p, t in browse_overviews.writings(self.root).items()}['Project overview.md']
        self.assertIn("created: '%s'" % datetime.date.today().isoformat(), t)  # a new page is created today
        (self.root / '02-Overviews').mkdir(exist_ok=True)
        (self.root / '02-Overviews/Project overview.md').write_text("---\ncreated: '2026-11-08'\n---\n", encoding='utf-8')
        t = {p.name: t for p, t in browse_overviews.writings(self.root).items()}['Project overview.md']
        self.assertIn("created: '2026-11-08'", t)  # an existing page keeps its creation date
        self.assertIn('**Overview** · 1 active and 0 paused projects by kind', t)
        self.assertIn('| Improvements to the bank | 1 | 0 |', t)
        self.assertIn('### [[P]] · active · updated 2026-11-08\n\n- **Goal:** The folder works\n- **Next step:** Try the log\n- **Pieces:** [[Draft]] (draft)\n- **Conversations:** 1, latest [[Log about P]] (2026-11-08)', t)
        self.assertNotIn(bank_schema.names(self.root).text('nav_where_it_stands'), t)  # paused_at: unknown is not shown
        self.assertIn('## Completed and abandoned, not archived (1)', t)
        self.assertEqual(browse_overviews.writings(self.root).keys(), browse_overviews.writings(self.root).keys())

    def test_cleanup_sees_archived_project_folders_and_closed_projects(self):
        write_plan(self.root, '00-System/Improvements.md', '# Improvements\n')
        write_plan(self.root, '36-Projects/F/F.md', PROJECT_NOTE.replace('project-p', 'project-f').replace('status: active', 'status: completed'))
        write_plan(self.root, '99-Archive/Projects/A/A.md', PROJECT_NOTE.replace('project-p', 'project-a').replace('status: active', 'status: completed'))
        write_plan(self.root, '99-Archive/Projects/A/Log.md', LOG.replace('[[P]]', '[[A]]'))
        k = empty_trash.queue_candidates(self.root, 30, datetime.date(2026, 12, 15))
        plans = {x['path']: x for x in k['categories']['plan-and-proposal']}
        self.assertIn('99-Archive/Projects/A', plans)
        self.assertEqual(plans['99-Archive/Projects/A']['status'], 'completed')
        self.assertEqual([x['path'] for x in k['should_archive']], ['36-Projects/F/F.md'])
        self.assertEqual(k['categories'][empty_trash.term('archive-folder')], [])  # Projects are assessed folder by folder, not as one archive


if __name__ == '__main__':
    unittest.main()
