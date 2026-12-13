#!/usr/bin/env python3
"""The night check: pure additions under the counterpoint heading, in the improvement register and in Relation proposals are allowed; everything else is a breach."""
import unittest
import bank_schema
from bank_schema import term
from counterpoint_note import add
from check_maintenance import only_counterpoint, only_added_improvements, only_added_relation_proposals, new_statements
import improvement_register as reg

NAMES = bank_schema.names()
COUNTERPOINT = NAMES.heading('counterpoint')
PROVISIONAL, CONFIRMED = NAMES.field('endorsement', 'provisional'), NAMES.field('endorsement', 'confirmed')
LABEL_A = NAMES.text('counterpoint_label', date_text='2026-10-30', label='A')
ACTOR = dict(agent='Claude', model='Model', model_version=NAMES.field('marker', 'unknown'), model_id='model-1', evidence='Made up for the test.', log='[[Log]]')
NOTE = """---
id: opinion-x
type: opinion
origin: {own}
created: '2026-10-30'
updated: '2026-10-31'
topics:
- '[[Topic]]'
ai_history:
- date: '2026-10-30'
  action: {counterpoint_action}
  note_id: opinion-x
  scope:
  - a
endorsement: {provisional}
---
# X

## {verbatim}

> The owner's words.

## {counterpoint}

{label}

- old line

## {navigation}

- something
""".format(own=NAMES.field('origin', 'own'), counterpoint_action=term('counterpoint'), provisional=PROVISIONAL,
           verbatim=NAMES.heading('verbatim_wording'), counterpoint=COUNTERPOINT, navigation=NAMES.heading('navigation'), label=LABEL_A)
WITHOUT_COUNTERPOINT = NOTE.replace("""## {counterpoint}

{label}

- old line

""".format(counterpoint=COUNTERPOINT, label=LABEL_A), '')

# The improvement register's item format, with the column names, statuses and lines improvement_register.py writes.
FIELDS = dict(imp=term('IMP'), kind=reg.KIND_FIELD, area=reg.AREA, consequence=reg.CONSEQUENCE, status=reg.STATUS_FIELD,
              rule_gap=reg.CATEGORY['rule-gap'], correctness=NAMES.field('register_consequence', 'correctness'),
              what_happened=reg.T('improvement_what_happened'), proposal=reg.T('improvement_proposal'),
              occurrences=reg.OCCURRENCES, registered=reg.T('improvement_registered'), decisions=reg.IMPROVEMENT_DECISIONS)
REGISTER = """---
id: system-improvements
type: system
updated: '2026-11-18'
---
# Improvements

Introduction.

## {imp}-001 – First item

| | |
| --- | --- |
| {kind} | {rule_gap} |
| {area} | `x` |
| {consequence} | {correctness} |
| {status} | {done} |

**{what_happened}** Something.

**{proposal}** Fix it.

### {occurrences}

- 2026-11-01: {registered} [[Log]]

### {decisions}

- {approved}
- {done_line}
""".format(done=reg.DONE, approved=reg.T('improvement_line_approved', date_text='2026-11-02', quote_text='yes'),
           done_line=reg.T('improvement_line_done', date_text='2026-11-02', commit='abc1234'), **FIELDS)
NEW_ITEM = """
## {imp}-002 – Second item

| | |
| --- | --- |
| {kind} | {rule_gap} |
| {area} | `y` |
| {consequence} | {correctness} |
| {status} | {candidate} |

**{what_happened}** Something else.

**{proposal}** Fix that too.

### {occurrences}

- 2026-11-19: {registered} [[Night]]

### {decisions}

""".format(candidate=reg.CANDIDATE, **FIELDS)
OCCURRENCE = '- 2026-11-01: %s [[Log]]\n' % reg.T('improvement_registered')
PROPOSAL = """---
id: system-relation-proposals
updated: '2026-11-05'
---
# Relation proposals

Introduction.

| Proposed relation | Note A | Note B | Reason | Date | Decision |
| --- | --- | --- | --- | --- | --- |
"""


