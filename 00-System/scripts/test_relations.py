#!/usr/bin/env python3
"""Relation registry: new relations require a justification, the others count as gaps from the cut-off date, related is free."""
import json, tempfile, unittest
from pathlib import Path
import bank_schema
import testbank
import validate
from validate import connection_section_faults, load, premise_links, relation_justifications, repeated_front_fields, stale_block_references

SCHEMA = testbank.types()
NAMES = bank_schema.names()
CONNECTIONS = '## ' + NAMES.heading('connections')
SOURCES, CLAIMS = NAMES.folder('sources'), NAMES.folder('claims')
READING = NAMES.file('reading_edition')


class RelationTests(unittest.TestCase):
    def test_new_relation_requires_line(self):
        d = {'explains': ['[[B]]'], 'updated': '2026-11-05'}
        errors, _ = relation_justifications(d, '# A\n', SCHEMA)
        self.assertEqual(len(errors), 1)
        body = '# A\n\n' + CONNECTIONS + '\n\n- explains [[B]]: the mechanism behind the finding (p. 4)\n'
        self.assertEqual(relation_justifications(d, body, SCHEMA), ([], []))

    def test_classic_relations_are_gaps_only_from_date(self):
        d = {'supports': ['[[B|B]]'], 'updated': '2026-11-05'}
        self.assertEqual(relation_justifications(d, '# A\n', SCHEMA), ([], []))
        d['updated'] = '2026-11-06'
        self.assertEqual(relation_justifications(d, '# A\n', SCHEMA), ([], ['supports [[B]] has no justification line under ' + CONNECTIONS]))

    def test_related_and_structure_need_no_line(self):
        d = {'related': ['[[B]]'], 'topics': ['[[Topic]]'], 'sources': ['[[Source]]'], 'updated': '2026-11-07'}
        self.assertEqual(relation_justifications(d, '# A\n', SCHEMA), ([], []))

    def test_path_links_match_name(self):
        d = {'example_of': ['[[' + NAMES.folder('first_principles') + '/B.md|B]]'], 'updated': '2026-11-07'}
        body = CONNECTIONS + '\n\n- example of [[B]]: the case shows the principle\n'
        self.assertEqual(relation_justifications(d, body, SCHEMA), ([], []))

    def test_older_notes_gaps_are_collected_apart(self):
        # a gap on a note from before the cut-off date is seen in its own list, not hidden.
        d = {'supports': ['[[B]]'], 'explains': ['[[C]]'], 'updated': '2026-11-05'}
        older = []
        errors, gaps = relation_justifications(d, '# A\n', SCHEMA, older)
        self.assertEqual((len(errors), gaps), (1, []))
        self.assertEqual(older, ['supports [[B]] has no justification line under ' + CONNECTIONS])
        d['updated'] = '2026-11-06'
        older = []
        self.assertEqual(len(relation_justifications(d, '# A\n', SCHEMA, older)[1]), 1)
        self.assertEqual(older, [])


