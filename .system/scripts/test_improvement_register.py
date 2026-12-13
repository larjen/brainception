#!/usr/bin/env python3
"""The improvement register: status requires the owner's quoted yes, a commit and a later log."""
import tempfile, unittest
from pathlib import Path
from improvement_register import validate_register, parse, ready_items
import testbank

HEAD = "---\nid: system-improvements\ntype: system\n---\n# Improvements\n"


def item(nid='IMP-001', status='candidate', decisions='', category_name='rule-gap', consequence='traceability', occurrences=1):
    occ = ''.join('- 2026-11-0%d: text [[Log %d]]\n' % (i + 1, i) for i in range(occurrences))
    return ('\n## %s – Title\n\n| | |\n| --- | --- |\n| Kind | %s |\n| Area | `x` |\n| Consequence | %s |\n| Status | %s |\n\n'
            '**What happened:** a\n\n**Proposal:** b\n\n### Occurrences\n\n%s\n### Decisions\n\n%s' % (nid, category_name, consequence, status, occ, decisions))


APPROVED_LINE = '- Approved by the owner 2026-11-05: »Yes, do it«\n'
COMPLETED_LINE = '- Done 2026-11-05: commit abc1234\n'
WORKED_LINE = '- Works 2026-11-06: [[Later log]]\n'