class Counterpoint(unittest.TestCase):
    def test_two_additions_in_a_night_are_allowed(self):
        one = add(NOTE, 'B', '- new line', ACTOR, '2026-11-19', 'Counterpoint B.')
        two = add(one, 'C', '- one more', ACTOR, '2026-11-20', 'Counterpoint C.')
        self.assertEqual(only_counterpoint(NOTE, two), [])

    def test_new_counterpoint_above_navigation_is_allowed(self):
        self.assertEqual(only_counterpoint(WITHOUT_COUNTERPOINT, add(WITHOUT_COUNTERPOINT, 'B', '- new line', ACTOR, '2026-11-19', 'Counterpoint B.')), [])

    def test_changed_wording_is_violation(self):
        after_value = add(NOTE, 'B', '- new line', ACTOR, '2026-11-19', 'Counterpoint B.').replace("> The owner's words.", "> The owner's corrected words.")
        self.assertTrue(any('changed or deleted' in f for f in only_counterpoint(NOTE, after_value)))

    def test_changed_old_counterpoint_is_violation(self):
        after_value = add(NOTE, 'B', '- new line', ACTOR, '2026-11-19', 'Counterpoint B.').replace('- old line', '- corrected line')
        self.assertTrue(only_counterpoint(NOTE, after_value))

    def test_addition_outside_counterpoint_is_violation(self):
        after_value = add(NOTE, 'B', '- new line', ACTOR, '2026-11-19', 'Counterpoint B.').replace("> The owner's words.", "> The owner's words.\n\nThe agent's addition.")
        self.assertTrue(any('outside the %s section' % COUNTERPOINT in f for f in only_counterpoint(NOTE, after_value)))

    def test_new_section_is_violation(self):
        after_value = add(NOTE, 'B', '- new line', ACTOR, '2026-11-19', 'Counterpoint B.').replace('- new line', '- new line\n\n## ' + NAMES.heading('later_wordings') + '\n\n- something')
        self.assertTrue(only_counterpoint(NOTE, after_value))

    def test_changed_metadata_is_violation(self):
        after_value = add(NOTE, 'B', '- new line', ACTOR, '2026-11-19', 'Counterpoint B.').replace('endorsement: ' + PROVISIONAL, 'endorsement: ' + CONFIRMED)
        self.assertTrue(any('metadata changed: endorsement' in f for f in only_counterpoint(NOTE, after_value)))

    def test_other_action_than_counterpoint_is_violation(self):
        after_value = add(NOTE, 'B', '- new line', ACTOR, '2026-11-19', 'Counterpoint B.').replace("- date: '2026-11-19'\n  action: " + term('counterpoint'), "- date: '2026-11-19'\n  action: " + term('source-check'))
        self.assertTrue(any('ai_history' in f for f in only_counterpoint(NOTE, after_value)))

    def test_text_without_ai_history_entry_is_violation(self):
        after_value = NOTE.replace('- old line', '- old line\n- new line without a trace')
        self.assertTrue(any('ai_history' in f for f in only_counterpoint(NOTE, after_value)))


class Navigation(unittest.TestCase):
    """The type line and Navigation are generated and may be regenerated."""
    WITH_LINK = NOTE.replace('# X\n', '# X\n\n[[README|%s]] › [[Topic]] · **Your opinion** · by [[Owner]]\n' % NAMES.text('nav_start_label'))
    NEW = WITH_LINK.replace('**Your opinion**', '**Your opinion · endorsed: %s**' % PROVISIONAL).replace('- something', '- [[Tension]] · Tension · rejected')

    def test_recreated_navigation_alone_is_allowed(self):
        self.assertEqual(only_counterpoint(self.WITH_LINK, self.NEW), [])

    def test_recreated_navigation_and_counterpoint_is_allowed(self):
        after_value = add(self.NEW, 'B', '- new line', ACTOR, '2026-11-19', 'Counterpoint B.')
        self.assertEqual(only_counterpoint(self.WITH_LINK, after_value), [])

    def test_recreated_navigation_does_not_cover_changed_wording(self):
        self.assertTrue(only_counterpoint(self.WITH_LINK, self.NEW.replace("> The owner's words.", '> Other words.')))

    def test_text_after_navigation_is_violation(self):
        last_index = '- [[Overview]] – ' + NAMES.text('nav_overview_topics')
        before_value = self.WITH_LINK.replace('- something', last_index)
        self.assertTrue(only_counterpoint(before_value, before_value + '\nHidden addition.\n'))