class BlockReferenceTests(unittest.TestCase):
    """a block id in a reasoning line must exist in the current reading edition of the sources behind the line."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.notes = {}
        self.cache = {}

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, front, body=''):
        q = self.root / rel
        q.parent.mkdir(parents=True, exist_ok=True)
        q.write_text('---\n' + front + '---\n' + body, encoding='utf-8')
        return q

    def note(self, rel, front, body=''):
        q = self.write(rel, front, body)
        self.notes[q] = load(q)
        return q

    def resolve(self, ref, current):
        name = ref.split('|')[0].split('#')[0].split('/')[-1]
        return next((q for q in self.notes if q.stem == name), None)

    def warnings(self, q):
        d, body = self.notes[q]
        return stale_block_references(self.root, q, d, body, self.notes, self.resolve, self.cache)

    def claim(self, name, source, line):
        return self.note(f'{CLAIMS}/{name}.md', f'id: claim-{name.lower()}\ntype: claim\nsources:\n- "[[{source}]]"\n',
                         f'# {name}\n\nText with b0099 outside the section.\n\n{CONNECTIONS}\n\n{line}\n\n## {NAMES.heading("navigation")}\n\n- b0098\n')

    def test_anchor_in_text_and_stale_id(self):
        self.note(f'{SOURCES}/Source — abc/Source.md', 'id: source-source\ntype: source\n')
        self.write(f'{SOURCES}/Source — abc/{READING}.md', 'id: source-text-1\ntype: source_text\n', 'First paragraph. ^p0001-b0001\n\nSecond paragraph. ^p0001-b0002\n')
        self.write(f'{SOURCES}/Source — abc/{READING} 1.md', 'id: source-text-0\ntype: source_text\nsnapshot_of: source-text-1\n', 'Old. ^p0001-b0009\n')
        self.note(f'{CLAIMS}/B.md', 'id: claim-b\ntype: claim\n', '# B\n')
        ok = self.claim('A', 'Source', '- supports [[B]]: the study says so (p0001-b0002) and b0001.')
        self.assertEqual(self.warnings(ok), [])
        stale = self.claim('C', 'Source', '- supports [[B]]: the study says so (^p0001-b0009, b0023).')
        found = self.warnings(stale)
        self.assertEqual(len(found), 1)
        self.assertIn('b0023, p0001-b0009', found[0])

    def test_manifest_anchors_and_the_linked_notes_source(self):
        self.note(f'{SOURCES}/Own — aaa/Own.md', 'id: source-own\ntype: source\n')
        self.note(f'{SOURCES}/Pdf — bbb/Pdf.md', 'id: source-pdf\ntype: source\n')
        (self.root / '.archive').mkdir()
        (self.root / '.archive/m.json').write_text(json.dumps({'blocks': [{'anchor': 'v3-0123abcd-p0002-b0003', 'page': 2, 'part': 3}]}), encoding='utf-8')
        self.write(f'{SOURCES}/Pdf — bbb/{READING}.md', 'id: source-text-2\ntype: source_text\ntext_manifest: .archive/m.json\n', 'Clean text without anchors.\n')
        self.note(f'{CLAIMS}/B.md', 'id: claim-b\ntype: claim\nsources:\n- "[[Pdf]]"\n', '# B\n')
        a = self.claim('A', 'Own', '- based on [[B]]: the premise is in p0002-b0003.')
        self.assertEqual(self.warnings(a), [])
        c = self.claim('C', 'Own', '- based on [[B]]: the premise is in p0002-b0004.')
        self.assertEqual(len(self.warnings(c)), 1)

    def test_clean_reading_edition_without_addresses_has_no_block(self):
        self.note(f'{SOURCES}/Source — abc/Source.md', 'id: source-source\ntype: source\n')
        self.write(f'{SOURCES}/Source — abc/{READING}.md', 'id: source-text-1\ntype: source_text\n', 'Clean text without anchors.\n')
        self.note(f'{CLAIMS}/B.md', 'id: claim-b\ntype: claim\n', '# B\n')
        a = self.claim('A', 'Source', '- supports [[B]]: see b0018.')
        self.assertEqual(len(self.warnings(a)), 1)

    def test_no_reading_edition_says_nothing(self):
        self.note(f'{SOURCES}/Source — abc/Source.md', 'id: source-source\ntype: source\n')
        self.note(f'{CLAIMS}/B.md', 'id: claim-b\ntype: claim\n', '# B\n')
        a = self.claim('A', 'Source', '- supports [[B]]: see p0001-b0004.')
        self.assertEqual(self.warnings(a), [])


class PremiseLinkTests(unittest.TestCase):
    """body text that names another statement as a premise without the relation."""

    def setUp(self):
        self.a = Path(CLAIMS, 'A.md')
        self.notes = {self.a: ({'type': 'claim'}, ''),
                      Path(f'{CLAIMS}/B.md'): ({'type': 'claim'}, ''),
                      Path(NAMES.folder('first_principles'), 'C.md'): ({'type': 'first_principle'}, ''),
                      Path(NAMES.folder('people'), 'Person.md'): ({'type': 'person'}, '')}
        by_name = {p.stem: p for p in self.notes}
        self.resolve = lambda ref, current: by_name.get(ref.split('/')[-1].removesuffix('.md'))

    def found(self, body, **fields):
        return premise_links(self.a, dict({'type': 'claim', 'origin': 'agent'}, **fields), body, self.notes, self.resolve)

    def test_premise_words_before_a_statement_outside_based_on(self):
        hits = self.found('# A\n\nAs described in [[B]] direction matters most. This builds on the principle [[C|c]].\n')
        self.assertEqual(len(hits), 2)
        self.assertIn('»As described in« about [[B]]', hits[0])
        self.assertIn('[[C]]', hits[1])

    def test_based_on_and_other_targets_are_not_reported(self):
        self.assertEqual(self.found('# A\n\nThis builds on [[B]].\n', based_on=['[[B]]']), [])
        self.assertEqual(self.found('# A\n\nAs described in [[Person]] and [[A]] and [[Does not exist]].\n'), [])
        # A link without premise words, and premise words in another sentence or more than three words away.
        self.assertEqual(self.found('# A\n\nSee also [[B]]. It rests on trust. [[B]] says something else.\n'), [])
        self.assertEqual(self.found('# A\n\nIt builds on a long list of good reasons in [[B]].\n'), [])
        # A word that only contains a premise word is not one.
        self.assertEqual(self.found('# A\n\nRebecause and evensince [[B]] stand here.\n'), [])

    def test_generated_and_relation_sections_and_the_owners_notes_are_left_out(self):
        body = '# A\n\nText.\n\n' + CONNECTIONS + '\n\n- related to [[B]]: as described in [[B]]\n\n## ' + NAMES.heading('counterpoint') + '\n\nSince [[B]] holds.\n'
        self.assertEqual(self.found(body), [])
        text = '# A\n\nAs described in [[B]].\n'
        self.assertEqual(self.found(text, origin=NAMES.field('origin', 'own')), [])
        self.assertEqual(self.found(text, endorsement=NAMES.field('endorsement', 'provisional')), [])
        self.assertEqual(self.found(text, type='source'), [])
        self.assertEqual(len(self.found(text)), 1)


class RepeatedFieldTests(unittest.TestCase):
    """a top-level field that stands twice in the front matter; YAML reads only the last."""

    def test_clean_front_matter(self):
        fm = "\nid: a\nrelated:\n- '[[B]]'\nai_history:\n- date: '2026-12-01'\n  action: relations\n  scope:\n  - related: one line\nnote: |\n  related: text in a block\n"
        self.assertEqual(repeated_front_fields(fm), [])

    def test_hidden_value_is_named(self):
        fm = "\nid: a\nrelated:\n- '[[B]]'\n- '[[C]]'\ntype: claim\nrelated:\n- '[[B]]'\n"
        faults = repeated_front_fields(fm)
        self.assertEqual(len(faults), 1)
        self.assertIn('`related` stands 2 times', faults[0])
        self.assertIn('which hides: [[C]]', faults[0])
        self.assertNotIn('[[B]]', faults[0])

    def test_same_values_and_scalar(self):
        self.assertIn('hold nothing the last does not', repeated_front_fields("\nrelated:\n- '[[B]]'\nrelated:\n- '[[B]]'\n")[0])
        faults = repeated_front_fields("\nupdated: '2026-11-01'\nid: a\nupdated: '2026-11-14'\nupdated: '2026-11-14'\n")
        self.assertIn('`updated` stands 3 times', faults[0])
        self.assertIn('which hides: 2026-11-01', faults[0])

    def test_load_remembers_the_fault_per_note(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / 'A.md'
            p.write_text("---\nid: a\nrelated:\n- '[[B]]'\n- '[[C]]'\nrelated:\n- '[[B]]'\n---\n# A\n", encoding='utf-8')
            d, _ = load(p)
            self.assertEqual(d['related'], ['[[B]]'])
            self.assertEqual(len(validate.REPEATED_FIELDS[p]), 1)
            p.write_text("---\nid: a\nrelated:\n- '[[B]]'\n- '[[C]]'\n---\n# A\n", encoding='utf-8')
            load(p)
            self.assertNotIn(p, validate.REPEATED_FIELDS)


class ConnectionSectionTests(unittest.TestCase):
    """a doubled connections heading and blocks that stand more than once under it."""
    BLOCK = 'The tension arises between the wish for a stable, uniform organisation and the need to solve tasks efficiently.'

    def test_clean_section_and_short_labels(self):
        body = '# A\n\n' + CONNECTIONS + '\n\n- supports [[B]]: p. 4\n\nHistorical relation: related-principle; active.\n\nHistorical relation: related-principle; active.\n'
        self.assertEqual(connection_section_faults(body), [])
        self.assertEqual(connection_section_faults('# A\n\nText.\n'), [])

    def test_repeated_block(self):
        body = ('# A\n\n' + CONNECTIONS + '\n\n%s\n\n%s\n\n%s\n\n## Navigation\n') % (self.BLOCK, self.BLOCK, self.BLOCK)
        faults = connection_section_faults(body)
        self.assertEqual(len(faults), 1)
        self.assertIn('up to 3 times', faults[0])

    def test_doubled_heading(self):
        body = ('# A\n\n' + CONNECTIONS + '\n\n%s\n\n## Other\n\nText.\n\n' + CONNECTIONS + '\n\n%s\n') % (self.BLOCK, self.BLOCK)
        faults = connection_section_faults(body)
        self.assertEqual(len(faults), 2)
        self.assertIn('stands 2 times', faults[0])


if __name__ == '__main__':
    unittest.main()
