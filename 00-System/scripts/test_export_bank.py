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

ROOT = Path(__file__).resolve().parents[2]


class ExportBank(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dest = Path(cls.tmp.name) / 'blank'
        r = subprocess.run([sys.executable, str(ROOT / '00-System/scripts/export_bank.py'), '--root', str(ROOT), '--dest', str(cls.dest), '--working-tree'],
                           capture_output=True, text=True, encoding='utf-8', env=testbank.without_test_locale())
        cls.result = r

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_export_succeeds_without_traces(self):
        # A note can get the name of an ordinary word at any time. It stops an export until it is judged, but never a commit.
        # The same goes for the owner's own name in a bank that does not publish the brain.
        result = json.loads(self.result.stdout)
        self.assertEqual(self.result.returncode, 1 if result['name_finds'] or result['finds'] else 0, self.result.stdout + self.result.stderr)
        self.assertEqual(testbank.export_finds(result), [])
        if any((ROOT / p).is_file() for p in result['excluded']):  # an exported bank has neither the scripts nor their texts
            self.assertGreater(result['texts_dropped'], 0)

    def test_only_the_system_layer(self):
        d = self.dest
        for kept in ('00-System/scripts/setup_bank.py', '.claude/skills/set-up-bank/SKILL.md', '00-System/hooks/pre-commit', 'AGENTS.md',
                     '00-System/Ontology.md', '00-System/schema/en.json', '00-System/types.json', '00-System/export.json'):
            self.assertTrue((d / kept).is_file(), kept)
        for never in ('03-Bank/bank.json', '03-Bank/Purpose.md', '03-Bank/Voice.md', '.agents', '.archive', bank_schema.term('.local')):
            self.assertFalse((d / never).exists(), never)
        tops = {p.name for p in d.iterdir()}
        self.assertLessEqual(tops, {'.claude', '00-System',
                                    'AGENTS.md', 'CLAUDE.md', 'README.md', 'LICENSE', '.gitignore', '.gitattributes'})
        self.assertFalse((d / bank_schema.BANK).exists())
        # 00-System/ in the copy is the program and nothing else: the rule notes the list names, the type registry, the
        # export record and the folders of scripts, hooks, locale files and templates.
        spec = json.loads((ROOT / '00-System/scripts/export_list.json').read_text(encoding='utf-8'))
        rules = {Path(g).name for g in spec['include'] if g.startswith('00-System/') and g.endswith('.md')}
        self.assertLessEqual({p.name for p in (d / '00-System').iterdir()}, rules | {'types.json', 'export.json', 'scripts', 'hooks', 'schema', 'templates'})

    def test_guide_licence_and_version(self):
        # A person reads the guide before the first start: what the brain needs and every skill in one line.
        d, result = self.dest, json.loads(self.result.stdout)
        guide = (d / 'README.md').read_text(encoding='utf-8')
        self.assertTrue(guide.startswith(export_bank.GUIDE_MARK))
        for needed in ('Python 3.9', 'PyYAML', 'Git', '`set-up-bank`', 'MIT'):
            self.assertIn(needed, guide)
        # A bank in the layout from before 0.12 is sent to the section of the skill that converts it, and the section is there.
        self.assertIn('"A bank in the old layout" in `.claude/skills/update-bank/SKILL.md`', guide)
        self.assertIn('\n## A bank in the old layout (before 0.12)\n', (d / '.claude/skills/update-bank/SKILL.md').read_text(encoding='utf-8'))
        self.assertTrue((d / '00-System/scripts/convert_layout.py').is_file())
        for skill in (d / '.claude/skills').iterdir():
            self.assertIn('| `%s` | ' % skill.name, guide)
        spec = json.loads((ROOT / '00-System/scripts/export_list.json').read_text(encoding='utf-8'))
        self.assertEqual(set(result['modules']), set(spec['modules']))
        self.assertTrue(all(result['modules'].values()))
        # The modules stay in the export list and the record; the page names none, since no reader can choose one.
        self.assertNotIn('## Modules', guide)
        self.assertNotIn('| core |', guide)
        self.assertIn('| `journal` | Keep the owner', guide)  # what the skill does; when to use it is in the skill
        self.assertNotIn('Use when', guide)
        licence = (d / 'LICENSE').read_text(encoding='utf-8')
        self.assertTrue(licence.startswith('MIT License'))
        self.assertIn(spec['licence_holder'], licence)
        meta = json.loads((d / '00-System/export.json').read_text(encoding='utf-8'))
        import versions
        self.assertTrue(versions.valid(meta['version']), meta['version'])
        self.assertEqual(result['ident'], versions.ident(meta['version'], meta.get('build')))
        self.assertEqual(meta['version'], result['version'])
        self.assertIn('Version %s (build %s).' % (meta['version'], meta['build']) if meta.get('build') else 'Version %s.' % meta['version'], guide)
        if spec.get('title'):
            # Setup proposes the folder '<first name>-<title>', and the README names the same pattern.
            self.assertEqual(meta['title'], spec['title'])
            self.assertIn('`<first name>-%s`' % spec['title'].lower(), guide)
        if spec.get('repository'):
            # One text to paste into an agent installs the brain from its public repository; the copy names no repository
            # of its own, so a new bank that exports again names its own.
            self.assertIn('```text\nInstall the knowledge bank from %s for me:' % spec['repository'], guide)
            self.assertEqual(meta['repository'], spec['repository'])
            self.assertEqual(json.loads((d / '00-System/scripts/export_list.json').read_text(encoding='utf-8'))['repository'], '')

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
        spec = json.loads((ROOT / '00-System/scripts/export_list.json').read_text(encoding='utf-8'))
        spec['modules']['journal']['files'].append('00-System/scripts/gone.py')
        path, original = ROOT / '00-System/scripts/export_list.json', (ROOT / '00-System/scripts/export_list.json').read_bytes()
        import unittest.mock
        real = Path.read_text
        fake = lambda self, *a, **k: json.dumps(spec) if self == path else real(self, *a, **k)
        with unittest.mock.patch.object(Path, 'read_text', fake):
            with self.assertRaisesRegex(export_bank.ExportError, 'gone.py'):
                export_bank.selection(ROOT)
        self.assertEqual(path.read_bytes(), original)

    def test_a_list_that_names_the_banks_own_files_stops_the_export(self):
        # Nothing in 03-Bank/ is ever exported, whatever the list says: settings, purpose, voice, registers.
        self.assertEqual([f for f in export_bank.selection(ROOT)[0] if f.split('/')[0] == bank_schema.BANK], [])
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            files = sorted(['AGENTS.md', '00-System/Ontology.md', bank_schema.SETTINGS, '03-Bank/Purpose.md', '03-Bank/curation/standards.json'])
            for rel in files:
                (t / rel).parent.mkdir(parents=True, exist_ok=True)
                (t / rel).write_text('{}\n', encoding='utf-8')
            (t / export_bank.LIST).parent.mkdir(parents=True)
            spec = json.loads((ROOT / export_bank.LIST).read_text(encoding='utf-8'))
            with unittest.mock.patch.object(export_bank, 'tracked', lambda root: files):
                for line, stopped in ((bank_schema.SETTINGS, bank_schema.SETTINGS), ('03-Bank/Purpose.md', '03-Bank/Purpose.md'),
                                      ('03-Bank/*', '03-Bank/Purpose.md, 03-Bank/bank.json, 03-Bank/curation/standards.json'),
                                      ('*/curation/*.json', '03-Bank/curation/standards.json')):
                    (t / export_bank.LIST).write_text(json.dumps(dict(spec, include=['AGENTS.md', '00-System/Ontology.md', line])), encoding='utf-8')
                    with self.assertRaises(export_bank.ExportError, msg=line) as e:
                        export_bank.selection(t)
                    self.assertEqual(str(e.exception), 'the list would export what must stay: ' + ', '.join(sorted(stopped.split(', '))), line)
                with self.assertRaises(export_bank.ExportError):
                    export_bank.export(t, t.parent / (t.name + '-copy'), working_tree=True)
                self.assertFalse((t.parent / (t.name + '-copy')).exists())

    def test_search_synonyms_stay_in_the_bank(self):
        # The synonyms show what a bank is about, and the scan for names cannot find that.
        self.assertFalse((self.dest / '03-Bank/search-synonyms.json').exists())
        r = subprocess.run([sys.executable, '-c', 'import json, search; print(json.dumps(search.SYNONYMS))'], cwd=self.dest / '00-System/scripts',
                           capture_output=True, text=True, encoding='utf-8', env=testbank.without_test_locale())
        self.assertEqual((r.returncode, r.stdout.strip()), (0, '{}'), r.stderr)
        own = ROOT / '03-Bank/search-synonyms.json'
        words = list(json.loads(own.read_text(encoding='utf-8'))) if own.exists() else []
        text = (self.dest / '00-System/scripts/search.py').read_text(encoding='utf-8')
        self.assertEqual([w for w in words if w in text], [])

    def test_shown_in_english(self):
        d = self.dest
        self.assertEqual((d / 'AGENTS.md').read_text(encoding='utf-8').splitlines()[0], '# ' + export_bank.BLANK_TITLE)
        meta = json.loads((d / '00-System/export.json').read_text(encoding='utf-8'))
        if meta['source_locale'] != 'en':  # shown in English, with the places of the names kept for setup
            self.assertEqual(meta['shown_locale'], 'en')
            # The English set is at the root of the templates folder, the source locale's set in its subfolder.
            self.assertTrue((d / bank_schema.TEMPLATES / 'Template – claim.md').is_file())
            self.assertEqual(sorted(p.name for p in (d / bank_schema.TEMPLATES).iterdir() if p.is_dir()), [meta['source_locale']])
            self.assertEqual([p.name for p in d.iterdir() if p.name[:2].isdigit() and p.name != '00-System'], [])
            self.assertNotIn('source_text', meta)
            entry = meta['rendered']['AGENTS.md']
            text = (d / 'AGENTS.md').read_text(encoding='utf-8')
            self.assertEqual(hashlib.sha256(text.encode('utf-8')).hexdigest(), entry['sha256'])
            # Putting the names back in the source locale gives the bank's own names.
            back = render_locale.replay(d, text, entry['places'], meta['source_locale'], 'en')
            own = bank_schema.locale(d, meta['source_locale'])
            self.assertIn(own['terms']['.archive/trash'], back)
            # export.json holds keys and English, never text in the source language.
            for name in (own['folders']['sources'], own['terms']['.archive/trash']):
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
            git = lambda *a: subprocess.run(['git', '-c', 'user.name=T', '-c', 'user.email=t@example.org', *a], cwd=t, capture_output=True, text=True, encoding='utf-8')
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

    def test_based_on_is_the_version_the_bank_was_installed_from(self):
        # A bank installed from an export names that version in what it exports, so a receiver can tell what was changed.
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            self.assertIsNone(export_bank.based_on(t))  # a bank that was not installed from an export
            (t / '00-System').mkdir()
            record = t / '00-System/export.json'
            for content in ('not json', '[]', '{}', '{"version": 7}', '{"version": "2026-01-02"}', '{"version": "../../x"}'):
                record.write_text(content, encoding='utf-8')
                self.assertIsNone(export_bank.based_on(t), content)
            record.write_text('{"version": "2026-01-02.0a1b2c3d", "based_on": "2025-12-31.ffffffff"}', encoding='utf-8')
            self.assertEqual(export_bank.based_on(t), '2026-01-02.0a1b2c3d')  # its own version, not what that was based on
            record.write_text('{"version": "0.9.0", "build": "0a1b2c3d"}', encoding='utf-8')
            self.assertEqual(export_bank.based_on(t), '0.9.0')  # the number of the published version; the build is the copy's own
        result, meta = json.loads(self.result.stdout), json.loads((self.dest / '00-System/export.json').read_text(encoding='utf-8'))
        self.assertEqual(result['based_on'], export_bank.based_on(ROOT))
        self.assertEqual(meta.get('based_on'), export_bank.based_on(ROOT))
        self.assertNotIn('"based_on": null', (self.dest / '00-System/export.json').read_text(encoding='utf-8'))
        guide = export_bank.guide(self.dest, {'module_files': {}, 'modules': {}}, '2026-01-03.00000000', '2026-01-02.0a1b2c3d')
        self.assertIn('Version 2026-01-03.00000000. Based on version 2026-01-02.0a1b2c3d.', guide)

    def test_the_number_calls_for_the_part_the_changes_need(self):
        import versions
        self.assertEqual([versions.bump('0.9.3', p) for p in versions.PARTS], ['1.0.0', '0.10.0', '0.9.4'])
        self.assertLess(versions.key('2099-12-31.ffffffff'), versions.key('0.0.1'))  # every dated version is older
        self.assertLess(versions.key('0.9.0'), versions.key('0.10.0'))
        self.assertEqual((versions.tag('0.9.0'), versions.tag('2026-01-02.0a1b2c3d')), ('v0.9.0', None))
        for bad in ('1.0', '01.2.3', '1.2.3.4', 'v1.2.3', '1.2.3-beta', '', None):
            self.assertFalse(versions.valid(bad), bad)
        self.assertFalse(versions.valid_ident('0.9.0') or versions.valid_ident('../x-0a1b2c3d'))
        with tempfile.TemporaryDirectory() as t:
            old, new = Path(t) / 'old', Path(t) / 'new'
            def copy(tree, version, files, folder='10-Sources'):
                for rel, text in files.items():
                    (tree / rel).parent.mkdir(parents=True, exist_ok=True)
                    (tree / rel).write_text(text, encoding='utf-8')
                (tree / '00-System/schema').mkdir(parents=True, exist_ok=True)
                (tree / '00-System/schema/en.json').write_text(json.dumps({'folders': {'sources': folder}}), encoding='utf-8')
                (tree / '00-System/types.json').write_text('{"types": ["a"], "relations": []}', encoding='utf-8')
                (tree / '00-System/export.json').write_text(json.dumps({'version': version, 'build': '0a1b2c3d'}), encoding='utf-8')
            def compared(version, files, folder='10-Sources'):
                shutil.rmtree(new, ignore_errors=True)
                copy(new, version, files, folder)
                return export_bank.compare_previous(new, old)
            copy(old, '0.9.0', {'a.py': 'x\n'})
            self.assertEqual(compared('0.9.1', {'a.py': 'y\n'})[0]['calls_for'], 'revision')
            result, finds = compared('0.9.1', {'a.py': 'x\n', 'b.py': 'x\n'})
            self.assertEqual((result['calls_for'], result['raised'], result['added'], finds), ('minor', 'revision', ['b.py'], []))  # the owner's call
            # Changed schema names call for at least a minor; a major is the owner's word and never asked for by a rule.
            result, finds = compared('0.9.1', {'a.py': 'x\n'}, folder='10-Material')
            self.assertEqual(result['calls_for'], 'minor')
            self.assertIn('at least a new minor', finds[0])
            self.assertEqual(compared('0.10.0', {'a.py': 'x\n'}, folder='10-Material')[1], [])
            self.assertEqual(compared('1.0.0', {'a.py': 'x\n'}, folder='10-Material')[1], [])
            self.assertIn('not above', compared('0.9.0', {'a.py': 'y\n'})[1][0])

    def test_notes_are_text_of_limited_size(self):
        self.assertFalse(json.loads(self.result.stdout)['notes'])
        self.assertFalse((self.dest / export_bank.NOTES).exists())
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / 'ok.md').write_text('A café note.\n', encoding='utf-8')
            self.assertEqual(export_bank.read_notes(t / 'ok.md'), 'A café note.\n')
            (t / 'binary').write_bytes(b'\xff\xfe\x00')
            (t / 'large.md').write_text('x' * (export_bank.MAX_NOTES + 1), encoding='utf-8')
            for bad in ('missing.md', 'binary', 'large.md'):
                with self.assertRaises(export_bank.ExportError, msg=bad):
                    export_bank.read_notes(t / bad)
            # The notes are checked before the first file is copied, so a refusal leaves the destination empty.
            with self.assertRaises(export_bank.ExportError):
                export_bank.export(ROOT, t / 'copy', notes=t / 'missing.md')
            self.assertFalse((t / 'copy').exists())

    def test_packed_copy_is_read_by_the_update(self):
        # One ZIP file with a single top folder, which update_bank.py reads as it reads a download.
        import update_bank
        import zipfile
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            copy = t / 'copy'
            for rel, text in (('AGENTS.md', '# Brain\n'), ('00-System/export.json', '{}\n'), ('00-System/hooks/pre-commit', '#!/bin/sh\n'),
                              (export_bank.NOTES, 'A note.\n'), ('00-System/scripts/a.py', 'pass\n')):
                (copy / rel).parent.mkdir(parents=True, exist_ok=True)
                (copy / rel).write_text(text, encoding='utf-8')
            (copy / '00-System/hooks/pre-commit').chmod(0o755)
            top = export_bank.top_folder('Brain – Ception!', '2026-01-02.0a1b2c3d')
            self.assertEqual(top, 'brain-ception-2026-01-02.0a1b2c3d')
            self.assertEqual(export_bank.top_folder(None, 'v'), 'brain-v')
            digest = export_bank.pack(copy, t / 'copy.zip', top)
            self.assertEqual(digest, hashlib.sha256((t / 'copy.zip').read_bytes()).hexdigest())
            with zipfile.ZipFile(t / 'copy.zip') as z:
                self.assertEqual({i.filename.split('/')[0] for i in z.infolist()}, {top})
                self.assertTrue(z.getinfo(top + '/00-System/hooks/pre-commit').external_attr >> 16 & 0o100)
            files, left, links = update_bank.read_zip((t / 'copy.zip').read_bytes())
            self.assertEqual(files['AGENTS.md'], b'# Brain\n')
            self.assertEqual(set(files), {'AGENTS.md', '00-System/export.json', '00-System/hooks/pre-commit', '00-System/scripts/a.py'})
            self.assertEqual((left, links), ([export_bank.NOTES], []))  # the note is read by a person, never written into a bank
            with self.assertRaises(FileExistsError):
                export_bank.pack(copy, t / 'copy.zip', top)

    def test_zip_file_is_new_outside_the_bank_and_never_from_a_trial(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / 'old.zip').write_text('x', encoding='utf-8')
            for bad in (ROOT / 'x.zip', t / 'copy' / 'x.zip', t / 'old.zip', t / 'no-such-folder' / 'x.zip'):
                with self.assertRaises(export_bank.ExportError, msg=str(bad)):
                    export_bank.check_zip_target(ROOT, t / 'copy', bad)
            self.assertEqual(export_bank.check_zip_target(ROOT, t / 'copy', t / 'new.zip'), (t / 'new.zip').resolve())
            with self.assertRaisesRegex(export_bank.ExportError, 'never handed over'):
                export_bank.export(ROOT, t / 'copy', working_tree=True, zip_file=t / 'new.zip')
            self.assertFalse((t / 'copy').exists() or (t / 'new.zip').exists())

    def test_refuses_a_destination_inside_the_bank_or_not_empty(self):
        with self.assertRaises(export_bank.ExportError):
            export_bank.export(ROOT, ROOT / 'export-test-does-not-exist')
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / 'x').write_text('x', encoding='utf-8')
            with self.assertRaises(export_bank.ExportError):
                export_bank.export(ROOT, t)


if __name__ == '__main__':
    unittest.main()