class ImprovementRegister(unittest.TestCase):
    def with_occurrence(self):
        return REGISTER.replace(OCCURRENCE, OCCURRENCE + '- 2026-11-19: Again. [[Night]]\n').replace("updated: '2026-11-18'", "updated: '2026-11-19'")

    def test_new_occurrence_and_new_item_is_allowed(self):
        self.assertEqual(only_added_improvements(REGISTER, self.with_occurrence() + NEW_ITEM), [])

    def test_changed_status_is_violation(self):
        self.assertTrue(only_added_improvements(REGISTER, REGISTER.replace('| %s | %s |' % (reg.STATUS_FIELD, reg.DONE), '| %s | %s |' % (reg.STATUS_FIELD, reg.WORKS))))

    def test_new_decision_is_violation(self):
        after_value = REGISTER + '- ' + reg.T('improvement_line_works', date_text='2026-11-19', log='[[Night]]') + '\n'
        self.assertTrue(any('the decisions' in f for f in only_added_improvements(REGISTER, after_value)))

    def test_removed_occurrence_is_violation(self):
        after_value = REGISTER.replace(OCCURRENCE, '- 2026-11-19: Replaced. [[Night]]\n')
        self.assertTrue(any('the occurrences' in f for f in only_added_improvements(REGISTER, after_value)))

    def test_new_item_as_approved_is_violation(self):
        after_value = REGISTER + NEW_ITEM.replace('| %s | %s |' % (reg.STATUS_FIELD, reg.CANDIDATE), '| %s | %s |' % (reg.STATUS_FIELD, reg.APPROVED)) + '- ' + reg.T('improvement_line_approved', date_text='2026-11-19', quote_text='yes') + '\n'
        problems_found = only_added_improvements(REGISTER, after_value)
        self.assertTrue(any(reg.CANDIDATE in f for f in problems_found) and any('decisions' in f for f in problems_found))

    def test_removed_item_and_changed_proposal_is_violation(self):
        self.assertTrue(only_added_improvements(REGISTER + NEW_ITEM, REGISTER))
        self.assertTrue(only_added_improvements(REGISTER, REGISTER.replace('Fix it.', 'Do something else.')))

    def test_changed_introduction_is_violation(self):
        self.assertTrue(only_added_improvements(REGISTER, REGISTER.replace('Introduction.', 'New introduction.')))


class RelationProposals(unittest.TestCase):
    def test_new_row_without_decision_is_allowed(self):
        after_value = PROPOSAL + '| presupposes | [[A]] | [[B]] | because | 2026-11-19 | |\n'
        self.assertEqual(only_added_relation_proposals(PROPOSAL, after_value), [])

    def test_row_with_decision_is_violation(self):
        after_value = PROPOSAL + '| presupposes | [[A]] | [[B]] | because | 2026-11-19 | approved |\n'
        self.assertTrue(only_added_relation_proposals(PROPOSAL, after_value))

    def test_changed_text_and_free_text_is_violation(self):
        self.assertTrue(only_added_relation_proposals(PROPOSAL, PROPOSAL.replace('Introduction.', 'Other.')))
        self.assertTrue(only_added_relation_proposals(PROPOSAL, PROPOSAL + 'Free text.\n'))


