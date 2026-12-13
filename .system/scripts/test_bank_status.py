#!/usr/bin/env python3
"""bank_status.py: known leftovers, open improvements and the owner's notes are read from the files."""
import tempfile, unittest
from pathlib import Path
import bank_schema
from bank_status import known_leftovers, improvements, owner_notes, purpose, purpose_layer, source_metadata


def write_plan(root, rel, text_value):
    p = Path(root) / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text_value, encoding='utf-8')


def fb(nid, status):
    return ('\n## %s – Title %s\n\n| | |\n| --- | --- |\n| Kind | rule-gap |\n| Area | `x` |\n'
            '| Consequence | traceability |\n| Status | %s |\n\n### Occurrences\n\n- 2026-11-01: a [[Log]]\n'
            '- 2026-11-02: b [[Log]]\n\n### Decisions\n\n' % (nid, nid, status))


class BankStatusTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup); self.root = td.name

    def test_known_leftovers_and_date(self):
        write_plan(self.root, '00-Settings/Curation status.md',
              '# C\n\nCurrent status, counted 2026-11-05.\n\n## Known leftovers\n\n- First\n  continued\n- Second\n\n## Clean-up\n\n- not included\n')
        self.assertEqual(known_leftovers(self.root), ('2026-11-05', ['First continued', 'Second']))

    def test_lacks_status_page(self):
        self.assertEqual(known_leftovers(self.root), (None, []))

    def test_only_open_improvements(self):
        write_plan(self.root, '00-Settings/Improvements.md',
              '# I\n' + fb('IMP-001', 'works') + fb('IMP-002', 'proposed') + fb('IMP-003', 'candidate') + fb('IMP-004', 'done'))
        result_out = improvements(self.root)
        self.assertEqual(list(result_out), ['candidate', 'proposed'])
        self.assertEqual(result_out['proposed'], [dict(id='IMP-002', title='Title IMP-002', occurrences=2)])

    def test_owner_notes_as_trace_protect(self):
        write_plan(self.root, '15-Opinions/a.md', '---\nid: a\ntype: opinion\norigin: own\n---\n')
        write_plan(self.root, '15-Opinions/b.md', '---\nid: b\ntype: opinion\norigin: agent\n---\n')
        write_plan(self.root, '11-Claims/c.md', '---\nid: c\ntype: claim\nendorsement: provisional\n---\n')
        write_plan(self.root, '30-Own-words/d.md', '---\nid: d\ntype: own_words\n---\n')
        self.assertEqual(owner_notes(self.root), {'claim': 1, 'opinion': 1, 'own_words': 1})


