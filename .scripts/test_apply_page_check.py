#!/usr/bin/env python3
"""apply_page_check.py: a page-check specification applied to a raw package."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from apply_page_check import SpecError, apply_changes, apply_specs, kept_suggestions, load_specs
from pdf_three_layers import apply_review
from text_check import digest
import bank_schema
from bank_schema import term

N = bank_schema.names()
UNKNOWN = N.field('marker', 'unknown')
CHECKED, PARTLY, NOT_RECHECKED = term('checked'), term('partly-checked'), term('not-rechecked')

SCRIPT = Path(__file__).with_name('apply_page_check.py')
BODY = 'Ordinary body text with names and numbers that stand on the page. ' * 5
RAW1 = 'Running head 2026\n\n' + BODY + '\n\nTom &amp; Jerry say\u00a0no.\n'
RAW2 = BODY + '\n\nThe second page ends here.\n'
COMMON = dict(reviewer='Tester', date='2026-12-05', agent='Tester', model=UNKNOWN, model_version=UNKNOWN, model_id=UNKNOWN)


def package(folder, pages=(RAW1, RAW2)):
    """An invented raw package with a review file as pdf_postprocess.py writes it."""
    bundle = Path(folder) / 'package'
    (bundle / 'docling-pages').mkdir(parents=True)
    reviews = {}
    for p, raw in enumerate(pages, 1):
        (bundle / f'docling-pages/{p:03d}-reading.txt').write_bytes(raw.encode('utf-8'))
        reviews[str(p)] = dict(source_sha256='s' * 64, page=p, raw_file=f'docling-pages/{p:03d}-reading.txt',
            raw_text_sha256=digest(raw), reading_file=f'docling-pages/{p:03d}' + term('-checked.txt'), reading_sha256=digest(raw),
            status=NOT_RECHECKED, reviewer=UNKNOWN, date=None, agent=UNKNOWN, model=UNKNOWN,
            model_version=UNKNOWN, model_id=UNKNOWN, observations=[], seen_as=None, image_needed=None,
            issues=['Machine item: not rechecked.'], changes=[], preserved_metadata=['Running head 2026'] if p == 1 else [])
    reviews['1']['changes'] = [dict(before='&amp;', after='&', reason='Machine proposal R1: HTML entity.'),
                               dict(before='Tom', after='Tim', reason='Machine proposal: wrong.')]
    (bundle / 'bundle.json').write_text(json.dumps(dict(format='docling-bank-input-v1', source_sha256='s' * 64,
        total_pages=len(pages), artifacts={})), encoding='utf-8')
    check = Path(folder) / 'check.json'
    check.write_text(json.dumps(reviews), encoding='utf-8')
    return bundle, check


def spec_file(folder, name, pages, common=COMMON):
    path = Path(folder) / name
    path.write_text(json.dumps(dict(common=common, pages=pages), ensure_ascii=False), encoding='utf-8')
    return path


PAGE1 = dict(seen_as=term('text'), observations=['Compared with the text layer; the names Tom and Jerry match.'], status=CHECKED,
             drop_suggestions=[2], changes=[dict(before='Running head 2026\n\n', after='', reason='Repeated running head, kept as metadata.')])
PAGE2 = dict(seen_as=term('text'), observations=['Compared with the text layer; the last line is included.'], status=CHECKED)


class ApplyTests(unittest.TestCase):
    def test_full_run_gives_a_review_the_contract_accepts(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle, check = package(tmp)
            spec = spec_file(tmp, 'spec.json', {'1': PAGE1, '2': PAGE2})
            reviews, texts, counts, errors = apply_specs(bundle, check, [spec])
            self.assertEqual(errors, [])
            self.assertEqual(texts['1'], BODY + '\n\nTom & Jerry say\u00a0no.\n')
            self.assertEqual(counts['1'], dict(kept_suggestions=1, dropped_suggestions=1, own_changes=1, machine_items_replaced=1))
            # the hash is of the exact text, without trimming, and publication's contract replays the changes
            self.assertEqual(reviews['1']['reading_sha256'], digest(texts['1']))
            text, changes, status, issues = apply_review(RAW1, reviews['1'], 's' * 64, digest(RAW1), 1)
            self.assertEqual((text, status, issues, len(changes)), (texts['1'], CHECKED, [], 2))
            self.assertEqual(reviews['1']['preserved_metadata'], ['Running head 2026'])
            self.assertEqual(reviews['2']['changes'], [])
            # the raw package is untouched
            self.assertEqual((bundle / 'docling-pages/001-reading.txt').read_bytes(), RAW1.encode('utf-8'))

    def test_before_text_must_stand_exactly_once(self):
        with self.assertRaisesRegex(SpecError, '2 times'):
            apply_changes('a b a', [dict(before='a', after='c', reason='r')], 1)
        with self.assertRaisesRegex(SpecError, '0 times'):
            apply_changes('a b a', [dict(before='x', after='c', reason='r')], 1)
        with self.assertRaisesRegex(SpecError, 'reason'):
            apply_changes('a b', [dict(before='a', after='c', reason=' ')], 1)
        with self.assertRaisesRegex(SpecError, 'empty before'):
            apply_changes('a b', [dict(before='', after='c', reason='r')], 1)
        self.assertEqual(apply_changes('', [dict(before='', after='The whole page.', reason='Read on the page image.')], 1), 'The whole page.')
        # changes are applied in order: the second sees the result of the first
        self.assertEqual(apply_changes('a b', [dict(before='a', after='b', reason='r'), dict(before='b b', after='c', reason='r')], 1), 'c')

    def test_hard_space_is_named(self):
        with self.assertRaisesRegex(SpecError, 'U\\+00A0'):
            apply_changes(RAW1, [dict(before='say no', after='say yes', reason='r')], 1)
        with self.assertRaisesRegex(SpecError, 'U\\+00AD'):
            apply_changes('through\u00ad out', [dict(before='through out', after='throughout', reason='r')], 1)

    def test_dropped_proposal_reopens_a_solved_find(self):
        """a find the proposals solved is named again when its proposal is dropped and the word still stands."""
        raw = BODY + '\n\nSixty percentmaking was the answer.\n'
        find = N.text('page_compare_issue_word', item=N.text('page_compare_word_error', docling='percentmaking', layer='percent making'))
        page = dict(seen_as=term('text'), observations=['Compared with the text layer.'], status=CHECKED)

        def run(extra):
            with tempfile.TemporaryDirectory() as tmp:
                bundle, check = package(tmp, pages=(raw,))
                data = json.loads(check.read_text(encoding='utf-8'))
                data['1']['changes'] = [dict(before='percentmaking', after='percent—making', reason='Machine proposal R2.'),
                                        dict(before='Sixty', after='Sixty ', reason='Machine proposal: wrong.')]
                data['1']['preserved_metadata'] = []
                data['1']['postprocessing'] = dict(page_compare=dict(solved_by_suggestions=[find]))
                check.write_text(json.dumps(data), encoding='utf-8')
                spec = spec_file(tmp, 'spec.json', {'1': dict(page, **extra)})
                reviews, texts, counts, errors = apply_specs(bundle, check, [spec])
                self.assertEqual(errors, [])
                return counts['1'].get('reopened_finds', [])

        self.assertEqual(run({}), [])                                  # the proposal is kept: still solved
        self.assertEqual(run(dict(drop_suggestions=[2])), [])          # another proposal is dropped
        reopened = run(dict(drop_suggestions=[1]))
        self.assertEqual([r['find'] for r in reopened], [find])
        self.assertEqual(reopened[0]['dropped_before'], 'percentmaking')
        self.assertEqual(len(run(dict(drop_suggestions='all'))), 1)
        # corrected by hand instead: the before-text no longer stands, so nothing is open
        own = [dict(before='percentmaking', after='percent – making', reason='Corrected from the page image.')]
        self.assertEqual(run(dict(drop_suggestions=[1], changes=own)), [])
        # written as an open item: not repeated
        self.assertEqual(run(dict(drop_suggestions=[1], status=PARTLY, seen_as=term('image'),
                                  issues=['»percentmaking« must be checked on the page image.'])), [])

    def test_publication_contract_explains_its_refusals(self):
        """the contract's refusal names the change and the count, and says what the hash is computed from."""
        base = dict(source_sha256='s' * 64, raw_text_sha256=digest('a\u00a0b a\u00a0c'), page=1, reviewer='Tester', date='2026-12-05')
        twice = dict(base, changes=[dict(before='a\u00a0', after='a ', reason='Hard space.')], reading_sha256='x')
        with self.assertRaisesRegex(ValueError, 'change 1 stands 2 times.*U\\+00A0'):
            apply_review('a\u00a0b a\u00a0c', twice, 's' * 64, base['raw_text_sha256'], 1)
        trimmed = dict(base, changes=[], reading_sha256=digest('a\u00a0b a\u00a0c'.strip() + '\n'))
        with self.assertRaisesRegex(ValueError, 'no spaces or line breaks trimmed'):
            apply_review('a\u00a0b a\u00a0c', trimmed, 's' * 64, base['raw_text_sha256'], 1)

    def test_drop_suggestions(self):
        suggestions = [dict(before='a', after='b'), dict(before='c', after='d')]
        self.assertEqual(kept_suggestions(suggestions, ['c'], 1), suggestions[:1])
        self.assertEqual(kept_suggestions(suggestions, 'all', 1), [])
        self.assertEqual(kept_suggestions(suggestions, [], 1), suggestions)
        for wrong in ([3], ['does not exist'], [1, 'a'], [0], [True]):
            with self.assertRaises(SpecError):
                kept_suggestions(suggestions, wrong, 1)

    def test_whole_page_and_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle, check = package(tmp)
            new = BODY + '\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n'
            page = dict(PAGE2, whole_page=dict(after=new, reason='The page rebuilt in columns from the page image.'),
                        changes=[dict(before='| 1 | 2 |', after='| 1 | 3 |', reason='The number read on the page image.')],
                        drop_metadata='all', preserved_metadata=['Printed 05.12.2026'], seen_as=term('image'))
            spec = spec_file(tmp, 'spec.json', {'1': page})
            reviews, texts, counts, errors = apply_specs(bundle, check, [spec], partial=True)
            self.assertEqual(errors, [])
            self.assertEqual(list(reviews), ['1'])
            self.assertEqual(texts['1'], new.replace('| 1 | 2 |', '| 1 | 3 |'))
            self.assertEqual(reviews['1']['changes'][0]['before'], RAW1)
            self.assertEqual(reviews['1']['preserved_metadata'], ['Printed 05.12.2026'])
            self.assertEqual(counts['1']['dropped_suggestions'], 2)

    def test_contract_errors_are_reported_and_all_pages_are_tried(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle, check = package(tmp)
            bad1 = dict(PAGE1, issues=['The table is not read.'])  # checked with an open item
            bad2 = dict(PAGE2, changes=[dict(before='does not exist', after='', reason='r')])
            reviews, texts, counts, errors = apply_specs(bundle, check, [spec_file(tmp, 's.json', {'1': bad1, '2': bad2})])
            self.assertEqual(len(errors), 2)
            self.assertIn('Page 1', errors[0])
            self.assertIn('Page 2, change 1', errors[1])
            # a partly checked page must be seen as an image (pdf_contract.seen_errors)
            partly = dict(PAGE2, status=PARTLY, issues=['The table is not read.'])
            errors = apply_specs(bundle, check, [spec_file(tmp, 't.json', {'2': partly})], partial=True)[3]
            self.assertTrue(any('must be seen as an image' in e for e in errors))

    def test_stale_review_file_and_missing_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle, check = package(tmp)
            spec = spec_file(tmp, 'spec.json', {'1': PAGE1})
            with self.assertRaisesRegex(SpecError, 'page 2'):
                apply_specs(bundle, check, [spec])
            (bundle / 'docling-pages/001-reading.txt').write_text(RAW1 + 'changed', encoding='utf-8')
            errors = apply_specs(bundle, check, [spec], partial=True)[3]
            self.assertTrue(any('not made from this raw package' in e for e in errors))
            with self.assertRaisesRegex(SpecError, 'does not have'):
                apply_specs(bundle, check, [spec_file(tmp, 'x.json', {'9': PAGE2})], partial=True)

    def test_specification_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = spec_file(tmp, 'a.json', {'1': PAGE1})
            b = spec_file(tmp, 'b.json', {'2': PAGE2})
            self.assertEqual(sorted(load_specs([a, b])), ['1', '2'])
            self.assertEqual(load_specs([a])['1']['reviewer'], 'Tester')
            with self.assertRaisesRegex(SpecError, 'more than one'):
                load_specs([a, spec_file(tmp, 'c.json', {'1': PAGE2})])
            with self.assertRaisesRegex(SpecError, 'unknown fields'):
                load_specs([spec_file(tmp, 'd.json', {'1': dict(PAGE2, remove_proposals=[1])})])
            with self.assertRaisesRegex(SpecError, 'page number'):
                load_specs([spec_file(tmp, 'e.json', {'01': PAGE2})])
            with self.assertRaisesRegex(SpecError, 'common'):
                load_specs([spec_file(tmp, 'f.json', {'1': PAGE2}, common=dict(status=CHECKED))])

    def test_identity_from_actor_and_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle, check = package(tmp)
            spec = spec_file(tmp, 'spec.json', {'2': PAGE2}, common={})
            errors = apply_specs(bundle, check, [spec], partial=True)[3]
            self.assertTrue(any('reviewer is missing' in e for e in errors))
            actor = dict(agent='Claude', model=UNKNOWN, model_version=UNKNOWN, model_id=UNKNOWN, log='[[Log]]')
            reviews, _, _, errors = apply_specs(bundle, check, [spec], actor=actor, date='2026-12-05', partial=True)
            self.assertEqual(errors, [])
            self.assertEqual((reviews['2']['reviewer'], reviews['2']['date']), ('Claude', '2026-12-05'))


class CommandTests(unittest.TestCase):
    def run_script(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True, encoding='utf-8')

    def test_writes_review_file_and_pages_and_nothing_on_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle, check = package(tmp)
            out = Path(tmp) / 'out' / term('page-check.json')
            bad = spec_file(tmp, 'bad.json', {'1': PAGE1, '2': dict(PAGE2, changes=[dict(before='x', after='', reason='r')])})
            r = self.run_script(bundle, '--reviews', check, '--spec', bad, '--out', out)
            self.assertEqual(r.returncode, 1)
            self.assertFalse(json.loads(r.stdout)['ok'])
            self.assertFalse(out.parent.exists())
            good = spec_file(tmp, 'good.json', {'1': PAGE1, '2': PAGE2})
            r = self.run_script(bundle, '--reviews', check, '--spec', good, '--out', out)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            result, reviews = json.loads(r.stdout), json.loads(out.read_text(encoding='utf-8'))
            self.assertEqual(set(reviews), {'1', '2'})
            page = Path(result['pages']['1']['text_file'])
            self.assertEqual(page.name, '001' + term('-checked.txt'))
            self.assertEqual(digest(page.read_bytes().decode('utf-8')), reviews['1']['reading_sha256'])
            # an earlier result is not overwritten without --overwrite
            self.assertEqual(self.run_script(bundle, '--reviews', check, '--spec', good, '--out', out).returncode, 2)
            self.assertEqual(self.run_script(bundle, '--reviews', check, '--spec', good, '--out', out, '--overwrite').returncode, 0)

    def test_partial_writes_no_review_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle, check = package(tmp)
            spec = spec_file(tmp, 'mine.json', {'2': PAGE2})
            pages = Path(tmp) / 'trial'
            r = self.run_script(bundle, '--reviews', check, '--spec', spec, '--partial', '--pages-dir', pages)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual([p.name for p in pages.iterdir()], ['002' + term('-checked.txt')])
            self.assertEqual(self.run_script(bundle, '--reviews', check, '--spec', spec, '--partial', '--out', Path(tmp) / 'x.json').returncode, 2)
            self.assertEqual(self.run_script(bundle, '--reviews', check, '--spec', spec).returncode, 2)


if __name__ == '__main__':
    unittest.main()
