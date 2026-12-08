#!/usr/bin/env python3
"""export_bank.py copies the system layer and nothing of the owner or the bank's content."""
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path
import bank_schema
import export_bank
import render_locale
import testbank

ROOT = Path(__file__).resolve().parents[1]


class ExportBank(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dest = Path(cls.tmp.name) / 'blank'
        r = subprocess.run([sys.executable, str(ROOT / '.scripts/export_bank.py'), '--root', str(ROOT), '--dest', str(cls.dest), '--working-tree'],
                           capture_output=True, text=True, env=testbank.without_test_locale())
        cls.result = r

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_export_succeeds_without_traces(self):
        # A note can get the name of an ordinary word at any time. It stops an export until it is judged, but never a commit.
        result = json.loads(self.result.stdout)
        self.assertEqual(self.result.returncode, 1 if result['name_finds'] else 0, self.result.stdout + self.result.stderr)
        self.assertEqual(result['finds'], [])
        if any((ROOT / p).is_file() for p in result['excluded']):  # an exported bank has neither the scripts nor their texts
            self.assertGreater(result['texts_dropped'], 0)

    def test_only_the_system_layer(self):
        d = self.dest
        for kept in ('.scripts/setup_bank.py', '.claude/skills/set-up-bank/SKILL.md', '.githooks/pre-commit', 'AGENTS.md',
                     '00-System/Ontology.md', '00-System/schema/en.json', '00-System/types.json', '00-System/export.json'):
            self.assertTrue((d / kept).is_file(), kept)
        for never in ('00-System/bank.json', '00-System/Purpose.md', '00-System/Voice.md', '.agents', '.archive', bank_schema.term('.local')):
            self.assertFalse((d / never).exists(), never)
        tops = {p.name for p in d.iterdir()}
        self.assertLessEqual(tops, {'.scripts', '.claude', '.githooks', '00-System', '90-Skabeloner', '90-Templates',
                                    'AGENTS.md', 'CLAUDE.md', 'README.md', 'LICENSE', '.gitignore', '.gitattributes'})
        self.assertEqual({p.name for p in (d / '00-System').iterdir() if p.is_file()} & {'Forbedringer.md', 'Systembeslutninger.md',
                         'Kurateringsstatus.md', 'Domaener.md', 'Journal.md'}, set())

    def test_guide_licence_and_version(self):
        # A person reads the guide before the first start: what the brain needs, every skill and the modules.
        d, result = self.dest, json.loads(self.result.stdout)
        guide = (d / 'README.md').read_text(encoding='utf-8')
        self.assertTrue(guide.startswith(export_bank.GUIDE_MARK))
        for needed in ('Python 3.9', 'PyYAML', 'Git', '`set-up-bank`', 'MIT'):
            self.assertIn(needed, guide)
        for skill in (d / '.claude/skills').iterdir():
            self.assertIn('| `%s` | ' % skill.name, guide)
        spec = json.loads((ROOT / '.scripts/export_list.json').read_text(encoding='utf-8'))
        self.assertEqual(set(result['modules']), set(spec['modules']))
        self.assertTrue(all(result['modules'].values()))
        self.assertIn('| `journal` | journal | ', guide)
        self.assertIn('| `set-up-bank` | core | ', guide)
        licence = (d / 'LICENSE').read_text(encoding='utf-8')
        self.assertTrue(licence.startswith('MIT License'))
        self.assertIn(spec['licence_holder'], licence)
        meta = json.loads((d / '00-System/export.json').read_text(encoding='utf-8'))
        self.assertRegex(meta['version'], r'^\d{4}-\d\d-\d\d\.[0-9a-f]{8}$')
        self.assertEqual(meta['version'], result['version'])
        self.assertIn('Version %s.' % meta['version'], guide)
        if spec.get('title'):
            # Setup proposes the folder '<first name>-<title>', and the README names the same pattern.
            self.assertEqual(meta['title'], spec['title'])
            self.assertIn('`<first name>-%s`' % spec['title'].lower(), guide)
        if spec.get('repository'):
            # One text to paste into an agent installs the brain from its public repository; the copy names no repository
            # of its own, so a new bank that exports again names its own.
            self.assertIn('```text\nInstall the knowledge bank from %s for me:' % spec['repository'], guide)
            self.assertEqual(meta['repository'], spec['repository'])
            self.assertEqual(json.loads((d / '.scripts/export_list.json').read_text(encoding='utf-8'))['repository'], '')

    def test_trial_name_occurs_nowhere_in_the_copy(self):
        # the trial owner is invented by the script, so the trial bank's scan never finds it in the system layer.
        import random
        import export_bank
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / 'a.md').write_text('Bado and kelu are taken.', encoding='utf-8')
            name = export_bank.trial_name(folder, random.Random(1))
            self.assertRegex(name, r'^[A-Z][a-z]+ [A-Z][a-z]+$')
            for part in name.split():
                self.assertNotIn(part.casefold(), 'bado and kelu are taken.')
            export_bank.SYLLABLES, old = ('ba', 'do'), export_bank.SYLLABLES
            try:
                (folder / 'b.md').write_text(' '.join(a + b + c for a in 'bd' for b in 'ao' for c in ('ba', 'do', 'bado', 'doba')), encoding='utf-8')
                (folder / 'c.md').write_text('babababa dododo badoba dobado bababa dodoba badodo dobaba', encoding='utf-8')
                with self.assertRaises(export_bank.ExportError):
                    export_bank.trial_name(folder, random.Random(1), tries=20)
            finally:
                export_bank.SYLLABLES = old

    def test_module_line_that_matches_nothing_stops_the_export(self):
        spec = json.loads((ROOT / '.scripts/export_list.json').read_text(encoding='utf-8'))
        spec['modules']['journal']['files'].append('.scripts/gone.py')
        path, original = ROOT / '.scripts/export_list.json', (ROOT / '.scripts/export_list.json').read_bytes()
        import unittest.mock
        real = Path.read_text
        fake = lambda self, *a, **k: json.dumps(spec) if self == path else real(self, *a, **k)
        with unittest.mock.patch.object(Path, 'read_text', fake):
            with self.assertRaisesRegex(export_bank.ExportError, 'gone.py'):
                export_bank.selection(ROOT)
        self.assertEqual(path.read_bytes(), original)

    def test_search_synonyms_stay_in_the_bank(self):
        # The synonyms show what a bank is about, and the scan for names cannot find that.
        self.assertFalse((self.dest / '00-System/search-synonyms.json').exists())
        r = subprocess.run([sys.executable, '-c', 'import json, search; print(json.dumps(search.SYNONYMS))'], cwd=self.dest / '.scripts',
                           capture_output=True, text=True, env=testbank.without_test_locale())
        self.assertEqual((r.returncode, r.stdout.strip()), (0, '{}'), r.stderr)
        own = ROOT / '00-System/search-synonyms.json'
        words = list(json.loads(own.read_text(encoding='utf-8'))) if own.exists() else []
        text = (self.dest / '.scripts/search.py').read_text(encoding='utf-8')
        self.assertEqual([w for w in words if w in text], [])

    def test_shown_in_english(self):
        d = self.dest
        self.assertEqual((d / 'AGENTS.md').read_text(encoding='utf-8').splitlines()[0], '# ' + export_bank.BLANK_TITLE)
        meta = json.loads((d / '00-System/export.json').read_text(encoding='utf-8'))
        if meta['source_locale'] != 'en':  # shown in English, with the places of the names kept for setup
            self.assertEqual(meta['shown_locale'], 'en')
            self.assertTrue((d / '90-Templates').is_dir())
            self.assertEqual([p.name for p in d.iterdir() if p.name.startswith('90-')], ['90-Templates'])
            self.assertNotIn('source_text', meta)
            entry = meta['rendered']['AGENTS.md']
            text = (d / 'AGENTS.md').read_text(encoding='utf-8')
            self.assertEqual(hashlib.sha256(text.encode('utf-8')).hexdigest(), entry['sha256'])
            # Putting the names back in the source locale gives the bank's own names.
            back = render_locale.replay(d, text, entry['places'], meta['source_locale'], 'en')
            own = bank_schema.locale(d, meta['source_locale'])
            self.assertIn(own['folders']['templates'], back)
            # export.json holds keys and English, never text in the source language.
            for name in (own['folders']['sources'], own['folders']['templates']):
                self.assertNotIn(name, (d / '00-System/export.json').read_text(encoding='utf-8'))

    def test_traces_are_removed(self):
        head = (self.dest / '00-System/Ontology.md').read_text(encoding='utf-8').split('\n---\n', 1)[0]
        self.assertIn('\nid: system-ontology', head)
        for key in ('ai_history:', 'history:', 'aliases:'):
            self.assertNotIn('\n' + key, head)
        types = json.loads((self.dest / '00-System/types.json').read_text(encoding='utf-8'))
        self.assertEqual((types['domains'], types['renamed']), ([], {}))
        self.assertIn(json.loads((self.dest / '00-System/export.json').read_text(encoding='utf-8'))['source_locale'], ('da', 'en'))

    def test_register_references_are_removed(self):
        prefix = bank_schema.own_term('IMP')  # the bank's own register ids
        a, b = prefix + '-123', prefix + '-045'  # built here: the export would change them in its own copy of this test
        for text, want in (
                ('Read it (%s, %s).' % (a, b), 'Read it.'), ('on one line\n      (%s, %s).\n' % (a, b), 'on one line.\n'), ('x (%s: the reason)' % a, 'x (the reason)'),
                ('x (the reason, %s)' % a, 'x (the reason)'), ('**Image as a source (%s):** a' % a, '**Image as a source:** a'),
                ('x = 1  # %s\n' % a, 'x = 1\n'), ('y\n  # %s, %s.\nx' % (a, b), 'y\nx'), ('# %s: why' % a, '# why'),
                ('"""%s: what"""' % a, '"""what"""'), ('  %s: more' % a, '  more'),
                ('--id %s --date' % a, '--id %s --date' % a), ("item('%s')" % a, "item('%s')" % a)):
            self.assertEqual(export_bank.strip_references(text), want)
        left = []
        for p in sorted(self.dest.rglob('*')):
            if p.is_file() and not p.name.startswith('test_') and p.name != 'export.json':
                left += ['%s: %s' % (p.name, line.strip()[:100]) for line in p.read_text(encoding='utf-8').splitlines()
                         if re.search(re.escape(prefix) + r'-\d{3}', line) and 'improvement_register.py' not in line]
        self.assertEqual(left, [], 'write the number in parentheses, or first in a comment, so the export can remove it')

    def test_scan_finds_names_and_addresses(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / 'a.md'
            mail = 'kim' + '@' + 'firma.dk'  # built here, so this file holds no address the export scan would find
            p.write_text('Ok.\nWritten by Kim Testesen.\nmail %s or a@example.org\n' % mail, encoding='utf-8')
            self.assertEqual(export_bank.scan(t, ['Kim Testesen']), ['a.md:2: Kim Testesen', 'a.md:3: ' + mail])

    def test_scan_allows_only_the_public_repository(self):
        # The README must name the public repository, which holds the account; the account anywhere else is still a find.
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / 'a.md').write_text('Install from https://github.com/kimtest/brain for me.\nWritten by kimtest.\n', encoding='utf-8')
            self.assertEqual(export_bank.scan(t, ['kimtest'], ['https://github.com/kimtest/brain']), ['a.md:2: kimtest'])
            self.assertEqual(len(export_bank.scan(t, ['kimtest'])), 2)

    def test_scan_finds_a_genitive_and_a_name_broken_over_lines(self):
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / 'a.md').write_text("Kim Testesens bank.\nKim Testesen's bank.\nIt belongs to Kim\nTestesen.\nTestesenology is a word.\n", encoding='utf-8')
            self.assertEqual(export_bank.scan(t, ['Kim Testesen', 'Testesen']),
                             ['a.md:1: Kim Testesen', 'a.md:2: Kim Testesen', 'a.md:3: Kim Testesen'])

    def test_tables_of_note_titles_are_emptied(self):
        text = '# P\n\n| A | B |\n| --- | --- |\n| [[Note one]] | why |\n| [[Note two]] | why |\n\nAfter.\n'
        self.assertEqual(export_bank.empty_tables(text), '# P\n\n| A | B |\n| --- | --- |\n\nAfter.\n')
        copy = (self.dest / '00-System/Relation proposals.md').read_text(encoding='utf-8')
        self.assertEqual([l for l in copy.splitlines() if l.startswith('|')][2:], [])

    def test_the_result_names_the_commit_and_a_checksum_of_the_copy(self):
        result = json.loads(self.result.stdout)
        self.assertRegex(result['commit'], r'^([0-9a-f]{40}|no commit)')
        self.assertEqual(result['manifest_sha256'], export_bank.manifest(self.dest))
        self.assertNotIn(result['commit'][:40], (self.dest / '00-System/export.json').read_text(encoding='utf-8'))

    def test_uncommitted_changes_are_found(self):
        # The export refuses selected files that differ from the last commit, so a copy can be traced to one commit.
        with tempfile.TemporaryDirectory() as t:
            git = lambda *a: subprocess.run(['git', '-c', 'user.name=T', '-c', 'user.email=t@example.org', *a], cwd=t, capture_output=True, text=True)
            git('init', '-q')
            for name in ('a.md', 'b.md', 'c d.md'):
                (Path(t) / name).write_text('x\n', encoding='utf-8')
            git('add', 'a.md', 'b.md', 'c d.md'); git('commit', '-q', '-m', 'x')
            self.assertEqual(export_bank.uncommitted(Path(t), ['a.md', 'b.md', 'c d.md']), [])
            (Path(t) / 'c d.md').write_text('y\n', encoding='utf-8')
            (Path(t) / 'a.md').write_text('y\n', encoding='utf-8'); git('add', 'a.md')
            self.assertEqual(export_bank.uncommitted(Path(t), ['a.md', 'b.md', 'c d.md']), ['a.md', 'c d.md'])

    def test_the_copy_has_the_date_of_the_export(self):
        # The rules and the registry start on the export date in a new bank.
        date = json.loads((self.dest / '00-System/export.json').read_text(encoding='utf-8'))['exported']
        for p in sorted((self.dest / '00-System').glob('*.md')):
            head = p.read_text(encoding='utf-8').split('\n---\n', 1)[0]
            self.assertEqual(re.findall(r"(?m)^(?:created|updated): '(.*)'$", head), [date, date], p.name)
        types = (self.dest / '00-System/types.json').read_text(encoding='utf-8')
        self.assertEqual(set(re.findall(r'\d{4}-\d\d-\d\d', types)), {date})

    def test_scan_finds_the_names_of_the_banks_own_notes(self):
        # The scan also finds the names of the bank's own notes, not only the owner's name.
        with tempfile.TemporaryDirectory() as t:
            root, copy = Path(t) / 'bank', Path(t) / 'copy'
            N = bank_schema.names(root)
            for folder, name, alias in (('career', 'Sub/Testverk CMS', 'TVK-Portal'), ('organizations', 'Sample Customer', ''), ('products', 'Python', ''),
                                        ('people', 'Bo', ''), ('career', 'lowercase', '')):
                p = root / N.folder(folder) / (name + '.md')
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text('---\nid: x\n%s---\n' % ('aliases:\n- %s\n' % alias if alias else ''), encoding='utf-8')
            names = export_bank.content_names(root)
            self.assertEqual(names, ['Python', 'Sample Customer', 'TVK-Portal', 'Testverk CMS'])
            (copy / '00-System').mkdir(parents=True)
            (copy / 'a.md').write_text('Ok.\nTestverk CMS is a deliverable; testverk cms and Testverk CMSs are not names.\nPython\n', encoding='utf-8')
            (copy / '00-System/export.json').write_text(json.dumps({'version': 'x', 'note': 'TVK-Portal'}), encoding='utf-8')
            self.assertEqual(export_bank.scan_names(copy, names, {'Python'}),
                             ['00-System/export.json:1: TVK-Portal', 'a.md:2: Testverk CMS'])
            self.assertEqual(export_bank.scan_names(copy, []), [])
            (copy / 'a.md').write_text('Python Labs and Python\n', encoding='utf-8')  # a name inside a longer common name
            self.assertEqual(export_bank.scan_names(copy, ['Python'], {'Python Labs'}), ['a.md:1: Python'])

    def test_places_put_back_every_name_or_the_export_stops(self):
        # the copy keeps no original text; each rendered file must come back exactly from its places.
        with tempfile.TemporaryDirectory() as t:
            dest = Path(t) / 'copy'
            shutil.copytree(self.dest, dest)
            meta = json.loads((dest / '00-System/export.json').read_text(encoding='utf-8'))
            if 'rendered' not in meta:
                self.skipTest('exported from an English bank: nothing is rendered')
            for rel, entry in list(meta['rendered'].items())[:5]:
                text = (dest / rel).read_text(encoding='utf-8')
                self.assertEqual(render_locale.replay(dest, text, entry['places'], 'en', 'en'), text)
            (dest / 'x.md').write_text('`%s`\n' % bank_schema.locale(dest, meta['source_locale'])['folders']['sources'], encoding='utf-8')
            original = (dest / 'x.md').read_text(encoding='utf-8')
            with unittest.mock.patch.object(render_locale, 'replay', lambda *a: 'changed'):
                with unittest.mock.patch.object(render_locale, 'system_files', lambda root: [Path(root) / 'x.md']):
                    with unittest.mock.patch.object(render_locale, 'script_files', lambda root: []):
                        with self.assertRaisesRegex(export_bank.ExportError, 'x.md'):
                            export_bank.rendered(dest, meta['source_locale'], 'en')

    def test_refuses_a_destination_inside_the_bank_or_not_empty(self):
        with self.assertRaises(export_bank.ExportError):
            export_bank.export(ROOT, ROOT / 'export-test-does-not-exist')
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / 'x').write_text('x', encoding='utf-8')
            with self.assertRaises(export_bank.ExportError):
                export_bank.export(ROOT, t)


if __name__ == '__main__':
    unittest.main()