class PurposeTests(unittest.TestCase):
    """the purpose layers, ideas and texts, and the sources' metadata gaps."""

    def setUp(self):
        td = tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup); self.root = td.name

    def test_layers_from_a_purpose_in_another_locale(self):
        # Purpose may be written in another language than the bank's names: the Danish heading and column are read too.
        da = bank_schema.locale(bank_schema.SYSTEM_ROOT, 'da')
        write_plan(self.root, '00-Settings/Purpose.md', '# P\n\n## %s\n\n| %s | Where it is found today |\n'
              '| --- | --- |\n| Reads | Sources. |\n| Wants | No object type. |\n\n## Other\n\n| X | Y |\n'
              % (da['headings']['purpose_status'], da['texts']['purpose_layer_column'].capitalize()))
        self.assertEqual(purpose_layer(self.root), [('Reads', 'Sources.'), ('Wants', 'No object type.')])

    def test_layers_from_an_english_purpose(self):
        write_plan(self.root, '00-Settings/Purpose.md', '## Status of the purpose\n\n| Layer | Today |\n| --- | --- |\n| Reads | a |\n| Wants | b |\n')
        write_plan(self.root, '10-Sources/K — 1/K.md', '---\nid: k\ntype: source\n---\n')
        self.assertEqual([(x['layer'], bool(x['numbers'])) for x in purpose(self.root)['layer']], [('Reads', True), ('Wants', False)])

    def test_metadata_gaps(self):
        source_items = [dict(url='https://www.linkedin.com/feed/'), dict(url='https://www.linkedin.com/feed', published='2026-01-01'),
                  dict(url='unknown', published='unknown'), dict(url='https://a.dk/x', published='2025-01-01')]
        self.assertEqual(source_metadata(source_items), dict(sources_without_url=1, sources_without_date=2,
                         sources_with_shared_url=dict(count=2, urls={'https://www.linkedin.com/feed': 2})))

    def test_counts_per_layer(self):
        write_plan(self.root, '00-Settings/Purpose.md', '## Status of the purpose\n\n| Layer | Today |\n| --- | --- |\n'
              '| Reads | a |\n| Thinks | b |\n| Does | c |\n| Wants | d |\n')
        write_plan(self.root, '10-Sources/K — 1/K.md', '---\nid: k\ntype: source\nurl: unknown\n---\n')
        write_plan(self.root, '10-Sources/K — 1/Reading-edition.md', '---\nid: l\ntype: source_text\n---\n')
        write_plan(self.root, '11-Claims/a.md', '---\nid: a\ntype: claim\norigin: agent\n---\n')
        write_plan(self.root, '15-Opinions/b.md', '---\nid: b\ntype: opinion\norigin: own\n---\n')
        write_plan(self.root, '36-Projects/p.md', '---\nid: p\ntype: project\nstatus: active\n---\n')
        write_plan(self.root, '34-Conversations/Journal/j.md', '---\nid: j\ntype: conversation\nkind: journal\n---\n')
        write_plan(self.root, '33-Writing/Medium/t.md', '---\nid: t\ntype: piece\nstatus: draft\n---\n')
        result_out = purpose(self.root)
        self.assertEqual([(x['layer'], x['numbers']) for x in result_out['layer']], [
            ('Reads', dict(sources=1, statements_from_sources=1)),
            ('Thinks', dict(own_and_endorsed_statements=1, own_words=0)),
            ('Does', dict(projects=dict(by_status={'active': 1}, open_by_kind={'no kind': 1}, finished_not_archived=[]), journal_entries=1)),  # project folders
            ('Wants', {})])
        self.assertEqual(result_out['ideas_and_pieces'], dict(ideas={}, writings={'draft': 1}))
        self.assertEqual(result_out['sources_metadata']['sources_without_url'], 1)


class SourceCheckQueueTests(unittest.TestCase):
    """The source-check queue selects by check depth, not only by source_check."""

    def test_queue_by_check_depth(self):
        import source_check_queue as scq
        td = tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup); root = Path(td.name)
        for name_text, rd in (('Read', 'full'), ('Unread', 'unknown')):
            write_plan(root, '10-Sources/%s — x/Source-material/o.pdf' % name_text, 'x')
            write_plan(root, '10-Sources/%s — x/%s.md' % (name_text, name_text), '---\nid: s-%s\ntype: source\nread_depth: %s\nmaterials:\n- kind: original-file\n  path: 10-Sources/%s — x/Source-material/o.pdf\n---\n' % (name_text.lower(), rd, name_text))
        def statement_list(file_path, source_item, cd, sc='checked'):
            write_plan(root, '11-Claims/%s.md' % file_path, '---\nid: c-%s\ntype: claim\norigin: agent\nsource_check: %s\ncheck_depth: %s\nsources:\n- \'[[%s]]\'\n---\n' % (file_path.lower(), sc, cd, source_item))
        statement_list('A', 'Read', 'context'); statement_list('B', 'Read', 'passage'); statement_list('C', 'Unread', 'passage'); statement_list('D', 'Unread', 'none', 'unchecked')
        write_plan(root, '11-Claims/E.md', "---\nid: e\ntype: claim\norigin: own\nsource_check: unchecked\nsources:\n- '[[Unread]]'\n---\n")
        q = scq.queue(root)
        self.assertEqual(q['claims_by_check_depth'], {'context': 1, 'passage': 2, 'none': 1})
        self.assertEqual(q['sources_by_read_depth'], {'full': 1, 'unknown': 1})
        self.assertEqual([(r['source'].split('/')[1], r['below_context'], r['unchecked_claims']) for r in q['next']],
                         [('Unread — x', 2, 2), ('Read — x', 1, 0)])


if __name__ == '__main__':
    unittest.main()
