#!/usr/bin/env python3
"""Bank settings and locale files: keys line up across locales, and the active locale names what types.json allows."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
import testbank
import bank_schema as bs

# These tests check how the locale is resolved, so they do not use the suite's Danish pin.
import os
os.environ.pop(bs.TEST_LOCALE_ENV, None)

ROOT = Path(__file__).resolve().parents[2]


class BankSchemaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / '00-System').mkdir()
        testbank.copy_types(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_real_bank_is_consistent(self):
        self.assertEqual(bs.check(ROOT), [])
        self.assertLessEqual({'da', 'en'}, set(bs.available_locales(ROOT)))  # a new owner may add a language

    def test_bank_without_settings_is_not_set_up_and_has_no_errors(self):
        self.assertFalse(bs.is_set_up(self.root))
        self.assertIsNone(bs.owner(self.root))
        self.assertEqual(bs.check(self.root), [])

    def test_names_follow_the_locale(self):
        # Under the test suite's pinned locale every bank speaks it; the names follow that locale's file.
        bs.write_settings(self.root, 'person-owner', 'en', locales_from=ROOT)
        lang = bs.schema_locale(self.root)
        L = bs.locale(self.root, lang)
        self.assertEqual(bs.folder(self.root, 'sources'), L['folders']['sources'])
        self.assertEqual(bs.value(self.root, 'endorsement', 'provisional'), L['endorsement']['provisional'])
        self.assertEqual(bs.value(self.root, 'statuses', 'confirmed-by-agent', 'tension'), L['statuses']['tension']['confirmed-by-agent'])
        self.assertEqual(bs.heading(self.root, 'counterpoint'), L['headings']['counterpoint'])
        self.assertEqual(bs.key_of(self.root, 'folders', L['folders']['claims']), 'claims')
        self.assertEqual(bs.check(self.root), [])
        # Another locale gives other names: a bank's own settings decide when the suite does not pin one.
        other = next(x for x in bs.available_locales(ROOT) if x != lang)
        self.assertNotEqual(bs.locale(self.root, other)['folders']['sources'], L['folders']['sources'])
        self.assertEqual(bs.folder(self.root, 'sources'), '10-Sources')
        self.assertEqual(bs.value(self.root, 'endorsement', 'provisional'), 'provisional')

    def test_schema_falls_back_to_english_for_a_language_without_locale(self):
        bs.write_settings(self.root, 'person-ejer', 'sv', locales_from=ROOT)
        self.assertEqual(bs.content_language(self.root), 'sv')
        self.assertEqual(bs.schema_locale(self.root), 'en')

    def test_links_in_texts_follow_the_schema_when_the_content_language_differs(self):
        # A Danish bank set up from an English export keeps the English schema; its pages link the English file names.
        bs.write_settings(self.root, 'person-ejer', 'da', 'en', locales_from=ROOT)
        N = bs.Names(self.root)
        self.assertEqual((N.locale, N.words['locale']), ('en', 'da'))
        self.assertIn('[[%s]]' % N.file('overview_opinions'), N.text('nav_see_all_opinions'))
        bs.write_settings(self.root, 'person-ejer', 'da', locales_from=ROOT)
        self.assertIn('[[Holdningsoversigt]]', bs.Names(self.root).text('nav_see_all_opinions'))

    def test_types_json_holds_keys_read_in_the_banks_language(self):
        raw = json.loads((ROOT / bs.TYPES).read_text(encoding='utf-8'))
        self.assertIn('confirmed-by-agent', raw['statuses']['tension'])
        bs.write_settings(self.root, 'person-ejer', 'da', locales_from=ROOT)
        self.assertIn('bekraeftet-af-agent', bs.types(self.root)['statuses']['tension'])
        self.assertEqual(bs.types(self.root)['depth']['located_check_depths'], ['kontekst', 'passage'])
        bs.write_settings(self.root, 'person-ejer', 'en')
        self.assertEqual(bs.check(self.root), [])
        self.assertEqual(bs.types(self.root)['endorsement'], ['provisional', 'confirmed', 'changed'])

    def test_key_without_a_name_is_an_error(self):
        bs.write_settings(self.root, 'person-ejer', 'da', locales_from=ROOT)
        p = self.root / bs.TYPES
        raw = json.loads(p.read_text(encoding='utf-8'))
        raw['statuses']['idea'].append('hibernating')
        p.write_text(json.dumps(raw), encoding='utf-8')
        self.assertTrue(any('has no name for keys' in e for e in bs.check(self.root)))

    def test_missing_key_in_one_locale_is_an_error(self):
        bs.write_settings(self.root, 'person-ejer', 'da', locales_from=ROOT)
        p = self.root / bs.LOCALES / 'en.json'
        data = json.loads(p.read_text(encoding='utf-8'))
        del data['folders']['sources']
        p.write_text(json.dumps(data), encoding='utf-8')
        self.assertTrue(any('keys in folders differ' in e for e in bs.check(self.root)))

    def test_unknown_setting_and_missing_owner_are_errors(self):
        bs.write_settings(self.root, '', 'da', locales_from=ROOT)
        p = self.root / bs.SETTINGS
        data = json.loads(p.read_text(encoding='utf-8'))
        data['colour'] = 'blue'
        p.write_text(json.dumps(data), encoding='utf-8')
        found = ' '.join(bs.check(self.root))
        self.assertIn('owner missing', found)
        self.assertIn('unknown settings', found)

    def test_scripts_in_an_english_bank_follow_english_folder_names(self):
        # A copy of the scripts in a bank with the English schema, as after an export: names come from that bank.
        import subprocess, sys, yaml
        bank = self.root
        shutil.copytree(ROOT / '00-System/scripts', bank / '00-System/scripts', ignore=shutil.ignore_patterns('__pycache__'))
        bs.write_settings(bank, 'person-owner', 'en', locales_from=ROOT)

        def note(rel, meta):
            p = bank / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            base = dict(origin='agent', method='generated', created='2026-11-25', updated='2026-11-25')
            p.write_text('---\n' + yaml.safe_dump({**base, **meta}, allow_unicode=True) + '---\nText.\n', encoding='utf-8')
        note('13-People/Anne.md', dict(id='person-anne', type='person'))
        note('10-Sources/A source — abc123/A source.md', dict(id='source-a', type='source', kind='article'))
        note('36-Projects/Trial/Trial.md', dict(id='project-trial', type='project', kind='bank', status='active'))
        note('36-Projects/Trial/Stray.md', dict(id='claim-stray', type='claim', kind='assertion'))
        note('11-Claims/A claim.md', dict(id='claim-a', type='claim', kind='assertion', status='assessed', sources=['[[A source]]'],
                                          source_check='unchecked', check_depth='none', confidence='low', by=['[[Anne]]'],
                                          domains=['cooking'], method='generated'))
        code = ('import json,source_paths as k,navigation as n,validate as v;'
                'print(json.dumps(dict(sources=[str(p) for p in k.source_notes(".")],folder=k.source_folder("X","x"),'
                'nodes=sorted(n.Bank(".").nodes),projects=v.PROJECT_FOLDERS,career=v.career_folder("career_term","role"),'
                'status=n.STATUS,read=n.READ_DEPTH,unknown=__import__("create_source_note").UNKNOWN,'
                'queue=__import__("queue_source").FOLDER_VALUE,kinds=list(__import__("projects").KINDS),'
                'archive=str(__import__("projects").ARCHIVE),confidence=__import__("statements").CONFIDENCE,'
                'claim=[e for e in v.validate(__import__("pathlib").Path("."))["errors"] if e.startswith("A claim.md")])))')
        out = subprocess.run([sys.executable, '-c', code], cwd=bank, capture_output=True, text=True, encoding='utf-8',
                             env={'PYTHONPATH': str(bank / '00-System/scripts'), 'PATH': '/usr/bin:/bin'})
        self.assertEqual(out.returncode, 0, out.stderr)
        got = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertEqual(got['sources'], ['10-Sources/A source — abc123/A source.md'])
        self.assertTrue(got['folder'].startswith('10-Sources/X — '))
        self.assertIn('Stray', got['nodes'])
        self.assertEqual(got['projects'], ['36-Projects', '99-Archive/Projects'])
        self.assertEqual(got['career'], '40-Career/Terms/Roles')
        self.assertEqual(got['queue'], '01-Inbox/Queue')
        self.assertEqual(got['unknown'], 'unknown')
        self.assertEqual(got['status']['confirmed-by-agent'], 'confirmed by agent')  # display words in the content language
        self.assertEqual(got['read']['main-text'], 'the main text')
        self.assertEqual(got['kinds'], ['text', 'dialogue', 'bank', 'experiment'])
        self.assertEqual(got['archive'], '99-Archive/Projects')
        self.assertEqual(got['confidence'], ['unassessed', 'low', 'moderate', 'high'])
        self.assertEqual(got['claim'], [])  # English values (assertion, assessed, unchecked, none, low, generated) are valid

    def test_shared_schema_has_no_owner(self):
        self.assertNotIn('owner', json.loads((ROOT / bs.TYPES).read_text(encoding='utf-8')))


    def test_template_sets_must_match(self):
        bs.write_settings(self.root, 'person-owner', 'en', locales_from=ROOT)
        out = testbank.copy_template_sets(self.root)
        self.assertEqual(bs.check_templates(self.root), [])
        # The other set holds the other locale's names; a value or heading from the wrong locale is found.
        other = next(x for x in bs.available_locales(ROOT) if x != bs.schema_locale(self.root))
        O = bs.locale(self.root, other)
        claim = out / other / (O['files']['template'] + ' – claim.md')
        unresolved, scope = O['statuses']['claim']['unresolved'], O['headings']['scope']
        text = claim.read_text(encoding='utf-8')
        self.assertIn('status: ' + unresolved, text)
        claim.write_text(text.replace('status: ' + unresolved, 'status: x-unknown').replace('## ' + scope, '## Not a heading'), encoding='utf-8')
        (out / other / (O['files']['template'] + ' – topic.md')).unlink()
        errors = bs.check_templates(self.root)
        self.assertTrue(any('claim: status' in e for e in errors), errors)
        self.assertTrue(any("heading 'Not a heading'" in e for e in errors), errors)
        self.assertTrue(any('topic is in only one' in e for e in errors), errors)

if __name__ == '__main__':
    unittest.main()
