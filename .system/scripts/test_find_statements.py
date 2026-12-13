#!/usr/bin/env python3
"""The find-statements block: groups of alternatives, the opposite statement, stems and scoping."""
import json, os, re, tempfile, unittest
from pathlib import Path
from unittest import mock
import yaml
import bank_schema
import find_statements as fu

N = bank_schema.names()
CLAIMS, OPINIONS, SOURCES, TOPICS, OWN_WORDS = (N.folder(k) for k in ('claims', 'opinions', 'sources', 'topics', 'own_words'))
LOCATION = '## %s\n\nChecked against p. 4 of the original.' % N.heading('source_check')
# Stemming only exists for a content language with an inflection pattern; English has none, so the stem tests use the
# Danish pattern from the Danish locale file, and their words are Danish on purpose.
DANISH_INFLECTION = re.compile(bank_schema.locale(bank_schema.SYSTEM_ROOT, 'da')['patterns']['inflection'], re.I)


def note(root, folder, name, meta, body='Text.'):
    meta = dict(dict(id='note-' + name.lower().replace(' ', '-'), origin='agent', method=N.value('values', 'generated', 'method'),
                     created='2026-11-07', updated='2026-11-07', domains=['cooking']), **meta)
    (root / folder).mkdir(parents=True, exist_ok=True)
    (root / folder / f'{name}.md').write_text('---\n' + yaml.safe_dump(meta, allow_unicode=True) + '---\n' + body + '\n', encoding='utf-8')


def claim(**extra):
    d = dict(type='claim', kind=N.value('kinds', 'assertion', 'claim'), status=N.value('statuses', 'assessed', 'claim'),
             sources=['[[Source]]'], source_check=N.value('values', 'checked', 'source_check'), confidence=N.value('values', 'low', 'confidence'))
    d.update(extra)
    return d


class FindStatementsTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup); self.root = Path(td.name)
        note(self.root, CLAIMS, 'Patience makes gardeners better', claim(check_depth=N.value('depth', 'context', 'check_depth')), LOCATION + '\n\nPatient gardeners.')
        note(self.root, CLAIMS, 'Compassion helps teams', claim(check_depth='passage'), 'Gardeners and compassion.')
        note(self.root, CLAIMS, 'Cynicism works', claim(), 'Cynical bosses do well.')
        note(self.root, CLAIMS, 'Something about coffee', claim(topics=['[[Gardener meetings]]']), 'Coffee in the office.')
        note(self.root, OPINIONS, 'Patience matters', dict(type='opinion', kind=N.value('kinds', 'opinion', 'opinion'), origin=N.value('values', 'own', 'origin'),
                                                       endorsement=N.value('endorsement', 'provisional'), topics=['[[Gardener meetings]]']), 'Patience.')
        note(self.root, SOURCES, 'Source about patience', dict(type='source', kind=N.value('kinds', 'article', 'source'),
                                                              status=N.value('statuses', 'processed', 'source')), 'Patience.')
        note(self.root, TOPICS, 'Gardener meetings', dict(type='topic', kind=N.value('kinds', 'subdomain', 'topic'), keywords=['patience']))

    def path_list(self, res):
        return {Path(r['path']).stem for r in res['results']}

    def test_alternatives_and_english_terms(self):
        res = fu.find(['patience|compassion'], root=self.root, rebuild=True)
        self.assertEqual(self.path_list(res), {'Patience makes gardeners better', 'Compassion helps teams', 'Patience matters'})
        self.assertEqual(res['keyword_hits']['compassion'], 1)

    def test_opposite_counts_as_group(self):
        res = fu.find(['patience'], opposite_concept='cynic', root=self.root)
        rows = {Path(r['path']).stem: r for r in res['results']}
        self.assertTrue(rows['Cynicism works']['opposite'])
        self.assertFalse(rows['Patience makes gardeners better']['opposite'])

    def test_system_words_do_not_match(self):
        # 'check' matched every statement via '## Source check', the type line and source_check.
        note(self.root, CLAIMS, 'Trust', claim(), '[[README|Start]] › x · **Assertion · source check**\n\n## %s\n\nTrust.\n\n## Navigation\n\ncheck' % N.heading('source_check'))
        self.assertNotIn('Trust', self.path_list(fu.find(['check'], root=self.root, rebuild=True)))

    def test_all_terms_required_by_default(self):
        # 'Patience matters' has 'gardener' in its metadata (the topic Gardener meetings), so it counts.
        res = fu.find(['patience|compassion', 'gardener'], root=self.root)
        self.assertEqual(self.path_list(res), {'Patience makes gardeners better', 'Compassion helps teams', 'Patience matters'})
        self.assertEqual(self.path_list(fu.find(['patience|compassion', 'office'], root=self.root)), set())
        self.assertIn('Something about coffee', self.path_list(fu.find(['patience|compassion', 'office'], at_least_groups=1, root=self.root)))

    def test_subdomain_alone_does_not_match(self):
        self.assertNotIn('Something about coffee', self.path_list(fu.find(['patience'], root=self.root)))

    def test_scoping_owner_depth_and_exclude(self):
        res = fu.find(['patience'], exclude=[CLAIMS + '/Patience makes gardeners better.md'], root=self.root)
        rows = {Path(r['path']).stem: r for r in res['results']}
        self.assertNotIn('Source about patience', rows)  # sources are not statements
        self.assertNotIn('Patience makes gardeners better', rows)
        self.assertTrue(rows['Patience matters']['owned_by_owner'])
        self.assertEqual({Path(r['path']).stem for r in fu.find(['patience'], root=self.root)['results'] if r['owned_by_owner']}, {'Patience matters'})

    def test_own_origin_and_own_words_count_as_the_owners(self):
        note(self.root, OPINIONS, 'Patience without endorsement', dict(type='opinion', kind=N.value('kinds', 'opinion', 'opinion'),
                                                                      origin=N.value('values', 'own', 'origin')), 'Patience.')
        note(self.root, OWN_WORDS, 'Patience in own words', dict(type='own_words'), 'Patience.')
        res = fu.find(['patience'], folder_list=[OPINIONS, OWN_WORDS], root=self.root, rebuild=True)
        rows = {Path(r['path']).stem: r for r in res['results']}
        self.assertTrue(rows['Patience without endorsement']['owned_by_owner'])
        self.assertTrue(rows['Patience in own words']['owned_by_owner'])
        self.assertIn('Source about patience', self.path_list(fu.find(['patience'], folder_list=fu.search.NOTE_FOLDERS, root=self.root)))

    def test_no_findings_gives_log_line(self):
        res = fu.find(['blockchain'], root=self.root)
        self.assertEqual(res['results'], [])
        self.assertIn('No statements found in ' + CLAIMS, res['no_hits'])

    def test_stem(self):
        # Danish on purpose: the Danish inflection pattern (see DANISH_INFLECTION).
        with mock.patch.object(fu, 'INFLECTION', DANISH_INFLECTION):
            self.assertEqual(fu.stem_word('tilliden'), 'tillid')
            self.assertEqual(fu.stem_word('ledelsen'), 'ledels')
            self.assertIsNone(fu.stem_word('mod'))
            self.assertIsNone(fu.stem_word('psykologisk tryghed'))

    def test_short_stem_is_left_out_and_listed(self):
        # a four-letter stem (stilhed -> stil) is another word and hit hundreds of notes.
        # Danish on purpose: the Danish inflection pattern (see DANISH_INFLECTION).
        note(self.root, CLAIMS, 'Stilhed giver ro', claim(), 'Stilheden virker.')
        note(self.root, CLAIMS, 'Skrivestil betyder noget', claim(), 'En stil.')
        with mock.patch.object(fu, 'INFLECTION', DANISH_INFLECTION):
            res = fu.find(['stilhed', 'tilliden'], at_least_groups=1, root=self.root, rebuild=True)
            self.assertEqual(self.path_list(res), {'Stilhed giver ro'})
            self.assertEqual(res['stems_left_out'], [{'stem': 'stil', 'of': 'stilhed'}])
            self.assertIn('--short-stems', res['stems_left_out_note'])
            self.assertNotIn('stil', res['keyword_hits'])
            self.assertEqual(res['groups'][1]['origin']['tillid'], 'stem of tilliden')  # a stem of five or more is still added
            wide = fu.find(['stilhed'], root=self.root, short_stems=True)
            self.assertEqual(self.path_list(wide), {'Stilhed giver ro', 'Skrivestil betyder noget'})
            self.assertEqual(wide['stems_left_out'], [])
            self.assertIsNone(wide['stems_left_out_note'])
            # a short stem the agent writes itself is searched for and not listed as left out
            self.assertEqual(fu.find(['stilhed|stil'], root=self.root)['stems_left_out'], [])

    def test_short_and_broad_words_are_named(self):
        # a short word (»art«) matched inside other words (»smart«).
        note(self.root, CLAIMS, 'Art takes practice', claim(), 'Art is a habit.')
        note(self.root, CLAIMS, 'Smart pruning', claim(), 'A model.')
        res = fu.find(['art'], root=self.root, rebuild=True)
        self.assertEqual(self.path_list(res), {'Art takes practice', 'Smart pruning'})
        self.assertEqual([(b['word'], b['hits']) for b in res['broad_words']], [('art', 2)])
        self.assertIn('--whole-word', res['broad_words_note'])
        whole = fu.find(['art'], root=self.root, whole_words=['Art'])
        self.assertEqual(self.path_list(whole), {'Art takes practice'})
        self.assertEqual(whole['broad_words'], [])
        self.assertEqual(whole['whole_words'], ['art'])
        with self.assertRaises(SystemExit):
            fu.find(['art'], root=self.root, whole_words=['model'])
        # a long word that hits more than a fifth of the notes searched is named too; a narrow one is not
        res = fu.find(['patience|coffee'], root=self.root)
        self.assertEqual([b['word'] for b in res['broad_words']], ['patience'])
        self.assertEqual(res['searched'], 7)

    def test_stem_follows_the_content_language(self):
        # Danish endings made English words into other words (planet -> plan, listen -> list).
        # The test suite sets BANK_TEST_LOCALE, which overrides every bank's language, so it is removed here.
        env = {k: v for k, v in os.environ.items() if k != 'BANK_TEST_LOCALE'}
        with tempfile.TemporaryDirectory() as t, mock.patch.dict(os.environ, env, clear=True):
            for lang, want in (('da', 'plan'), ('en', None), ('fr', None)):  # no French locale file: English display words
                root = Path(t) / lang
                (root / '00-Settings').mkdir(parents=True)
                (root / '00-Settings/bank.json').write_text(json.dumps(dict(content_language=lang, schema_locale='en')), encoding='utf-8')
                pattern = bank_schema.names(root).pattern('inflection')
                with mock.patch.object(fu, 'INFLECTION', pattern):
                    self.assertEqual(fu.stem_word('planet'), want, lang)
                    if want is None:
                        self.assertEqual([w for w in ('listen', 'budget', 'children', 'written', 'leader') if fu.stem_word(w)], [], lang)


if __name__ == '__main__':
    unittest.main()
