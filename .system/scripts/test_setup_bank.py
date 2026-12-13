#!/usr/bin/env python3
"""setup_bank.py turns a blank brain (the system layer alone, without domains) into one owner's bank.

The blank brain is this bank exported with export_bank.py. Setup runs in the copy, so the scripts it starts belong to
the blank brain."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import testbank

ROOT = Path(__file__).resolve().parents[2]
DA = json.loads((ROOT / '.system/schema/da.json').read_text(encoding='utf-8'))  # the Danish language pack, for a Danish bank


def blank_bank(dest):
    """A blank brain as the export makes it from this bank (export_bank.py, run with the bank's real locale)."""
    r = subprocess.run([sys.executable, str(ROOT / '.system/scripts/export_bank.py'), '--root', str(ROOT), '--dest', str(dest), '--working-tree'],
                       capture_output=True, text=True, encoding='utf-8', env=testbank.without_test_locale())
    # A name find stops the owner's export until it is judged; it must not stop a commit in the bank. Nor must the
    # owner's own name in a bank that does not publish the brain.
    out = json.loads(r.stdout)
    assert 'error' not in out and not testbank.export_finds(out), r.stdout + r.stderr
    return out


class SetupBank(unittest.TestCase):
    """One export, copied per test: every test starts from the same blank brain."""

    @classmethod
    def setUpClass(cls):
        cls.shared = tempfile.TemporaryDirectory()
        cls.blank = Path(cls.shared.name) / 'blank'
        cls.export = blank_bank(cls.blank)

    @classmethod
    def tearDownClass(cls):
        cls.shared.cleanup()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / 'bank'
        shutil.copytree(self.blank, self.root)
        self.program = sorted(p.relative_to(self.root).as_posix() for p in (self.root / '.system').iterdir())  # as exported

    def tearDown(self):
        self.tmp.cleanup()

    def run_script(self, *args, root=None):
        root = root or self.root
        return subprocess.run([sys.executable, str(root / '.system/scripts/setup_bank.py'), '--root', str(root), *args],
                              cwd=root, capture_output=True, text=True, encoding='utf-8', env=testbank.without_test_locale())

    def setup_ok(self, *args):
        r = self.run_script(*args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return json.loads(r.stdout)

    def validate_errors(self):
        """Validation errors in the new bank; only the PDF check that needs the environment may be skipped."""
        r = subprocess.run([sys.executable, str(self.root / '.system/scripts/validate.py')], cwd=self.root, capture_output=True, text=True, encoding='utf-8',
                           env=testbank.without_test_locale())
        out = json.loads(r.stdout[r.stdout.index('{'):])
        return [e for e in out['errors'] if not e.startswith('Environment:')]

    def all_errors(self):
        r = subprocess.run([sys.executable, str(self.root / '.system/scripts/validate.py')], cwd=self.root, capture_output=True, text=True, encoding='utf-8',
                           env=testbank.without_test_locale())
        return json.loads(r.stdout[r.stdout.index('{'):])['errors']

    def test_the_senders_note_goes_with_the_guide(self):
        # A copy packed to hand improvements on carries CONTRIBUTION.md; it is not a page of the new bank.
        (self.root / 'CONTRIBUTION.md').write_text('# Improvements\n', encoding='utf-8')
        r = self.run_script('--owner', 'Owner', '--language', 'en')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse((self.root / 'CONTRIBUTION.md').exists())
        self.assertTrue(any('CONTRIBUTION.md' in n for n in json.loads(r.stdout)['notes']))

    def test_english_bank(self):
        out = self.setup_ok('--owner', 'Zoë Brontë', '--language', 'en', '--date', '2026-11-28')
        s = json.loads((self.root / '00-Settings/bank.json').read_text(encoding='utf-8'))
        self.assertEqual(s, {'owner': 'person-zoe-bronte', 'content_language': 'en', 'schema_locale': 'en'})
        for d in ('10-Sources', '13-People', '36-Projects', '99-Archive'):
            self.assertTrue((self.root / d).is_dir(), d)
        self.assertFalse((self.root / DA['folders']['sources']).exists())
        # The English set moves to the root of the English templates folder, the Danish set to its da/ subfolder.
        self.assertEqual(out['templates'], {'en': '.system/templates', 'da': '.system/templates/da'})
        self.assertTrue((self.root / '.system/templates/Template – claim.md').exists())
        self.assertTrue((self.root / '.system/templates/da' / (DA['files']['template'] + ' – claim.md')).exists())
        self.assertEqual([p.name for p in self.root.iterdir() if p.name.startswith('90-')], [])
        owner = (self.root / '13-People/Zoë Brontë.md').read_text(encoding='utf-8')
        self.assertIn('id: person-zoe-bronte\ntype: person\nkind: owner\norigin: agent\nmethod: generated', owner)
        # The bank's own pages and the overviews have the names of the bank's language.
        self.assertIn('# Domains', (self.root / '00-Settings/Domains.md').read_text(encoding='utf-8'))
        self.assertIn("source's `Source-material`", (self.root / '.claude/skills/ingest-source/SKILL.md').read_text(encoding='utf-8'))
        # Shown in English already: nothing is put back in an English bank.
        self.assertEqual(out['rendered'], [])
        self.assertIn('# Improvements', (self.root / '00-Settings/Improvements.md').read_text(encoding='utf-8'))
        self.assertFalse((self.root / '00-Settings/Forbedringer.md').exists())
        self.assertIn('# Purpose', (self.root / '00-Settings/Purpose.md').read_text(encoding='utf-8'))  # purpose and voice are the bank's own
        self.assertIn('# Voice', (self.root / '00-Settings/Voice.md').read_text(encoding='utf-8'))
        self.assertIn('## Journal entries', (self.root / '00-Settings/Journal.md').read_text(encoding='utf-8'))
        # Everything setup writes for the owner outside the notes is in 00-Settings/; .system/ is still the program alone.
        self.assertEqual(sorted(p.name for p in (self.root / '00-Settings').iterdir()),
                         ['Domains.md', 'Improvements.md', 'Journal.md', 'Purpose.md', 'Recurring needs.md', 'System decisions.md',
                          'Voice.md', 'bank.json'])
        self.assertEqual(sorted(p.relative_to(self.root).as_posix() for p in (self.root / '.system').iterdir()), self.program)
        self.assertEqual([w for w in out['written'] if w.startswith('.system/')], [])
        self.assertIn("Zoë Brontë's brain", (self.root / 'README.md').read_text(encoding='utf-8'))
        self.assertIn('method: generated', (self.root / '02-Overviews/Source overview.md').read_text(encoding='utf-8'))
        self.assertIn('# Opinion overview', (self.root / '02-Overviews/Opinion overview.md').read_text(encoding='utf-8'))
        self.assertEqual(Path((self.root / '.agents/skills').readlink()).as_posix(), '../.claude/skills')
        git = lambda *a: subprocess.run(['git', *a], cwd=self.root, capture_output=True, text=True, encoding='utf-8').stdout.strip()
        self.assertEqual(git('config', 'core.hooksPath'), '.system/hooks')
        self.assertEqual(git('remote'), '')
        self.assertEqual(git('log', '--oneline'), '')  # setup never commits
        # The setup log needs no domain in a bank that has none yet.
        r = subprocess.run([sys.executable, str(self.root / '.system/scripts/traces.py'), 'new', '--category', 'conversation', '--title', 'Set up the bank – Claude 2026-11-28',
                            '--date', '2026-11-28', '--agent', 'Claude', '--model', 'Claude', '--model-id', 'x', '--evidence', 'test'],
                           cwd=self.root, capture_output=True, text=True, encoding='utf-8', env=testbank.without_test_locale())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('domains: []', (self.root / '34-Conversations/Set up the bank – Claude 2026-11-28.md').read_text(encoding='utf-8'))
        self.assertEqual(self.validate_errors(), [])

    def test_saved_texts_are_shown_in_an_english_bank(self):
        self.setup_ok('--owner', 'Owner', '--language', 'en')
        for kind, label in (('transcript', 'Transcript'), ('full-source-text', 'Full text'), ('excerpt', 'Excerpt')):
            folder = self.root / '10-Sources' / ('Talk %s — abc' % kind)
            (folder / 'Source-material').mkdir(parents=True)
            (folder / 'Source-material/saved.json').write_text('{}', encoding='utf-8')
            note = folder / ('Talk %s.md' % kind)
            note.write_text("---\nid: source-%s\ntype: source\nkind: video\norigin: agent\nmethod: extracted\ncreated: '2026-11-29'\n"
                            "updated: '2026-11-29'\ndomains: []\nmaterials:\n- kind: %s\n  path: %s\n---\n# Talk %s\n"
                            % (kind, kind, (folder / 'Source-material/saved.json').relative_to(self.root).as_posix(), kind), encoding='utf-8')
            r = subprocess.run([sys.executable, str(self.root / '.system/scripts/navigation.py'), str(note), '--apply'], cwd=self.root,
                               capture_output=True, text=True, encoding='utf-8', env=testbank.without_test_locale())
            self.assertEqual(r.returncode, 0, r.stderr)
            # Only the navigation: the path is always in the front matter, so the whole note would pass without a link.
            self.assertIn('[%s-JSON](<Source-material/saved.json>)' % label, note.read_text(encoding='utf-8').split('## Navigation')[1])

    def test_danish_bank_keeps_the_layout(self):
        out = self.setup_ok('--owner', 'Owner', '--language', 'da', '--remote', 'https://example.invalid/bank.git')
        if self.export.get('shown_locale') == 'en':  # shown in English, so the Danish set moves back to the root
            self.assertIn('da', out['templates_moved'])
        self.assertEqual((self.root / 'AGENTS.md').read_text(encoding='utf-8').splitlines()[0], '# ' + self.root.name)
        meta = json.loads((self.root / '.system/export.json').read_text(encoding='utf-8'))
        self.assertNotIn('rendered', meta)  # the places are used once, at setup
        if 'schema_note' in out:  # exported from an English bank without the original: the schema stays English
            self.assertEqual(self.export['source_locale'], 'en')
            self.assertTrue((self.root / '10-Sources').is_dir())
            self.assertIn('kind: owner', (self.root / '13-People/Owner.md').read_text(encoding='utf-8'))
        else:
            F = DA['folders']
            self.assertTrue((self.root / '.system/templates' / (DA['files']['template'] + ' – claim.md')).exists())
            self.assertTrue((self.root / F['sources']).is_dir())
            self.assertIn('kind: ' + DA['optional_kinds']['person']['owner'], (self.root / F['people'] / 'Owner.md').read_text(encoding='utf-8'))
            self.assertIn('# ' + DA['texts']['setup_domains_title'], (self.root / '00-Settings' / (DA['files']['domains'] + '.md')).read_text(encoding='utf-8'))
            # The system text has the Danish names back at the places the export recorded.
            self.assertIn('`%s/`' % DA['terms']['.trash'], (self.root / 'AGENTS.md').read_text(encoding='utf-8'))
        r = subprocess.run(['git', 'remote', 'get-url', 'origin'], cwd=self.root, capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(r.stdout.strip(), 'https://example.invalid/bank.git')
        self.assertEqual(self.validate_errors(), [])

    def test_language_without_locale_gets_the_english_schema(self):
        self.setup_ok('--owner', 'Ägare', '--language', 'sv')
        s = json.loads((self.root / '00-Settings/bank.json').read_text(encoding='utf-8'))
        self.assertEqual((s['content_language'], s['schema_locale']), ('sv', 'en'))
        self.assertTrue((self.root / '10-Sources').is_dir())

    def test_folder_name_is_the_first_name_and_the_title_and_safe_everywhere(self):
        # The name to propose for the bank's folder: lower case a-z, 0-9 and hyphens, so every system and file system takes it.
        title = json.loads((self.root / '.system/export.json').read_text(encoding='utf-8')).get('title') or 'brain'
        suffix = title.lower()
        for owner, first in (('Kim Larsen', 'kim'), ('Søren Ågård', 'soeren'), ('José Núñez', 'jose'), ('Anne-Marie Holm', 'anne-marie')):
            r = self.run_script('--folder-name', owner)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(json.loads(r.stdout)['folder'], '%s-%s' % (first, suffix))
        self.assertEqual(json.loads(self.run_script('--folder-name', '李雷').stdout)['folder'], suffix)
        self.assertFalse((self.root / '00-Settings/bank.json').exists())  # the proposal writes nothing

    def test_refuses_a_bank_that_is_set_up(self):
        self.setup_ok('--owner', 'Owner', '--language', 'da')
        before = (self.root / '00-Settings/bank.json').read_text(encoding='utf-8')
        r = self.run_script('--owner', 'Other', '--language', 'en')
        self.assertEqual(r.returncode, 1)
        self.assertIn('already set up', r.stdout)
        self.assertEqual((self.root / '00-Settings/bank.json').read_text(encoding='utf-8'), before)

    def test_refuses_what_is_not_a_blank_bank(self):
        shutil.rmtree(self.root / '.claude')
        r = self.run_script('--owner', 'Owner', '--language', 'da')
        self.assertEqual(r.returncode, 1)
        self.assertIn('not a blank brain', r.stdout)
        self.assertFalse((self.root / '00-Settings/bank.json').exists())

    def test_template_in_the_way_stops_before_bank_json(self):
        # A template file at a destination stops the setup before bank.json is written, so it can run again.
        # A second English set in en/ must move to the folder's root, where the exported set already lies.
        (self.root / '.system/templates/en').mkdir(parents=True)
        (self.root / '.system/templates/en/Template – claim.md').write_text('# Mine\n', encoding='utf-8')
        r = self.run_script('--owner', 'Owner', '--language', 'en')
        self.assertEqual(r.returncode, 1)
        self.assertIn('exists already', r.stdout)
        self.assertFalse((self.root / '00-Settings/bank.json').exists())

    def test_missing_module_stops_before_bank_json_and_setup_runs_again(self):
        # PyYAML's source comes with the brain. In a copy without that folder nothing is written, and the message says the
        # copy is incomplete; with the folder back, setup runs normally.
        away = Path(self.tmp.name) / 'yaml-away'
        (self.root / '.system/scripts/yaml').rename(away)
        stub = Path(self.tmp.name) / 'stub'
        stub.mkdir()
        (stub / 'yaml.py').write_text("raise ImportError(\"No module named 'yaml'\")\n", encoding='utf-8')
        env = dict(testbank.without_test_locale(), PYTHONPATH=str(stub))
        r = subprocess.run([sys.executable, str(self.root / '.system/scripts/setup_bank.py'), '--root', str(self.root), '--owner', 'Owner',
                            '--language', 'en'], cwd=self.root, capture_output=True, text=True, encoding='utf-8', env=env)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('.system/scripts/yaml', r.stdout)
        self.assertNotIn('pip', r.stdout)
        self.assertFalse((self.root / '00-Settings/bank.json').exists())
        self.assertFalse((self.root / '10-Sources').exists())
        away.rename(self.root / '.system/scripts/yaml')
        self.setup_ok('--owner', 'Owner', '--language', 'en')

    def test_failure_after_bank_json_lets_setup_run_again(self):
        # A step that fails after bank.json is written removes it again, so the bank is not left half set up for good.
        blocker = self.root / '.agents'
        blocker.write_text('in the way\n', encoding='utf-8')  # the link .agents/skills cannot be created
        r = self.run_script('--owner', 'Owner', '--language', 'en')
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse((self.root / '00-Settings/bank.json').exists())
        blocker.unlink()
        self.setup_ok('--owner', 'Owner', '--language', 'en')
        self.assertEqual(self.validate_errors(), [])

    def test_path_outside_the_bank_in_export_json_is_refused(self):
        p = self.root / '.system/export.json'
        meta = json.loads(p.read_text(encoding='utf-8'))
        meta.setdefault('rendered', {})['../outside.md'] = {'sha256': 'x', 'places': []}
        p.write_text(json.dumps(meta, ensure_ascii=False), encoding='utf-8')
        r = self.run_script('--owner', 'Owner', '--language', 'en')
        self.assertEqual(r.returncode, 1)
        self.assertIn('outside the bank', r.stdout)
        self.assertFalse((self.root / '00-Settings/bank.json').exists())
        self.assertFalse((self.root.parent / 'outside.md').exists())

    def test_a_rendered_file_changed_after_the_export_stops_setup(self):
        # the places fit only the text they were recorded in; a changed file is named before the first write.
        meta = json.loads((self.root / '.system/export.json').read_text(encoding='utf-8'))
        if 'rendered' not in meta:
            self.skipTest('exported from an English bank: nothing to put back')
        p = self.root / 'AGENTS.md'
        p.write_text('Changed.\n' + p.read_text(encoding='utf-8'), encoding='utf-8')
        r = self.run_script('--owner', 'Owner', '--language', 'da')
        self.assertEqual(r.returncode, 1)
        self.assertIn('AGENTS.md', r.stdout)
        self.assertFalse((self.root / '00-Settings/bank.json').exists())
        self.setup_ok('--owner', 'Owner', '--language', 'en')  # in the language it is shown in, nothing is put back

    def test_first_domain_and_a_markdown_source_in_a_new_bank(self):
        # A new bank has no PDFs and no citations, so a missing PDF environment leaves nothing unchecked: no error at all.
        self.setup_ok('--owner', 'Owner', '--language', 'en', '--date', '2026-11-28')
        self.assertEqual(self.all_errors(), [])
        # Before the first commit there is no HEAD to compare with; the scoped check then checks the whole bank.
        r = subprocess.run([sys.executable, str(self.root / '.system/scripts/validate.py'), '--changed'], cwd=self.root, capture_output=True, text=True, encoding='utf-8',
                           env=testbank.without_test_locale())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        # The first domain is created with the tool on the owner's yes: registry, domains page, domain note and subdomain note.
        cmd = [sys.executable, str(self.root / '.system/scripts/add_domain.py'), '--root', str(self.root), '--key', 'learning', '--title', 'Learning',
               '--definition', 'How people learn.', '--subdomain', 'Note-taking|How notes are taken and kept.|notes, note-taking',
               '--yes', 'Yes, make it', '--date', '2026-11-28']
        r = subprocess.run(cmd, cwd=self.root, capture_output=True, text=True, encoding='utf-8', env=testbank.without_test_locale())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse((self.root / '20-Topics/Learning.md').exists())  # a dry run writes nothing
        r = subprocess.run(cmd + ['--apply'], cwd=self.root, capture_output=True, text=True, encoding='utf-8', env=testbank.without_test_locale())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(json.loads((self.root / '.system/types.json').read_text(encoding='utf-8'))['domains'], ['learning'])
        page = (self.root / '00-Settings/Domains.md').read_text(encoding='utf-8')
        self.assertIn('- [[Learning]] (`learning`) – How people learn.', page)
        self.assertNotIn('No domains yet.', page)
        sub = (self.root / '20-Topics/Note-taking.md').read_text(encoding='utf-8')
        self.assertIn("kind: subdomain\ndomains:\n- learning\nparent:\n- '[[Learning]]'\nkeywords:\n- notes\n- note-taking\n", sub)
        self.assertIn('»Yes, make it«', sub)
        r = subprocess.run([sys.executable, str(self.root / '.system/scripts/navigation.py'), '--check'], cwd=self.root, capture_output=True, text=True, encoding='utf-8',
                           env=testbank.without_test_locale())
        self.assertNotIn('README.md', r.stdout, r.stdout)
        r = subprocess.run(cmd + ['--apply'], cwd=self.root, capture_output=True, text=True, encoding='utf-8', env=testbank.without_test_locale())
        self.assertEqual(r.returncode, 1)  # the domain exists now
        r = subprocess.run([sys.executable, str(self.root / '.system/scripts/add_domain.py'), '--root', str(self.root), '--key', 'learning',
                            '--subdomain', 'Memory|How memory works.|memory, recall', '--yes', 'Yes', '--date', '2026-11-29', '--apply'],
                           cwd=self.root, capture_output=True, text=True, encoding='utf-8', env=testbank.without_test_locale())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('- [[Memory]] – How memory works.', (self.root / '20-Topics/Learning.md').read_text(encoding='utf-8'))
        # A Markdown file the owner sent is an original, not a note: in the queue and in a source's material folder.
        for rel in ('01-Inbox/Queue/abc-notes.md', '10-Sources/A source — 0123456789/Source-material/notes.md'):
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.root / rel).write_text('# Some notes\n\nNo front matter here.\n', encoding='utf-8')
        self.assertEqual(self.all_errors(), [])

    def test_an_export_from_an_english_bank_keeps_the_english_schema(self):
        # A second-generation export has no places of names; rendering names back from English is unsafe, so setup in
        # another language keeps the English schema and says so, instead of writing a bank with half-translated names.
        owner = 'Zyx' + 'quorn'  # built here: the export scans for the owner's name, and this file is in the export
        self.setup_ok('--owner', owner, '--language', 'en')
        git = lambda *a: subprocess.run(['git', '-c', 'user.name=T', '-c', 'user.email=t@example.org', *a], cwd=self.root, capture_output=True, text=True, encoding='utf-8')
        git('add', '-A'); git('commit', '-q', '--no-verify', '-m', 'x')  # a scratch bank of the test's own
        second = Path(self.tmp.name) / 'second'
        r = subprocess.run([sys.executable, str(self.root / '.system/scripts/export_bank.py'), '--root', str(self.root), '--dest', str(second)],
                           cwd=self.root, capture_output=True, text=True, encoding='utf-8', env=testbank.without_test_locale())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn('rendered', json.loads((second / '.system/export.json').read_text(encoding='utf-8')))
        skill = (second / '.claude/skills/check-statement/SKILL.md').read_text(encoding='utf-8')
        r = self.run_script('--owner', 'Second', '--language', 'da', root=second)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = json.loads(r.stdout)
        self.assertIn('stay in English', out['schema_note'])
        self.assertEqual(out['settings']['schema_locale'], 'en')
        self.assertEqual(out['settings']['content_language'], 'da')
        self.assertEqual((second / '.claude/skills/check-statement/SKILL.md').read_text(encoding='utf-8'), skill)
        self.assertTrue((second / '10-Sources').is_dir())

    def test_a_clone_of_the_public_brain_keeps_it_as_upstream(self):
        # Installed by cloning the public repository: updates come from there, the owner's notes never go there.
        export = self.root / '.system/export.json'
        meta = json.loads(export.read_text(encoding='utf-8'))
        meta['repository'] = 'https://github.com/example/brain'
        export.write_text(json.dumps(meta, indent=1) + '\n', encoding='utf-8')
        git = lambda *a: subprocess.run(['git', *a], cwd=self.root, capture_output=True, text=True, encoding='utf-8')
        git('init', '-q', '-b', 'main')
        git('remote', 'add', 'origin', 'git' + '@github.com:Example/brain.git')  # the ssh form, built so the export scan sees no address
        out = self.setup_ok('--owner', 'Owner', '--language', 'en')
        self.assertEqual(git('remote').stdout.split(), ['upstream'])
        self.assertTrue(any('upstream' in n for n in out['notes']))

    def test_setup_goes_on_where_the_system_allows_no_links(self):
        # Windows makes links only in developer mode or as administrator; the bank works without .agents/skills.
        boom = "import os, runpy, sys\n" \
               "def no_link(*a, **k): raise OSError(1314, 'A required privilege is not held by the client')\n" \
               "os.symlink = no_link\n" \
               "sys.argv = sys.argv[1:]\n" \
               "sys.path.insert(0, os.path.dirname(sys.argv[0]))\n" \
               "runpy.run_path(sys.argv[0], run_name='__main__')\n"
        r = subprocess.run([sys.executable, '-c', boom, str(self.root / '.system/scripts/setup_bank.py'), '--root', str(self.root),
                            '--owner', 'Owner', '--language', 'en'], cwd=self.root, capture_output=True, text=True, encoding='utf-8',
                           env=testbank.without_test_locale())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = json.loads(r.stdout)
        self.assertFalse((self.root / '.agents/skills').exists())
        self.assertTrue(any('.agents/skills' in n for n in out['notes']))
        self.assertEqual(self.validate_errors(), [])

    @unittest.skipUnless(os.name == 'posix', 'only POSIX file systems have an executable bit')
    def test_a_copy_unpacked_from_a_zip_file_gets_a_hook_that_runs(self):
        # A ZIP file unpacked with Python loses the executable bit, and Git skips a hook without it with only a hint.
        hook = self.root / '.system/hooks/pre-commit'
        hook.chmod(0o644)
        r = self.run_script('--owner', 'Owner', '--language', 'en')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.access(hook, os.X_OK))

    def test_without_git_the_bank_is_set_up_and_validates(self):
        # Git is an option. Without the git command on PATH, setup writes the bank without a repository and
        # says so, a remote is refused before anything is written, and validation checks the whole bank.
        empty = Path(self.tmp.name) / 'bin'; empty.mkdir()  # Python is started by its full path, so PATH may be empty
        env = dict(testbank.without_test_locale(), PATH=str(empty))
        run = lambda script, *args: subprocess.run([sys.executable, str(self.root / '.system/scripts' / script), *args],
                                                   cwd=self.root, capture_output=True, text=True, encoding='utf-8', env=env)
        r = run('setup_bank.py', '--root', str(self.root), '--owner', 'Owner', '--language', 'en', '--remote', 'https://example.invalid/b.git')
        self.assertEqual(r.returncode, 1)
        self.assertIn('Git is not installed', r.stdout)
        self.assertFalse((self.root / '00-Settings/bank.json').exists())
        r = run('setup_bank.py', '--root', str(self.root), '--owner', 'Owner', '--language', 'en')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = json.loads(r.stdout)
        self.assertFalse(out['git'])
        self.assertTrue(any('Git is not installed' in n for n in out['notes']))
        self.assertFalse((self.root / '.git').exists())
        r = run('validate.py', '--changed')
        result = json.loads(r.stdout[r.stdout.index('{'):])
        self.assertEqual(result['scope_reason'], 'the bank is not under Git')
        self.assertEqual([e for e in result['errors'] if not e.startswith('Environment:')], [])

    def test_never_overwrites_a_file(self):
        (self.root / 'README.md').write_text('# Mine\n', encoding='utf-8')
        out = self.setup_ok('--owner', 'Owner', '--language', 'da')
        self.assertIn('README.md', out['skipped'])
        self.assertTrue((self.root / 'README.md').read_text(encoding='utf-8').startswith('# Mine\n'))


if __name__ == '__main__':
    unittest.main()