class NewStatements(unittest.TestCase):
    """the night creates no new statements; an inbox note moved to its type is not a new statement."""
    INBOX, CLAIMS = NAMES.folder('inbox'), NAMES.folder('claims')
    BEFORE = {INBOX + '/Old.md': dict(id='inbox-1', type='inbox'), CLAIMS + '/Duplicate.md': dict(id='claim-9', type='claim')}

    def check_value(self, changes, after_value):
        return new_statements(changes, lambda p: self.BEFORE.get(p, {}), lambda p: after_value.get(p, {}))

    def test_protected_folders_follow_the_banks_language(self):
        import os
        import subprocess
        import sys
        from pathlib import Path
        code = 'import check_maintenance as c; print("|".join(c.PROTECTED))'
        for lang in ('da', 'en'):
            folders = {bank_schema.locale(Path(__file__).resolve().parents[2], lang)['folders'][k] + '/' for k in ('own_words',)}
            r = subprocess.run([sys.executable, '-c', code], cwd=Path(__file__).parent, capture_output=True, text=True, encoding='utf-8',
                               env=dict(os.environ, BANK_TEST_LOCALE=lang))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertLessEqual({*folders, '.system/', '00-Settings/', '.system/scripts/', '.claude/'}, set(r.stdout.strip().split('|')), lang)

    def test_the_night_writes_only_its_registers_in_the_two_closed_folders(self):
        # The program (.system/) and the bank's own pages (00-Settings/) are closed for the night. It may write three
        # registers in 00-Settings/ and add to the improvement register and the relation proposals, nothing else.
        import check_maintenance as c
        closed = lambda path: path.startswith(c.PROTECTED) and path not in c.ALLOWED_SYSTEM and path not in c.ADD_ONLY
        for path in ('00-Settings/bank.json', '00-Settings/Purpose.md', '00-Settings/Voice.md', '00-Settings/search-synonyms.json',
                     '00-Settings/%s.md' % NAMES.file('system_decisions'), '00-Settings/%s.md' % NAMES.file('domains'),
                     term('00-Settings/curation/standards.json'), term('00-Settings/curation/duplicate-rulings.json'),
                     '.system/Ontology.md', '.system/types.json', '.system/schema/en.json', '.system/hooks/pre-commit',
                     '.system/templates/Template – claim.md', '.system/templates/da/Skabelon – claim.md'):
            self.assertTrue(closed(path), path)
        self.assertEqual(c.ALLOWED_SYSTEM, {'00-Settings/%s.md' % NAMES.file('curation_status'), term('00-Settings/curation/shrunk-attachments.json'),
                                            term('00-Settings/curation/pdf-duplicates.json')})
        self.assertEqual(c.ADD_ONLY, {'00-Settings/%s.md' % NAMES.file('improvements'), '.system/Relation proposals.md'})
        self.assertEqual(set(c.ADD_CHECK), c.ADD_ONLY)

    def test_new_statement_is_violation(self):
        for t in ('claim', 'first_principle', 'opinion'):
            self.assertEqual(len(self.check_value([('A', self.CLAIMS + '/New.md', None)], {self.CLAIMS + '/New.md': dict(id='claim-new', type=t)})), 1)

    def test_moved_inbox_note_is_allowed(self):
        after_value = {self.CLAIMS + '/Old.md': dict(id='inbox-1', type='claim')}
        self.assertEqual(self.check_value([('D', self.INBOX + '/Old.md', None), ('A', self.CLAIMS + '/Old.md', None)], after_value), [])
        self.assertEqual(self.check_value([('R090', self.CLAIMS + '/Old.md', self.INBOX + '/Old.md')], after_value), [])

    def test_new_tension_and_new_log_is_allowed(self):
        tension, log = NAMES.folder('tensions') + '/S.md', NAMES.folder('conversations') + '/Maintenance.md'
        after_value = {tension: dict(id='tension-1', type='tension'), log: dict(id='c', type='conversation')}
        self.assertEqual(self.check_value([('A', tension, None), ('A', log, None)], after_value), [])

    def test_deletion_does_not_cover_another_new_statement(self):
        after_value = {self.CLAIMS + '/New.md': dict(id='claim-new', type='claim')}
        self.assertEqual(len(self.check_value([('D', self.CLAIMS + '/Duplicate.md', None), ('A', self.CLAIMS + '/New.md', None)], after_value)), 1)



