#!/usr/bin/env python3
"""Scoped validation and navigation: only what is affected is read, but the errors are still found."""
import json, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
import bank_schema
import testbank
from bank_schema import term
sys.path.insert(0, str(Path(__file__).resolve().parent))
import scope_check as a
import validate as v

ROOT = Path(__file__).resolve().parents[1]
NAMES = bank_schema.names()
PEOPLE = NAMES.folder('people')
MATERIAL = NAMES.folder('sources') + '/K — 1/' + NAMES.sub('source_material')
NOTE = "---\nid: {id}\ntype: person\norigin: agent\nmethod: {method}\ncreated: '2026-11-11'\nupdated: '2026-11-11'\n---\n# {name_text}\n\n{text_value}\n".replace('{method}', NAMES.field('method', 'generated'))


def write_plan(root, rel, text_value):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text_value, encoding='utf-8')
    return p


def git(root, *args):
    subprocess.run(['git', '-C', str(root), *args], check=True, capture_output=True)


class ScopeBoundary(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.root = Path(self.tmp.name).resolve()
        (r / '00-System').mkdir()
        testbank.copy_types(r)
        (r / '.claude/skills').mkdir(parents=True); (r / '.agents').mkdir(); (r / '.agents/skills').symlink_to('../.claude/skills')
        write_plan(r, f'{PEOPLE}/Anna.md', NOTE.format(id='person-anna', name_text='Anna', text_value='Knows [[Bo]].'))
        write_plan(r, f'{PEOPLE}/Bo.md', NOTE.format(id='person-bo', name_text='Bo', text_value='No links.'))
        # An old error outside the change: the scoped check must not read it.
        write_plan(r, f'{PEOPLE}/Old.md', NOTE.format(id='person-old', name_text='Old', text_value='Points to [[Does not exist]].'))
        git(r, 'init', '-q'); git(r, 'add', '.'); git(r, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'start')

    def tearDown(self):
        self.tmp.cleanup()

    def check_text(self):
        scope, pdfs = v.scope_from_git(self.root)
        self.assertIsNotNone(scope)
        return scope, [e for e in v.validate(self.root, scope, pdfs)['errors'] if not e.startswith('Environment')]

    def test_repository_without_commits_counts_everything_as_changed(self):
        # validate.py --changed in a new bank before its first commit must not stop on a missing HEAD.
        with tempfile.TemporaryDirectory() as tmp:
            r = Path(tmp).resolve()
            write_plan(r, f'{PEOPLE}/Anna.md', NOTE.format(id='person-anna', name_text='Anna', text_value='x'))
            write_plan(r, f'{PEOPLE}/Bo.md', NOTE.format(id='person-bo', name_text='Bo', text_value='x'))
            git(r, 'init', '-q'); git(r, 'add', f'{PEOPLE}/Anna.md')
            self.assertEqual(a.modifications(r), dict(changed={f'{PEOPLE}/Anna.md', f'{PEOPLE}/Bo.md'}, deleted=set()))

    def test_a_file_name_over_255_bytes_is_an_error_and_over_200_a_warning(self):
        # Git cannot check out a name longer than the file system takes; ø is two bytes in UTF-8.
        long_name, near = 'ø' * 130, 'ø' * 105
        try:
            write_plan(self.root, f'{PEOPLE}/{long_name}.md', NOTE.format(id='person-long', name_text=long_name, text_value='x'))
        except OSError:
            self.skipTest('this file system does not take a name over 255 bytes')
        write_plan(self.root, f'{PEOPLE}/{near}.md', NOTE.format(id='person-near', name_text=near, text_value='x'))
        result = v.validate(self.root, *v.scope_from_git(self.root))
        self.assertTrue(any(e.startswith('File name too long: ') and long_name in e for e in result['errors']), result['errors'])
        self.assertEqual(result['filename_length_warnings'], [f'{PEOPLE}/{near}.md: 213 bytes'])

    def test_untouched_errors_are_not_read(self):
        write_plan(self.root, f'{PEOPLE}/New.md', NOTE.format(id='person-new', name_text='New', text_value='Knows [[Anna]].'))
        scope, problems_found = self.check_text()
        self.assertEqual({p.name for p in scope}, {'New.md'})
        self.assertEqual(problems_found, [])
        self.assertTrue(any('Does not exist' in e for e in v.validate(self.root)['errors']))  # the full check finds it

    def test_errors_in_new_note(self):
        write_plan(self.root, f'{PEOPLE}/New.md', NOTE.format(id='person-new', name_text='New', text_value='Knows [[Carl]].'))
        self.assertTrue(any('broken wikilink Carl' in e for e in self.check_text()[1]))

    def test_duplicated_id_against_unchanged_note(self):
        write_plan(self.root, f'{PEOPLE}/Copy.md', NOTE.format(id='person-bo', name_text='Copy', text_value='x'))
        self.assertIn('Duplicate id person-bo', self.check_text()[1])

    def test_deleted_note_gives_broken_link_at_referrer(self):
        (self.root / f'{PEOPLE}/Bo.md').unlink()
        scope, problems_found = self.check_text()
        self.assertIn('Anna.md', {p.name for p in scope})
        self.assertTrue(any('Anna.md: broken wikilink Bo' in e for e in problems_found))

    def test_governing_file_gives_full_check(self):
        type_list = self.root / '00-System/types.json'
        type_list.write_text(type_list.read_text(encoding='utf-8') + '\n', encoding='utf-8')
        self.assertEqual(v.scope_from_git(self.root), (None, None))

    # ---: a change in the register of shrunk attachments is scoped to its new or changed entries ---
    PDF = MATERIAL + '/k.pdf'

    def register(self, entries, **fields):
        write_plan(self.root, a.SHRUNK, json.dumps(dict(dict(date='2026-11-01', method='m'), **fields, files=entries), ensure_ascii=False, indent=1))

    def entry(self, rel, original=b'the original', **more):
        import hashlib
        return dict(dict(path=rel, original_path=rel, original_sha256=hashlib.sha256(original).hexdigest(), original_bytes=len(original)), **more)

    def shrunk_bank(self):
        """A committed register with one entry, and a second shrunk file with a note that names it, not yet registered."""
        for rel, name in ((self.PDF, 'Source'), (self.PDF.replace('k.pdf', 'new.pdf'), 'Newsource')):
            p = self.root / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(b'shrunk ' + name.encode())
            write_plan(self.root, f'{PEOPLE}/{name}.md', NOTE.format(id='person-' + name.lower(), name_text=name, text_value='Material: ' + rel))
        self.register([self.entry(self.PDF, b'the first original')])
        git(self.root, 'add', '.'); git(self.root, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'register')
        return self.PDF.replace('k.pdf', 'new.pdf')

    def test_new_register_entry_is_scoped_to_its_file_and_note(self):
        new = self.shrunk_bank()
        self.register([self.entry(self.PDF, b'the first original'), self.entry(new)])
        scope, pdfs, reason = v.scope_with_reason(self.root)
        self.assertEqual({p.name for p in scope}, {'Newsource.md'})  # not Old.md with its old error, not the first source
        self.assertEqual(pdfs, [self.root / new])
        self.assertIn('1 new or changed entries', reason)
        result = v.validate(self.root, scope, pdfs, reason)
        self.assertEqual([e for e in result['errors'] if not e.startswith('Environment')], [])
        self.assertEqual(result['scope_reason'], reason)
        # A changed entry (a new shrink of the same file) is scoped the same way.
        git(self.root, 'add', '.'); git(self.root, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'new')
        self.register([self.entry(self.PDF, b'the first original', date='2026-12-05'), self.entry(new)])
        scope, pdfs, _ = v.scope_with_reason(self.root)
        self.assertEqual(({p.name for p in scope}, pdfs), ({'Source.md'}, [self.root / self.PDF]))

    def test_scoped_register_change_still_finds_the_unshrunk_duplicate(self):
        new = self.shrunk_bank()
        # The same original lies unshrunk in another source folder: other size than the shrunk copy, same hash as the entry's original.
        other = self.root / NAMES.folder('sources') / 'A — 2' / NAMES.sub('source_material') / 'a.pdf'; other.parent.mkdir(parents=True); other.write_bytes(b'the original')
        git(self.root, 'add', '.'); git(self.root, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'copy')
        self.register([self.entry(self.PDF, b'the first original'), self.entry(new)])
        scope, pdfs, reason = v.scope_with_reason(self.root)
        self.assertIsNotNone(scope)
        self.assertTrue(any(e.startswith('Duplicate PDF') and 'a.pdf' in e and 'new.pdf' in e for e in v.validate(self.root, scope, pdfs, reason)['errors']))

    def test_register_change_that_is_not_only_entries_gives_full_check(self):
        new = self.shrunk_bank()
        first, added = self.entry(self.PDF, b'the first original'), self.entry(new)
        no_size = dict(added); del no_size['original_bytes']
        cases = {
            'removed': lambda: self.register([added]),
            'renamed': lambda: self.register([dict(first, path=self.PDF.replace('k.pdf', 'k2.pdf')), added]),
            'field outside the entries': lambda: self.register([first, added], method='another'),
            'cannot be read': lambda: write_plan(self.root, a.SHRUNK, '{"files": ['),
            'cannot be read as a register': lambda: write_plan(self.root, a.SHRUNK, json.dumps({'files': {'x': 1}})),
            'two entries for one file': lambda: self.register([first, added, added]),
            'lacks the original hash or size': lambda: self.register([first, no_size]),
            'is not found': lambda: self.register([first, self.entry(MATERIAL + '/does-not-exist.pdf')]),
            'was deleted': lambda: (self.root / a.SHRUNK).unlink(),
        }
        for name, change in cases.items():
            change()
            scope, pdfs, reason = v.scope_with_reason(self.root)
            self.assertEqual((scope, pdfs), (None, None), name)
            self.assertTrue(reason, name)
            self.assertEqual(v.scope_from_git(self.root), (None, None), name)
        # No note names the file of the new entry.
        orphan = self.root / MATERIAL / 'unknown.pdf'; orphan.write_bytes(b'x')
        self.register([first, self.entry(MATERIAL + '/unknown.pdf')])
        self.assertIn('no note names', v.scope_with_reason(self.root)[2])
        # Another governing file changed together with the register.
        self.register([first, added])
        self.assertIsNotNone(v.scope_with_reason(self.root)[0])
        write_plan(self.root, a.SHRUNK.rsplit('/', 1)[0] + '/other.json', '{}')
        self.assertEqual(v.scope_from_git(self.root), (None, None))

    def test_new_register_gives_full_check(self):
        p = self.root / self.PDF; p.parent.mkdir(parents=True); p.write_bytes(b'x')
        write_plan(self.root, f'{PEOPLE}/Source.md', NOTE.format(id='person-source', name_text='Source', text_value='Material: ' + self.PDF))
        self.register([self.entry(self.PDF)])
        self.assertEqual(v.scope_with_reason(self.root)[:2], (None, None))
        self.assertIn('is new', v.scope_with_reason(self.root)[2])

    def test_nested_id_is_not_an_id(self):
        write_plan(self.root, f'{PEOPLE}/New.md', NOTE.format(id='person-new', name_text='New', text_value='x').replace(
            "updated: '2026-11-11'\n", "updated: '2026-11-11'\nprovenance:\n- id: person-bo\n  path: p.md\n"))
        self.assertEqual(self.check_text()[1], [])

    def test_quote_to_unchanged_reading_edition(self):
        """a changed statement quoting an unchanged source's reading edition must not get a false quote error."""
        from unittest import mock
        import pdf_contract, local_env
        write_plan(self.root, NAMES.folder('sources') + '/K — 1/' + NAMES.file('reading_edition') + '.md', NOTE.format(id='source-text-k', name_text='K', text_value='x').replace(
            'type: person', 'type: source_text\nformat: ' + term('source-extract-v3')))
        git(self.root, 'add', '.'); git(self.root, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'source')
        quote_text = "text_citations:\n- reading_id: source-text-k\n  anchor: a\n  quote: q\n  reading_sha256: r\n  source_sha256: s\n  review_sha256: v\n"
        write_plan(self.root, f'{PEOPLE}/New.md', NOTE.format(id='person-new', name_text='New', text_value='x').replace("updated: '2026-11-11'\n", "updated: '2026-11-11'\n" + quote_text))
        loaded = []
        with mock.patch.object(local_env, 'check', return_value={'ok': True, 'problems': []}), \
             mock.patch.object(pdf_contract, 'inspect_reading', side_effect=lambda root, p, d, body: loaded.append(d['id']) or {'ok': 1}), \
             mock.patch.object(pdf_contract, 'citation_errors', side_effect=lambda root, c, r: [] if c['reading_id'] in r else ['not loaded']):
            problems_found = self.check_text()[1]
        self.assertEqual(loaded, ['source-text-k'])
        self.assertFalse([e for e in problems_found if 'text citation' in e], problems_found)


if __name__ == '__main__':
    unittest.main()
