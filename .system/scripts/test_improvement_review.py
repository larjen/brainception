#!/usr/bin/env python3
"""The assessment basis for improve-bank: the register, validator trend, old statuses and dialogue logs."""
import datetime, json, tempfile, unittest
from pathlib import Path
import improvement_review as f
from improvement_register import parse
from test_improvement_register import HEAD, item, APPROVED_LINE, COMPLETED_LINE, WORKED_LINE

TODAY = datetime.date(2026, 11, 8)


class RegisterTests(unittest.TestCase):
    def test_groups(self):
        later = '- 2026-11-07: again [[Log x]]\n'
        text = HEAD + ''.join([
            item('IMP-001', consequence='ergonomics', occurrences=3),                      # ready
            item('IMP-002', consequence='ergonomics', occurrences=1),                      # below the threshold
            item('IMP-003', 'proposed', '- Proposed to the owner 2026-11-05.\n'),
            item('IMP-004', 'approved', APPROVED_LINE),
            item('IMP-005', 'done', APPROVED_LINE + COMPLETED_LINE),
            item('IMP-006', 'works', APPROVED_LINE + COMPLETED_LINE + WORKED_LINE),                        # 2026-11-01 < works 2026-11-06
            item('IMP-007', 'works', APPROVED_LINE + COMPLETED_LINE + WORKED_LINE).replace('### Decisions', later + '\n### Decisions'),
        ])
        r = f.register(parse(text))
        ids = {k: [x['id'] for x in v] for k, v in r.items()}
        self.assertEqual(ids['ready'], ['IMP-001'])
        self.assertEqual(ids['candidates_below_threshold'], ['IMP-002'])
        self.assertEqual(ids['awaiting_owner'], ['IMP-003'])
        self.assertEqual(ids['approved_not_completed'], ['IMP-004'])
        self.assertEqual(ids['completed_without_assessment'], ['IMP-005'])
        self.assertEqual(ids['reappeared'], ['IMP-007'])
        self.assertEqual(r['completed_without_assessment'][0]['done'], '2026-11-05')
        self.assertNotIn('expected', r['completed_without_assessment'][0])

    def test_relapse(self):
        # an occurrence after the completion is its own group until it has been assessed.
        later = '- 2026-11-07: again [[Log x]]\n'
        with_relapse = item('IMP-001', 'done', APPROVED_LINE + COMPLETED_LINE).replace('### Decisions', later + '\n### Decisions')
        r = f.register(parse(HEAD + with_relapse + item('IMP-002', 'done', APPROVED_LINE + COMPLETED_LINE)))
        self.assertEqual([x['id'] for x in r['relapse']], ['IMP-001'])
        self.assertEqual(r['relapse'][0]['after_fix'], 1)
        self.assertEqual([x['id'] for x in r['completed_without_assessment']], ['IMP-002'])
        r = f.register(parse(HEAD + with_relapse + '- Assessed 2026-11-08: new gap, see IMP-009\n'))
        self.assertEqual(r.get('relapse', []), [])

    def test_assessed_removes_a_reappeared_item(self):
        # an assessment after the new occurrence also takes a working item out of the reappeared group.
        later = '- 2026-11-07: again [[Log x]]\n'
        works = item('IMP-001', 'works', APPROVED_LINE + COMPLETED_LINE + WORKED_LINE).replace('### Decisions', later + '\n### Decisions')
        self.assertEqual([x['id'] for x in f.register(parse(HEAD + works))['reappeared']], ['IMP-001'])
        self.assertEqual(f.register(parse(HEAD + works + '- Assessed 2026-11-08: follow-up, not a relapse\n')).get('reappeared', []), [])

    def test_expectation_shown_when_done(self):
        # what a later run must show goes with the item to the assessment.
        completed_line = '- Done 2026-11-21: commit abc1234. Expected: the night reports no breakage.\n'
        r = f.register(parse(HEAD + item('IMP-001', 'done', APPROVED_LINE + completed_line)))
        self.assertEqual(r['completed_without_assessment'][0]['expected'], 'the night reports no breakage.')

    def test_most_serious_first(self):
        r = f.register(parse(HEAD + item('IMP-001', consequence='ergonomics', occurrences=3) + item('IMP-002', consequence='correctness')))
        self.assertEqual([x['id'] for x in r['ready']], ['IMP-002', 'IMP-001'])


class ModelChangeTests(unittest.TestCase):
    """on a model change, labelled model rules and older items are shown by kind."""
    HIST = [dict(date='2026-11-01', numbers={}), dict(date='2026-11-05', numbers={}, model='model-a')]

    def items(self):
        return parse(HEAD + ''.join([
            item('IMP-001', 'done', APPROVED_LINE + COMPLETED_LINE + '- Model rule 2026-11-05: model-a\n'),
            item('IMP-002', 'done', APPROVED_LINE + COMPLETED_LINE + '- Model rule 2026-11-05: model-b\n'),
            item('IMP-003', 'done', APPROVED_LINE + COMPLETED_LINE, category_name='wrong-instruction'),
            item('IMP-004', 'done', APPROVED_LINE + COMPLETED_LINE, category_name='data-error'),
            item('IMP-005', category_name='wrong-instruction'),
        ]))

    def test_change_shows_marked_and_kind(self):
        r = f.model_change(self.items(), self.HIST, 'model-b')
        self.assertTrue(r['changed']); self.assertEqual((r['from'], r['to']), ('model-a', 'model-b'))
        self.assertEqual([x['id'] for x in r['marked']], ['IMP-001'])   # IMP-002 is written for the new model
        self.assertEqual([x['id'] for x in r['by_category']], ['IMP-003'])  # not data errors, not candidates

    def test_same_model_and_no_model(self):
        self.assertFalse(f.model_change(self.items(), self.HIST, 'model-a')['changed'])
        self.assertFalse(f.model_change(self.items(), self.HIST[:1], 'model-b')['changed'])
        self.assertIn('--model', f.model_change(self.items(), self.HIST, None)['remark'])

    def test_save_remembers_model(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / '00-Settings/curation').mkdir(parents=True)
            f.save_measurement(td, datetime.date(2026, 11, 1), {'errors': 0}, model='model-a')
            f.save_measurement(td, datetime.date(2026, 11, 2), {'errors': 0})
            m = json.loads((Path(td) / f.SNAPSHOT).read_text(encoding='utf-8'))['measurements']
            self.assertEqual(m[0]['model'], 'model-a'); self.assertNotIn('model', m[1])