class NightLimits(unittest.TestCase):
    """the night's own count per standard is read from the report's section for it and held against the limits."""

    def report(self, rows, heading=None):
        import check_maintenance
        heading = check_maintenance.NAMES.heading('night_handled') if heading is None else heading
        return '# Maintenance\n\n## Status\n\n| Queue | Before | After |\n| --- | --- | --- |\n| `premise-words` | 43 | 38 |\n\n### %s\n\n| Standard | Count |\n| --- | --- |\n%s\n\n## Budget\n\n| `premise-words` | 99 |\n' % (heading, rows)

    def test_count_is_read_only_from_its_own_section(self):
        from check_maintenance import handled_per_standard
        self.assertEqual(handled_per_standard(self.report('| `premise-words` | 5 |\n| tensions | 3 |')), {'premise-words': 5, 'tensions': 3})
        # The before/after table and a table in a later section are not counts of handled items.
        self.assertEqual(handled_per_standard(self.report('| `quotes` | 2 |')), {'quotes': 2})
        # Without the section, or with no readable row, nothing is counted: None, never a guess from prose.
        self.assertIsNone(handled_per_standard(self.report('| `premise-words` | 9 |', heading='Something else')))
        self.assertIsNone(handled_per_standard(self.report('The night took 9 items from premise-words.')))
        self.assertIsNone(handled_per_standard(self.report('| `premise-words` | many |')))

    def test_a_count_above_the_limit_is_a_breach(self):
        from check_maintenance import handled_per_standard, over_night_limits
        limits = {'premise-words': 5, 'source-check': 3}
        self.assertEqual(over_night_limits(handled_per_standard(self.report('| `premise-words` | 5 |\n| `source-check` | 3 |')), limits), [])
        self.assertEqual(over_night_limits(handled_per_standard(self.report('| `premise-words` | 6 |\n| `source-check` | 3 |')), limits),
                         ['premise-words: 6 items handled, the night limit is 5'])
        # A standard without a limit and a name that is no standard give no breach; a report that is not counted gives none.
        self.assertEqual(over_night_limits({'tensions': 40, 'unknown': 7}, limits), [])
        self.assertEqual(over_night_limits(None, limits), [])
        # Two rows for the same standard are added, so a split count cannot pass under the limit.
        self.assertEqual(len(over_night_limits(handled_per_standard(self.report('| `premise-words` | 3 |\n| `premise-words` | 3 |')), limits)), 1)

    def test_the_section_is_required_from_the_rule_start(self):
        # a night that leaves the count out is a breach from the rule start; older nights are only not counted.
        from check_maintenance import handled_section_missing
        without = self.report('| `premise-words` | 9 |', heading='Something else')
        self.assertFalse(handled_section_missing(without, '2026-12-05', '2026-12-06'))
        self.assertTrue(handled_section_missing(without, '2026-12-06', '2026-12-06'))
        self.assertTrue(handled_section_missing(without, '2026-12-20', '2026-12-06'))
        # A report whose date cannot be read is judged by the rule, and a bank without the rule start requires it always.
        self.assertTrue(handled_section_missing(without, '', '2026-12-06'))
        self.assertTrue(handled_section_missing(without, '2026-11-01', '0000-00-00'))
        # The section with rows, and the section that says nothing was handled, both fulfil it.
        self.assertFalse(handled_section_missing(self.report('| `premise-words` | 5 |'), '2026-12-07', '2026-12-06'))
        self.assertFalse(handled_section_missing(self.report('Nothing'), '2026-12-07', '2026-12-06'))


class GitGrep(unittest.TestCase):
    def test_no_match_is_empty_not_an_error(self):
        import subprocess, tempfile
        from pathlib import Path
        import check_maintenance
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(['git', 'init', '-q', d], check=True)
            Path(d, 'a.md').write_text('x', encoding='utf-8')
            subprocess.run(['git', '-C', d, 'add', 'a.md'], check=True)
            old = check_maintenance.R
            check_maintenance.R = Path(d)
            try:
                self.assertEqual(check_maintenance.git_grep('--cached', '-l', '-F', 'not-there'), '')
                self.assertEqual(check_maintenance.git_grep('--cached', '-l', '-F', 'x').strip(), 'a.md')
            finally:
                check_maintenance.R = old

if __name__ == '__main__':
    unittest.main()
