#!/usr/bin/env python3
"""merge_notes.py redirects links in every form and checks the relations before anything is written."""
import sys, tempfile, unittest
from pathlib import Path
from unittest import mock
import testbank
import merge_notes

NOTE = "---\nid: %s\ntype: %s\norigin: agent\ncreated: '2026-11-01'\nupdated: '2026-11-01'\n%s---\n# %s\n\n%s\n"
LONG = 'A very long title about how leaders can build trust in teams that work across many different countries and time zones'


class MergeLinks(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup); self.root = Path(td.name).resolve()
        testbank.copy_types(self.root)
        for f in ('00-Settings', '11-Claims', '15-Opinions', '34-Conversations', '20-Topics'):
            (self.root / f).mkdir()
        p = mock.patch.object(merge_notes, 'R', self.root); p.start(); self.addCleanup(p.stop)

    def note(self, rel, id, kind='claim', front='', text='Text.'):
        p = self.root / rel; p.write_text(NOTE % (id, kind, front, p.stem, text), encoding='utf-8'); return p

    def run_merge(self, *args):
        out = []
        with mock.patch.object(sys, 'argv', ['merge_notes.py', *args]), mock.patch('builtins.print', side_effect=lambda *a: out.append(' '.join(map(str, a)))):
            merge_notes.main()
        return '\n'.join(out)

    def test_path_markdown_and_folded_links_follow(self):
        keep = self.note('11-Claims/Keep.md', 'c1'); dup = self.note('11-Claims/%s.md' % LONG, 'c2')
        scope = "ai_history:\n- date: '2026-11-02'\n  action: relations\n  scope:\n  - Supports [[%s]]\n  log: '[[Log]]'\n" % LONG
        folded = "supports:\n- '[[%s\n  %s]]'\n" % tuple(LONG.rsplit(' ', 6)[0:1] + [' '.join(LONG.rsplit(' ', 6)[1:])])
        other = self.note('11-Claims/Other.md', 'c3', front=folded + scope, text='\n'.join([
            'Path: [[11-Claims/%s.md|%s]] and [[11-Claims/%s]].' % (LONG, LONG, LONG),
            'Alias: [[11-Claims/%s|the old one]] and section [[%s#Scope]].' % (LONG, LONG),
            'Markdown: [%s](<%s.md>) and [see here](%s.md#Scope%%20and%%20limits).' % (LONG, LONG, LONG.replace(' ', '%20')),
            'Other: [[15-Opinions/%s]] and [outside](https://example.org/%s.md).' % (LONG, LONG.replace(' ', '%20'))]))
        log = self.note('34-Conversations/Log.md', 'l1', 'conversation', text='From another folder: [link](<../11-Claims/%s.md>).' % LONG)
        self.run_merge('11-Claims/Keep.md', '11-Claims/%s.md' % LONG, '--apply', '--reason', 'same claim')
        self.assertFalse(dup.exists())
        text_value = other.read_text(encoding='utf-8')
        self.assertIn("supports:\n- '[[Keep]]'\n", text_value)
        self.assertIn('  - Supports [[%s]]\n' % LONG, text_value)  # the scope says what was done then
        self.assertIn('Path: [[11-Claims/Keep.md|Keep]] and [[11-Claims/Keep]].', text_value)
        self.assertIn('Alias: [[11-Claims/Keep|the old one]] and section [[Keep#Scope]].', text_value)
        self.assertIn('Markdown: [Keep](<Keep.md>) and [see here](Keep.md#Scope%20and%20limits).', text_value)
        self.assertIn('Other: [[15-Opinions/%s]] and [outside](https://example.org/%s.md).' % (LONG, LONG.replace(' ', '%20')), text_value)
        self.assertIn('[link](<../11-Claims/Keep.md>)', log.read_text(encoding='utf-8'))
        self.assertNotIn(LONG, keep.read_text(encoding='utf-8').split('---', 2)[1].replace('aliases:\n- ' + LONG, ''))

    def test_duplicates_generated_navigation_is_not_copied(self):
        """the duplicate's type line and navigation are generated; the kept note keeps only its own."""
        import navigation
        keep = self.note('11-Claims/Keep.md', 'c1', text='The kept text.')
        dup = self.note('11-Claims/Duplicate.md', 'c2', text='Text of the duplicate itself.')
        bank = navigation.Bank(self.root)
        for p in (keep, dup):
            text_value = navigation.own_text(bank, p)
            self.assertEqual(len(navigation.NAVIGATION.findall(text_value)), 1)
            p.write_text(text_value, encoding='utf-8')
        self.run_merge('11-Claims/Keep.md', '11-Claims/Duplicate.md', '--apply', '--reason', 'same claim')
        text_value = keep.read_text(encoding='utf-8')
        self.assertEqual(len(navigation.NAVIGATION.findall(text_value)), 1)
        self.assertEqual(len(navigation.TYPE_LINE.findall(text_value)), 1)
        self.assertEqual(text_value.count(navigation.LAST_LINE), 1)
        self.assertIn('Text of the duplicate itself.', text_value)
        self.assertLess(text_value.index('Text of the duplicate itself.'), navigation.NAVIGATION.search(text_value).start())

    def test_only_origin_makes_links_plain_text(self):
        self.note('11-Claims/Keep.md', 'c1'); self.note('15-Opinions/Figure.md', 'o1', 'opinion')
        other = self.note('11-Claims/Other.md', 'c3', text='[[15-Opinions/Figure|the figure]], [[Figure]] and [Figure](<../15-Opinions/Figure.md>).')
        self.run_merge('11-Claims/Keep.md', '15-Opinions/Figure.md', '--only-origin', '--apply', '--reason', 'not a note of its own')
        self.assertIn('the figure, Figure and Figure.', other.read_text(encoding='utf-8'))

    def test_relation_that_would_break_is_refused_before_writing(self):
        keep = self.note('11-Claims/Keep.md', 'c1', front="supports:\n- '[[View]]'\n")
        dup = self.note('11-Claims/Duplicate.md', 'c2', front="answers:\n- '[[Other]]'\nrelated:\n- '[[Keep]]'\n")
        self.note('15-Opinions/View.md', 'o1', 'opinion'); self.note('11-Claims/Other.md', 'c3')
        before = keep.read_bytes()
        self.assertIn('--apply would be refused', self.run_merge('11-Claims/Keep.md', '11-Claims/Duplicate.md'))
        with self.assertRaises(SystemExit) as e:
            self.run_merge('11-Claims/Keep.md', '11-Claims/Duplicate.md', '--apply')
        self.assertIn('Keep.md: supports may not point to opinion (View)', str(e.exception))
        self.assertIn('Keep.md: answers may not point to claim (Other)', str(e.exception))
        self.assertTrue(dup.exists()); self.assertEqual(keep.read_bytes(), before)

    def test_incoming_relation_checked_against_kept_type_and_no_self_link(self):
        keep = self.note('11-Claims/Keep.md', 'c1'); self.note('11-Claims/Duplicate.md', 'c2', front="related:\n- '[[Keep]]'\n")
        other = self.note('11-Claims/Other.md', 'c3', front="supports:\n- '[[Duplicate]]'\n")
        self.assertEqual(merge_notes.relation_problems(keep, [self.root / '11-Claims/Duplicate.md'], merge_notes.merge(keep, [self.root / '11-Claims/Duplicate.md'], False, 'r', '2026-12-01'), [other]), [])
        opinion = merge_notes.merge(keep, [self.root / '11-Claims/Duplicate.md'], False, 'r', '2026-12-01').replace(b'type: claim', b'type: opinion')
        self.assertEqual(merge_notes.relation_problems(keep, [self.root / '11-Claims/Duplicate.md'], opinion, [other]), ['11-Claims/Other.md: supports may not point to opinion (Keep)'])
        self.run_merge('11-Claims/Keep.md', '11-Claims/Duplicate.md', '--apply')
        self.assertNotIn('[[Keep]]', keep.read_text(encoding='utf-8').split('---', 2)[1])
        self.assertIn("supports:\n- '[[Keep]]'", other.read_text(encoding='utf-8'))


    def test_dry_run_lists_relinked_files_and_owner_files_need_the_owner(self):
        # the night must see which files a merge touches; the owner's notes, .system and 00-Settings are closed without the owner.
        self.note('11-Claims/Keep.md', 'c1'); dup = self.note('11-Claims/Duplicate.md', 'c2')
        self.note('11-Claims/Other.md', 'c3', text='See [[Duplicate]].')
        own = self.note('15-Opinions/Mine.md', 'o1', 'opinion', front="endorsement: provisional\n", text='See [[Duplicate]].')
        page = self.note('.system/Page.md', 's1', 'system', text='See [[Duplicate]].')
        register = self.note('00-Settings/Register.md', 's2', 'system', text='See [[Duplicate]].')
        out = self.run_merge('11-Claims/Keep.md', '11-Claims/Duplicate.md')
        # The program folder is hidden and holds no notes: a rule note there is not relinked and not listed.
        self.assertIn('--- Links would be redirected in 3 files:\n- 00-Settings/Register.md (the bank\'s own page)\n- 11-Claims/Other.md\n- 15-Opinions/Mine.md (the owner\'s own note)', out)
        self.assertIn('[[Duplicate]]', page.read_text(encoding='utf-8'))
        self.assertIn('--apply needs --owner-present', out)
        self.assertEqual(merge_notes.closed_without_owner(self.root / '.system/templates/Template – claim.md'), 'template')
        self.assertIn('[[Duplicate]]', own.read_text(encoding='utf-8'))  # the dry run writes nothing
        with self.assertRaises(SystemExit) as e:
            self.run_merge('11-Claims/Keep.md', '11-Claims/Duplicate.md', '--apply', '--reason', 'same')
        self.assertIn('Closed without the owner', str(e.exception))
        self.assertTrue(dup.exists()); self.assertIn('[[Duplicate]]', page.read_text(encoding='utf-8')); self.assertIn('[[Duplicate]]', register.read_text(encoding='utf-8'))
        self.run_merge('11-Claims/Keep.md', '11-Claims/Duplicate.md', '--apply', '--reason', 'same', '--owner-present')
        self.assertFalse(dup.exists()); self.assertIn('[[Keep]]', own.read_text(encoding='utf-8'))

    def test_the_owners_note_is_not_merged_without_the_owner(self):
        self.note('15-Opinions/Keep.md', 'o1', 'opinion'); dup = self.note('15-Opinions/Mine.md', 'o2', 'opinion', front="origin_note: x\nendorsement: provisional\n")
        with self.assertRaises(SystemExit):
            self.run_merge('15-Opinions/Keep.md', '15-Opinions/Mine.md', '--apply', '--reason', 'same')
        self.assertTrue(dup.exists())


if __name__ == '__main__':
    unittest.main()