class ValidatorTests(unittest.TestCase):
    def test_warning_counts(self):
        v = {'errors': ['a'], 'citation_gaps': ['x', 'y'], 'depth_warnings': {'source without read_depth': 4}}
        number_map = f.warning_counts(v)
        self.assertEqual(number_map['errors'], 1); self.assertEqual(number_map['citation_gaps'], 2)
        self.assertEqual(number_map['depth: source without read_depth'], 4); self.assertEqual(number_map['queue_warnings'], 0)

    def test_trend_without_history(self):
        self.assertEqual(f.validator_trend({'errors': 1}, [])['grown'], [])

    def test_trend_counts_in_a_row(self):
        hist = [dict(date='2026-11-0%d' % i, numbers={'citation_gaps': n, 'errors': 0}) for i, n in [(1, 1), (2, 2), (3, 3)]]
        r = f.validator_trend({'citation_gaps': 5, 'errors': 0}, hist)
        self.assertEqual(r['previous'], '2026-11-03')
        self.assertEqual(r['grown'], [dict(group='citation_gaps', before=3, now=5, consecutive_measurements=3)])

    def test_save_replaces_same_day_and_keeps_the_latest(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / '00-Settings/curation').mkdir(parents=True)
            for i in range(1, 5):
                f.save_measurement(td, datetime.date(2026, 11, i), {'errors': i}, keep_count=3)
            f.save_measurement(td, datetime.date(2026, 11, 4), {'errors': 9}, keep_count=3)
            m = json.loads((Path(td) / f.SNAPSHOT).read_text(encoding='utf-8'))['measurements']
            self.assertEqual([x['date'] for x in m], ['2026-11-02', '2026-11-03', '2026-11-04'])
            self.assertEqual(m[-1]['numbers'], {'errors': 9})


def note(root, rel, **fm):
    p = Path(root) / rel; p.parent.mkdir(parents=True, exist_ok=True)
    body = fm.pop('body', '# x\n')
    p.write_text('---\n' + ''.join('%s: %s\n' % kv for kv in fm.items()) + '---\n' + body, encoding='utf-8')
    return p


class BankTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory(); self.addCleanup(self.td.cleanup); self.root = Path(self.td.name)

    def test_old_statuses(self):
        note(self.root, '11-Claims/Old.md', type='claim', status='unresolved', updated="'2026-10-01'")
        note(self.root, '11-Claims/New.md', type='claim', status='unresolved', updated="'2026-11-07'")
        note(self.root, '11-Claims/Assessed.md', type='claim', status='assessed', updated="'2026-10-01'")
        note(self.root, '10-Sources/K — 1/K.md', type='source', status='processed', read_depth='unknown', created="'2026-10-02'")
        note(self.root, '10-Sources/K — 1/Reading-edition.md', type='source_text', status='unprocessed', created="'2026-10-02'")
        note(self.root, '10-Sources/K — 1/Reading-edition 2.md', type='source_text', status='unprocessed', created="'2026-10-02'")
        r = f.old_statuses(self.root, TODAY, 14)
        self.assertEqual(r['numbers'], {'claim status: unresolved': 1, 'source read_depth: unknown': 1})
        self.assertEqual(r['oldest']['claim status: unresolved'][0]['note'], '11-Claims/Old.md')

    def test_dialogue_evidence(self):
        note(self.root, '11-Claims/A.md', type='claim', source_check='unchecked')
        note(self.root, '11-Claims/B.md', type='claim', source_check='checked')
        note(self.root, '34-Conversations/dialogue about x.md', type='conversation', body='[[A]] and [[B|b]] and [[A]]\n')
        note(self.root, '34-Conversations/About y.md', type='conversation', kind='dialogue', body='[[A#Section]]\n')
        note(self.root, '34-Conversations/Ingestion.md', type='conversation', body='[[A]]\n')
        r = f.sparring_evidence(self.root)
        self.assertEqual(r['sparring_logs'], 2); self.assertEqual(r['statements_used'], 2)
        self.assertEqual([(x['statement_list'], x['used_in']) for x in r['unchecked_statements']], [('A', 2)])

    def test_quote_gaps_per_source(self):
        note(self.root, '11-Claims/A.md', type='claim', sources="\n- '[[Source 1]]'")
        v = {'citation_gaps': ['11-Claims/A.md: checked statement without text_citations; use citation_refs.py --quote']}
        self.assertEqual(f.missing_citations(self.root, v), {'in_total': 1, 'per_source': [('Source 1', 1)]})


if __name__ == '__main__':
    unittest.main()