class RegisterTests(unittest.TestCase):
    def check(self, *items):
        td = tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup)
        p = Path(td.name) / '00-Settings/Improvements.md'; p.parent.mkdir()
        p.write_text(HEAD + ''.join(items), encoding='utf-8')
        (Path(td.name) / '.claude/skills/x').mkdir(parents=True)
        (Path(td.name) / '.claude/skills/x/SKILL.md').write_text('# x\n', encoding='utf-8')  # the area `x` is a skill
        testbank.copy_types(td.name)  # the rule start dates for expectation and keep lines
        return validate_register(td.name)

    def test_valid_chain(self):
        self.assertEqual(self.check(item(), item('IMP-002', 'approved', APPROVED_LINE), item('IMP-003', 'works', APPROVED_LINE + COMPLETED_LINE + WORKED_LINE),
                                    item('IMP-004', 'rejected', '- Rejected by the owner 2026-11-05: »No«\n')), [])

    def test_approval_requires_quote(self):
        errs = self.check(item(status='approved', decisions='- Approved by the owner 2026-11-05.\n'))
        self.assertTrue(any('requires the line for approved' in e for e in errs))

    def test_done_requires_approval_and_commit(self):
        self.assertTrue(any('for approved' in e for e in self.check(item(status='done', decisions=COMPLETED_LINE))))
        self.assertTrue(any('for done' in e for e in self.check(item(status='done', decisions=APPROVED_LINE))))

    def test_done_line_on_unapproved_item(self):
        self.assertTrue(any('has the line for done' in e for e in self.check(item(status='candidate', decisions=COMPLETED_LINE))))

    def test_works_requires_later_log(self):
        self.assertTrue(any('for works' in e for e in self.check(item(status='works', decisions=APPROVED_LINE + COMPLETED_LINE))))

    def test_from_required_date_expectation_and_viewed_required(self):
        # new completions say what a later run must show, and works says what was seen.
        approved_line = '- Approved by the owner 2026-11-21: »Yes«\n'
        completed_line = '- Done 2026-11-21: commit abc1234. Expected: the night reports no breakage.\n'
        works_line = '- Works 2026-11-22: [[Later log]] – seen: the night reported no breakage.\n'
        self.assertEqual(self.check(item(status='works', decisions=approved_line + completed_line + works_line)), [])
        self.assertTrue(any('Expected' in e for e in self.check(item(status='done', decisions=approved_line + '- Done 2026-11-21: commit abc1234\n'))))
        self.assertTrue(any('seen:' in e for e in self.check(item(status='works', decisions=approved_line + completed_line + '- Works 2026-11-22: [[Later log]]\n'))))
        # old completion, new assessment: only the works line needs the outcome
        self.assertEqual(self.check(item(status='works', decisions=APPROVED_LINE + COMPLETED_LINE + works_line)), [])

    def test_model_rule(self):
        # the label for a special rule against one model's behaviour belongs to a completion.
        self.assertEqual(self.check(item(status='done', decisions=APPROVED_LINE + COMPLETED_LINE + '- Model rule 2026-11-05: model-a\n')), [])
        self.assertTrue(any('model rule' in e for e in self.check(item(status='done', decisions=APPROVED_LINE + COMPLETED_LINE + '- Model rule: model a\n'))))
        self.assertTrue(any('no completion' in e for e in self.check(item(status='approved', decisions=APPROVED_LINE + '- Model rule 2026-11-05: model-a\n'))))

    def test_quote_keeps_the_owners_quotation_marks(self):
        # the owner's words may themselves hold quotation marks; an empty quote is still refused.
        self.assertEqual(self.check(item(status='approved', decisions='- Approved by the owner 2026-11-05: »Yes, do it »like this««\n')), [])
        self.assertTrue(any('requires the line for approved' in e for e in self.check(item(status='approved', decisions='- Approved by the owner 2026-11-05: »«\n'))))

    def test_reopened(self):
        # after a reopening on the owner's word, the requirements apply only to decisions after the reopening.
        gen = '- Reopened by the owner 2026-11-21: »Yes, it did not work«\n'
        self.assertEqual(self.check(item(status='candidate', decisions=APPROVED_LINE + COMPLETED_LINE + gen)), [])
        self.assertTrue(any('has the line for done' in e for e in self.check(item(status='candidate', decisions=APPROVED_LINE + COMPLETED_LINE))))
        # the old approval does not cover a new completion
        self.assertTrue(any('for approved' in e for e in self.check(item(status='approved', decisions=APPROVED_LINE + COMPLETED_LINE + gen))))
        new_item = gen + '- Approved by the owner 2026-11-22: »Yes«\n- Done 2026-11-22: commit def5678. Expected: x\n- Must not break 2026-11-22: y?\n'
        self.assertEqual(self.check(item(status='done', decisions=APPROVED_LINE + COMPLETED_LINE + new_item)), [])
        self.assertTrue(any('without a completion' in e for e in self.check(item(status='candidate', decisions=gen))))

    def test_skill_change_requires_must_not_break(self):
        # from the rule start (improvement_keep) a fix to a skill says what it must not break.
        approved_line = '- Approved by the owner 2026-11-22: »Yes«\n'
        completed_line = '- Done 2026-11-22: commit abc1234. Expected: y\n'
        self.assertTrue(any('Must not break' in e for e in self.check(item(status='done', decisions=approved_line + completed_line))))
        self.assertEqual(self.check(item(status='done', decisions=approved_line + completed_line + '- Must not break 2026-11-22: does the block still refuse z?\n')), [])
        not_skill = item(status='done', decisions=approved_line + completed_line).replace('`x`', '`a_script.py`')
        self.assertEqual(self.check(not_skill), [])
        old_text = '- Done 2026-11-21: commit abc1234. Expected: y\n'
        self.assertEqual(self.check(item(status='done', decisions=approved_line.replace('22', '21') + old_text)), [])

    def test_unknown_values_and_missing_occurrence(self):
        errs = self.check(item(category_name='something', consequence='slight', occurrences=0), item('IMP-001'))
        self.assertTrue(any('unknown kind' in e for e in errs))
        self.assertTrue(any('unknown consequence' in e for e in errs))
        self.assertTrue(any('missing dated occurrences' in e for e in errs))
        self.assertTrue(any('twice' in e for e in errs))

    def test_threshold(self):
        items = parse(HEAD + item('IMP-001', consequence='traceability') + item('IMP-002', consequence='ergonomics', occurrences=2)
                      + item('IMP-003', consequence='ergonomics', occurrences=3))
        self.assertEqual([i['id'] for i in ready_items(items)], ['IMP-001', 'IMP-003'])

    def test_missing_register_is_fine(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(validate_register(td), [])


class CommandTests(unittest.TestCase):
    """the commands check before they write, and showing an item never downgrades it."""

    def setUp(self):
        import subprocess, sys, shutil
        self.td = tempfile.TemporaryDirectory(); self.addCleanup(self.td.cleanup)
        self.root = Path(self.td.name)
        src = Path(__file__).resolve().parents[2]
        shutil.copytree(src / '.system/scripts', self.root / '.system/scripts', ignore=shutil.ignore_patterns('__pycache__', 'test_*'))
        testbank.copy_types(self.root)
        import bank_schema
        bank_schema.write_settings(self.root, 'person-owner', 'en', locales_from=src)
        self.page = self.root / '00-Settings/Improvements.md'
        self.page.write_text("---\nid: system-improvements\ntype: system\nupdated: '2026-11-01'\n---\n# Improvements\n" + item('IMP-001')
                             + item('IMP-002', 'approved', APPROVED_LINE) + item('IMP-003', 'done', APPROVED_LINE + COMPLETED_LINE), encoding='utf-8')
        self.run_cmd = lambda *a: subprocess.run([sys.executable, str(self.root / '.system/scripts/improvement_register.py'), *a], capture_output=True, text=True, encoding='utf-8', cwd=self.root)

    def test_proposed_only_on_a_candidate(self):
        before = self.page.read_text(encoding='utf-8')
        for nid in ('IMP-002', 'IMP-003'):
            r = self.run_cmd('decision', '--id', nid, '--status', 'proposed', '--date', '2026-11-06')
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr); self.assertIn('only set on a candidate', r.stderr)
        self.assertEqual(self.page.read_text(encoding='utf-8'), before)
        self.assertEqual(self.run_cmd('decision', '--id', 'IMP-001', '--status', 'proposed', '--date', '2026-11-06').returncode, 0)

    def test_quote_with_quotation_marks_and_line_break(self):
        r = self.run_cmd('decision', '--id', 'IMP-001', '--status', 'approved', '--date', '2026-11-06', '--quote', 'Yes.\nDo it »like this«')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('- Approved by the owner 2026-11-06: »Yes. Do it »like this««\n', self.page.read_text(encoding='utf-8'))
        self.assertEqual(validate_register(self.root), [])

    def test_new_and_occurrence_write_one_valid_line(self):
        r = self.run_cmd('occurrence', '--id', 'IMP-001', '--date', '2026-11-06', '--log', '[[Log]]', '--text', 'first line\nsecond line')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('- 2026-11-06: first line second line [[Log]]\n', self.page.read_text(encoding='utf-8'))
        r = self.run_cmd('new', '--category', 'rule-gap', '--area', 'x', '--consequence', 'correctness', '--title', 'New\ntitle', '--what', 'a\nb',
                         '--proposal', 'c', '--date', '2026-11-06', '--log', '[[Log]]', '--text', 'owner words\nverbatim')
        self.assertEqual(r.stdout.strip(), 'IMP-004', r.stderr)
        text_value = self.page.read_text(encoding='utf-8')
        self.assertIn('## IMP-004 – New title\n', text_value); self.assertIn('- 2026-11-06: owner words verbatim [[Log]]\n', text_value)
        self.assertEqual(validate_register(self.root), [])
        before = text_value
        for args in (('new', '--category', 'does-not-exist', '--area', 'x', '--consequence', 'correctness', '--title', 't', '--what', 'a', '--proposal', 'c', '--date', '2026-11-06', '--log', '[[Log]]'),
                     ('occurrence', '--id', 'IMP-001', '--date', '2026-11-06', '--log', 'Log', '--text', 't')):
            r = self.run_cmd(*args)
            self.assertEqual(r.returncode, 1); self.assertNotIn('Traceback', r.stderr)
        self.assertEqual(self.page.read_text(encoding='utf-8'), before)

    def test_list_shows_and_filters_area(self):
        self.page.write_text(self.page.read_text(encoding='utf-8').replace('## IMP-002 – Title\n\n| | |\n| --- | --- |\n| Kind | rule-gap |\n| Area | `x` |',
                                                                         '## IMP-002 – Title\n\n| | |\n| --- | --- |\n| Kind | rule-gap |\n| Area | `y`, `z.py` |'), encoding='utf-8')
        import json
        rows = json.loads(self.run_cmd('list').stdout)
        self.assertEqual([r['area'] for r in rows], [['x'], ['y', 'z.py'], ['x']])
        self.assertEqual([r['id'] for r in json.loads(self.run_cmd('list', '--area', 'z.py').stdout)], ['IMP-002'])


if __name__ == '__main__':
    unittest.main()
