#!/usr/bin/env python3
"""Read depth and check depth: rules in validate, statements, search, the overview and the source note."""
import json, shutil, tempfile, unittest
from pathlib import Path
from unittest import mock
import testbank
import yaml
import depth_levels as kd
import bank_schema
import topic_overview, search, statements
from validate import validate
from test_ingest_tools import ACTOR, SPEC, bank
import create_source_note

ROOT = Path(__file__).resolve().parents[1]
NAMES = bank_schema.names()
T = NAMES.text
SOURCES, CLAIMS, OPINIONS = NAMES.folder('sources'), NAMES.folder('claims'), NAMES.folder('opinions')
READING = NAMES.file('reading_edition')
SOURCE_CHECK = '## ' + NAMES.heading('source_check')


def note(root, folder, name, meta, body='Text.'):
    meta = dict(dict(id='note-' + name.lower().replace(' ', '-'), origin='agent', method='generated', created='2026-11-07',
                     updated='2026-11-07', domains=['cooking']), **meta)
    (root / folder).mkdir(parents=True, exist_ok=True)
    (root / folder / f'{name}.md').write_text('---\n' + yaml.safe_dump(meta, allow_unicode=True) + '---\n' + body + '\n', encoding='utf-8')


def source_item(**extra):
    return dict(type='source', kind='article', status='processed', url='unknown', reference='unknown', published='unknown', materials=[], **extra)


def assertion(**extra):
    d = dict(type='claim', kind='assertion', status='assessed', sources=['[[Source]]'], source_check='checked', confidence='low')
    d.update(extra)
    return d


LOCATION = SOURCE_CHECK + '\n\nChecked against p. 4 in the original.'


class RulesTests(unittest.TestCase):
    """The helper functions that all tools use."""

    def test_order_and_derivation(self):
        self.assertEqual(kd.max_allowed(['partial', 'main-text']), 'context')  # several sources: the best read
        self.assertEqual(kd.max_allowed(['partial', 'unknown']), 'passage')
        self.assertEqual(kd.max_allowed(['full'], located=False), 'summary')
        self.assertEqual(kd.highest(['passage', 'context', 'none']), 'context')
        self.assertEqual(kd.lowest(['context', 'summary']), 'summary')
        self.assertEqual(kd.lowest([]), 'none')

    def test_owner_notes_get_no_check_depth(self):
        self.assertFalse(kd.needs_check_depth(dict(type='opinion', origin='own')))
        self.assertFalse(kd.needs_check_depth(dict(type='opinion', origin='agent', endorsement='provisional')))
        self.assertTrue(kd.needs_check_depth(dict(type='first_principle', origin='agent')))
        self.assertFalse(kd.needs_check_depth(dict(type='tension')))

    def test_source_location(self):
        for text_value in ('PDF page 3', 'p. 12', 'timecode 00:01:02', 'section 4', 'at 12:30', 'the blocks p0001-b0061–p0001-b0065'):
            self.assertTrue(kd.has_location({}, SOURCE_CHECK + '\n\n' + text_value + '\n'), text_value)
        self.assertFalse(kd.has_location({}, SOURCE_CHECK + '\n\nAgrees with the summary.\n'))
        self.assertFalse(kd.has_location({}, '## ' + NAMES.heading('scope') + '\n\np. 4\n'))
        self.assertTrue(kd.has_location(dict(text_citations=[{}]), ''))

    def test_bank_is_strict(self):
        self.assertTrue(json.loads((ROOT / '00-System/types.json').read_text(encoding='utf-8'))['depth']['depth_strict'])

    def test_type_registry(self):
        depth_name = kd.bank_schema.types(ROOT)['depth']  # the keys in types.json in the bank's language
        self.assertEqual(depth_name['read_depth'], kd.READ)
        self.assertEqual(depth_name['check_depth'], kd.CHECK)


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name); self.addCleanup(self.tmp.cleanup)
        testbank.copy_types(self.root)

    def source_item(self, **extra):
        note(self.root, SOURCES, 'Source', source_item(**extra))

    def problems_found(self, name_text):
        return [e for e in validate(self.root)['errors'] if e.startswith(name_text)]

    def test_missing_fields_are_warnings_when_not_strict(self):
        p = self.root / '00-System/types.json'; t = json.loads(p.read_text(encoding='utf-8')); t['depth']['depth_strict'] = False; p.write_text(json.dumps(t), encoding='utf-8')
        self.source_item(); note(self.root, CLAIMS, 'P', assertion(), LOCATION)
        r = validate(self.root)
        self.assertEqual([e for e in r['errors'] if e.startswith(('P.md', 'Source.md'))], [])
        self.assertEqual(r['depth_warnings'], {'missing check_depth': 1, 'missing read_depth': 1})

    def test_missing_fields_are_errors_when_strict(self):
        p = self.root / '00-System/types.json'; t = json.loads(p.read_text(encoding='utf-8')); t['depth']['depth_strict'] = True; p.write_text(json.dumps(t), encoding='utf-8')
        self.source_item(); note(self.root, CLAIMS, 'P', assertion())
        self.assertIn('missing check_depth', ' '.join(self.problems_found('P.md')))
        self.assertIn('missing read_depth', ' '.join(self.problems_found('Source.md')))

    def test_context_requires_body_text(self):
        for rd in ('partial', 'summary', 'unknown', None):
            extra = {} if rd is None else dict(read_depth=rd, read_scope='pp. 1–3')
            self.source_item(**extra); note(self.root, CLAIMS, 'P', assertion(check_depth='context'), LOCATION)
            self.assertIn('needs a source with read_depth', ' '.join(self.problems_found('P.md')), rd)
        self.source_item(read_depth='main-text', read_scope='the whole body text, pp. 1–20', read_date='2026-11-07')
        self.assertEqual(self.problems_found('P.md'), [])
        self.assertEqual(self.problems_found('Source.md'), [])

    def test_multiple_sources_give_the_best_read(self):
        self.source_item(read_depth='partial', read_scope='pp. 1–3')
        note(self.root, SOURCES, 'Other', source_item(read_depth='full', read_scope='everything'))
        note(self.root, CLAIMS, 'P', assertion(sources=['[[Source]]', '[[Other]]'], check_depth='context'), LOCATION)
        self.assertEqual(self.problems_found('P.md'), [])

    def test_context_and_passage_requires_location_and_check(self):
        self.source_item(read_depth='full', read_scope='everything')
        note(self.root, CLAIMS, 'P', assertion(check_depth='passage'), SOURCE_CHECK + '\n\nAgrees.')
        self.assertIn('without a bound citation, source location or verbatim quote', ' '.join(self.problems_found('P.md')))
        note(self.root, CLAIMS, 'P', assertion(check_depth='passage', source_check='unchecked'), LOCATION)
        self.assertIn('needs source_check', ' '.join(self.problems_found('P.md')))
        note(self.root, CLAIMS, 'P', assertion(check_depth='summary', source_check='unchecked'), 'No location.')
        self.assertEqual(self.problems_found('P.md'), [])

    def test_read_depth_requires_documentation(self):
        for rd in ('full', 'main-text', 'partial'):
            self.source_item(read_depth=rd)
            self.assertIn('without read_scope', ' '.join(self.problems_found('Source.md')), rd)
        note(self.root, SOURCES, 'Source', source_item(read_depth='full'), '## ' + NAMES.heading('assessment') + '\n\nAll 12 pages were read 2026-11-07.')
        self.assertEqual(self.problems_found('Source.md'), [])
        self.source_item(read_depth='summary')
        self.assertEqual(self.problems_found('Source.md'), [])

    def test_invalid_values_and_wrong_types(self):
        self.source_item(read_depth='entirely', read_date='yesterday')
        f = ' '.join(self.problems_found('Source.md'))
        self.assertIn('invalid read_depth', f); self.assertIn('invalid read_date', f)
        note(self.root, CLAIMS, 'P', assertion(check_depth='thorough', read_depth='full'))
        f = ' '.join(self.problems_found('P.md'))
        self.assertIn('invalid check_depth', f); self.assertIn('exist only on sources', f)
        note(self.root, NAMES.folder('people'), 'Anne', dict(type='person'))
        note(self.root, OPINIONS, 'H', dict(type='opinion', kind='opinion', status='assessed', by=['[[Anne]]'], origin='own',
                                            source_check='unchecked', check_depth='none', sources=['[[Source]]']))
        self.assertIn('check_depth exists only on statements from sources', ' '.join(self.problems_found('H.md')))


class SourceNoteTests(unittest.TestCase):
    def test_new_source_gets_unknown_read_depth(self):
        t, root = bank(); self.addCleanup(t.cleanup)
        problems_found, plan = create_source_note.plan_item(root, SPEC, ACTOR, '2026-11-07')
        self.assertEqual(problems_found, [])
        text_value = plan['bytes'].decode()
        self.assertIn('read_depth: unknown', text_value); self.assertIn('read_scope: unknown', text_value)


PDF = dict(kind='pdf', page=2, quote='q')
TXT = dict(kind='text_finding', section='00:01:02', paragraph=3)


class StatementTests(unittest.TestCase):
    def setUp(self):
        self.t, self.root = bank(); self.addCleanup(self.t.cleanup)
        (self.root / SOURCES / 'K').mkdir(); (self.root / SOURCES / 'K' / (READING + '.md')).write_text('---\ntype: source_text\n---\nx', encoding='utf-8')
        self.set_source('partial')
        (self.root / CLAIMS / 'Old.md').write_text('---\nid: c\ntype: claim\norigin: agent\nsources: []\nsource_check: checked\ncheck_depth: context\n---\n# Old\n', encoding='utf-8')
        (self.root / CLAIMS / 'Also old.md').write_text('---\nid: d\ntype: claim\norigin: agent\nsources: []\nsource_check: checked\nconfidence: low\n---\n# Also old\n', encoding='utf-8')

    def set_source(self, rd):
        (self.root / SOURCES / 'K' / 'K.md').write_text('---\nid: k\ntype: source\npublisher:\n- \'[[X]]\'\nread_depth: %s\n---\n# K\n' % rd, encoding='utf-8')  # a source always has a sender

    def spec(self, items=None, **new_item):
        n = dict(type='claim', kind='assertion', title='A finding', domains=['cooking'], topics=['Sourdough and baking'], by=['Anne Harper'],
                 summary='s', scope_section='a', check='k', counterpoint='m', confidence='low')
        n.update(new_item)
        return dict(actor='', date='2026-11-07', sources=dict(K=dict(link='[[K]]', reading=f'{SOURCES}/K/{READING}.md')),
                    items=items or [dict(source='K', quote='q', new=n)])

    def build_statements(self, spec, quote_text=PDF):
        problems_found, plans = statements.check_results(self.root, spec, citer=lambda *a: (quote_text, None))
        self.assertEqual(problems_found, [])
        return yaml.safe_load(statements.build_statements(self.root, plans[0], ACTOR, '2026-11-07')[1].decode().split('---')[1]), \
            statements.build_statements(self.root, plans[0], ACTOR, '2026-11-07')[1].decode()

    def test_passage_when_source_is_not_fully_read(self):
        d, text_value = self.build_statements(self.spec())
        self.assertEqual(d['check_depth'], 'passage')
        self.assertIn(T('statement_location_depth', source_location=T('statement_loc_pdf_page', page_part=2), depth_name='passage'), text_value)

    def test_context_when_source_is_read(self):
        self.set_source('main-text')
        self.assertEqual(self.build_statements(self.spec())[0]['check_depth'], 'context')

    def test_text_finding_writes_source_location_in_source_check(self):
        d, text_value = self.build_statements(self.spec(), TXT)
        body = text_value.split('---', 2)[2]
        self.assertTrue(kd.has_location(d, body), body)

    def test_location_ref_follows_reading_edition_form(self):
        page_6 = T('prepare_heading_page', page=6)  # the page heading of a machine PDF extract
        self.assertEqual(statements.location_ref(dict(kind='text_finding', section=page_6, paragraph=10)), ('PDF page 6', 'PDF page 6, paragraph 10 in the reading edition'))
        self.assertEqual(statements.location_ref(dict(kind='text_finding', section='00:01:02', paragraph=3))[0], 'timecode 00:01:02')
        self.assertEqual(statements.location_ref(dict(kind='text_finding', section='Method', paragraph=2))[0], 'the section »Method«')
        self.assertEqual(statements.location_ref(dict(kind='pdf', page=4)), ('PDF page 4', 'PDF page 4'))
        for c in (dict(kind='text_finding', section=page_6, paragraph=10), dict(kind='text_finding', section='Method', paragraph=2)):
            self.assertTrue(kd.has_location({}, SOURCE_CHECK + '\n\nSource location: %s.\n' % statements.location_ref(c)[1]), c)

    def test_cannot_set_higher_than_allowed(self):
        problems_found, _ = statements.check_results(self.root, self.spec(check_depth='context'), citer=lambda *a: (PDF, None))
        self.assertTrue(any('higher than allowed' in f for f in problems_found), problems_found)
        self.assertEqual(self.build_statements(self.spec(check_depth='summary'))[0]['check_depth'], 'summary')
        problems_found, _ = statements.check_results(self.root, self.spec(check_depth='thorough'), citer=lambda *a: (PDF, None))
        self.assertTrue(any('invalid check_depth' in f for f in problems_found), problems_found)

    def test_existing_keeps_the_highest(self):
        d, _ = self.build_statements(self.spec(items=[dict(source='K', quote='q', existing=dict(path=f'{CLAIMS}/Old.md', check='k'))]))
        self.assertEqual(d['check_depth'], 'context')
        d, text_value = self.build_statements(self.spec(items=[dict(source='K', quote='q', existing=dict(path=f'{CLAIMS}/Also old.md', check='k'))]))
        self.assertEqual(d['check_depth'], 'passage')
        self.assertEqual(list(d).index('check_depth'), list(d).index('source_check') + 1)
        self.assertIn('Check depth for this source: passage', text_value)


class SearchAndOverviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name); self.addCleanup(self.tmp.cleanup)
        note(self.root, SOURCES, 'Source on trust', source_item(read_depth='main-text', read_scope='everything', topics=['[[Trust]]']))
        note(self.root, CLAIMS, 'Trust A', assertion(check_depth='context', topics=['[[Trust]]']), LOCATION)
        note(self.root, CLAIMS, 'Trust B', assertion(check_depth='passage', topics=['[[Trust]]']), LOCATION)
        note(self.root, CLAIMS, 'Trust C', assertion(topics=['[[Trust]]']))
        note(self.root, OPINIONS, 'Trust owner', dict(type='opinion', kind='opinion', origin='own', topics=['[[Trust]]']))
        note(self.root, NAMES.folder('tensions'), 'Trust tension', dict(type='tension', kind='dilemma', status='confirmed-by-agent',
                                                                      between=['[[Trust A]]', '[[Trust B]]', '[[Trust owner]]'], topics=['[[Trust]]']))
        note(self.root, NAMES.folder('topics'), 'Trust', dict(type='topic', kind='subdomain', parent=['[[Leadership]]']))
        note(self.root, NAMES.folder('topics'), 'Leadership', dict(type='topic', kind='domain'))
        (self.root / '00-System').mkdir(exist_ok=True)

    def test_search_shows_and_filters_check_depth(self):
        rows = {Path(r['path']).stem: r for r in search.search('trust', root=self.root, rebuild=True)}
        self.assertEqual(rows['Trust A']['check_depth'], 'context')
        self.assertEqual(rows['Trust C']['check_depth'], 'none')
        self.assertEqual(rows['Source on trust']['read_depth'], 'main-text')
        self.assertNotIn('check_depth', rows['Trust owner'])
        self.assertEqual({Path(r['path']).stem for r in search.search('trust', root=self.root, min_check='context')}, {'Trust A'})
        self.assertEqual({Path(r['path']).stem for r in search.search('trust', root=self.root, min_check='passage')}, {'Trust A', 'Trust B'})
        with self.assertRaises(SystemExit):
            search.search('trust', root=self.root, min_check='thorough')

    def test_incompatible_search_index_is_rebuilt(self):
        import sqlite3
        (self.root / '.cache').mkdir()
        con = sqlite3.connect(self.root / '.cache' / bank_schema.term('search.sqlite'))
        con.execute('create table notes(path text primary key,mtime real,size int,stem text,id text,type text,domains text,topics text,kind text,keywords text,content text)')
        con.commit(); con.close()
        self.assertTrue(search.search('trust', root=self.root))
        con = sqlite3.connect(self.root / '.cache' / bank_schema.term('search.sqlite'))
        self.assertEqual([r[1] for r in con.execute('pragma table_info(notes)')], [c.split()[0] for c in search.COLUMNS.split(',')])
        con.close()

    def test_topic_navigation_shows_check_depth(self):
        # The topics' overview is in the navigation (navigation.py), not in topic_overview.py.
        import json, navigation
        (self.root / '00-System/types.json').write_text(json.dumps({'relations': ['topics', 'between', 'sources']}), encoding='utf-8')
        text_value = navigation.new_text(navigation.Bank(self.root), 'Trust')
        self.assertIn('[[Trust A]] · ' + NAMES.labels('statement_kind')['assertion'], text_value)
        self.assertIn(T('nav_confidence', confidence='low') + ' · ' + T('nav_check', depth='context'), text_value)
        self.assertIn(T('nav_confidence', confidence='low') + ' · ' + T('nav_check', depth='none'), text_value)
        self.assertIn('[[Trust tension]] · dilemma', text_value)
        self.assertIn(T('nav_weakest_side', depth='passage'), text_value)


class QueueTests(unittest.TestCase):
    def standards(self, root, *ids):
        """A standards file with the standards the test uses, all with the same consequence, so use and age decide."""
        import curation_queue as k
        source = {'citations': k.term('validation') + ':citation_gaps', 'check-depth': 'queue:' + k.term('check-depth'),
                  'inbox': 'queue:' + k.term('inbox')}
        path = root / 'standards.json'
        path.write_text(json.dumps(dict(standards=[dict(id=i, source=source[i], consequence=NAMES.field('register_consequence', 'correctness'),
                                                        skill='maintain') for i in ids])), encoding='utf-8')
        return mock.patch.object(k, 'STANDARDS', path)

    def test_check_depth_queue_finds_used_weak_statements(self):
        import curation_queue
        tmp = tempfile.TemporaryDirectory(); root = Path(tmp.name); self.addCleanup(tmp.cleanup)
        note(root, CLAIMS, 'Weak', assertion(check_depth='passage'))
        note(root, CLAIMS, 'Unused', assertion())
        note(root, CLAIMS, 'Thorough', assertion(check_depth='context'))
        note(root, OPINIONS, 'Owners', dict(type='opinion', origin='own', endorsement='provisional'), '## ' + NAMES.heading('counterpoint') + '\n\n- [[Weak]] and [[Thorough]]')
        pieces = NAMES.folder('pieces')
        note(root, pieces + '/Medium', 'Draft', dict(type='piece', kind='medium'), f'Builds on [[{CLAIMS}/Weak.md|Weak]].')
        claims = [(q, yaml.safe_load(q.read_text(encoding='utf-8').split('---')[1])) for f in (CLAIMS, OPINIONS) for q in (root / f).glob('*.md')]
        queue_rows = curation_queue.used_statements(claims, root)
        self.assertEqual([k['note'] for k in queue_rows], [f'{CLAIMS}/Weak.md'])
        self.assertEqual(queue_rows[0]['used_in'], [f'{OPINIONS}/Owners.md', f'{pieces}/Medium/Draft.md'])

    def test_ongoing_queue_sorts_by_usage_then_severity(self):
        # The combined queue takes used notes first, then severity, then age; --note shows one note's gaps.
        import curation_queue as k
        tmp = tempfile.TemporaryDirectory(); root = Path(tmp.name); self.addCleanup(tmp.cleanup)
        note(root, CLAIMS, 'Used', assertion())
        note(root, CLAIMS, 'Unused', assertion())
        pieces = NAMES.folder('pieces')
        note(root, pieces + '/Medium', 'Draft', dict(type='piece', kind='medium'), 'Builds on [[Used]].')
        q = {'_claims': [], k.term('check-depth'): [dict(note=f'{CLAIMS}/Unused.md', check_depth='passage', used_in=[])],
             k.term('tensions'): [], k.term('inbox'): []}
        val = root / 'v.json'
        val.write_text(json.dumps({'citation_gaps': [f'{CLAIMS}/Used.md: checked statement without text_citations'], 'relation_gaps': []}), encoding='utf-8')
        with self.standards(root, 'citations', 'check-depth'):
            queue_rows = k.ongoing_items(q, val, root=root)
            self.assertEqual([(x['standard'], x['note']) for x in queue_rows], [('citations', f'{CLAIMS}/Used.md'), ('check-depth', f'{CLAIMS}/Unused.md')])
            self.assertEqual(queue_rows[0]['used_in'], [f'{pieces}/Medium/Draft.md'])
            self.assertEqual([x['standard'] for x in k.note_gaps(q, f'{CLAIMS}/Unused.md')], ['check-depth'])

    def test_ongoing_queue_gives_a_validator_line_its_notes_age(self):
        # a validator line names only the file. The queue finds the note, so the item is sorted by its real age
        # and not ahead of everything; a name that two notes carry cannot be resolved and comes last among its equals.
        import curation_queue as k
        tmp = tempfile.TemporaryDirectory(); root = Path(tmp.name); self.addCleanup(tmp.cleanup)
        inbox = NAMES.folder('inbox')
        note(root, CLAIMS, 'New', assertion(updated='2026-11-20'))
        note(root, inbox, 'Old', dict(type='inbox', updated='2026-10-01'))
        note(root, CLAIMS, 'Double', assertion(updated='2026-09-01'))
        note(root, NAMES.folder('first_principles'), 'Double', assertion(updated='2026-09-01'))
        note(root, k.term('.archive/history/'), 'New', assertion(updated='2026-01-01'))  # hidden folders are not searched
        q = {'_claims': [], k.term('check-depth'): [], k.term('tensions'): [], k.term('inbox'): [dict(note=f'{inbox}/Old.md')]}
        val = root / 'v.json'
        val.write_text(json.dumps({'citation_gaps': ['Double.md: checked statement without text_citations',
                                                     'New.md: checked statement without text_citations'], 'relation_gaps': []}), encoding='utf-8')
        with self.standards(root, 'inbox', 'citations'):
            queue_rows = k.ongoing_items(q, val, root=root)
        self.assertEqual([(x['standard'], x['note']) for x in queue_rows],
                         [('inbox', f'{inbox}/Old.md'), ('citations', f'{CLAIMS}/New.md'), ('citations', 'Double.md')])

    def test_night_limits_come_from_the_standards_file(self):
        # the limits have one home. A standard read from the validation without its own limit gets the shared
        # one; a queue standard without a limit has none; a limit that is not a whole number of at least 1 is refused.
        import curation_queue as k
        tmp = tempfile.TemporaryDirectory(); root = Path(tmp.name); self.addCleanup(tmp.cleanup)
        validation, queue = k.term('validation'), 'queue'
        path = root / 's.json'
        standards = [dict(id='a', source=queue + ':x', night_limit=3), dict(id='b', source=queue + ':y'),
                     dict(id='c', source=validation + ':z'), dict(id='d', source=validation + ':w', night_limit=20)]
        path.write_text(json.dumps(dict(night_limit_validation=5, standards=standards)), encoding='utf-8')
        self.assertEqual(k.night_limits(path), {'a': 3, 'c': 5, 'd': 20})
        path.write_text(json.dumps(dict(standards=standards)), encoding='utf-8')
        self.assertEqual(k.night_limits(path), {'a': 3, 'd': 20})  # no shared limit: only the standards' own
        self.assertEqual(k.night_limits(root / 'missing.json'), {})  # a new bank has no standards
        for wrong in (0, -1, '5', 2.5, True):
            path.write_text(json.dumps(dict(standards=[dict(id='a', source=queue + ':x', night_limit=wrong)])), encoding='utf-8')
            with self.assertRaises(ValueError, msg=repr(wrong)):
                k.night_limits(path)

    def test_night_window_holds_back_what_is_over_a_standards_limit(self):
        # the window keeps the queue's order, shows at most each standard's night limit and says how many
        # items it held back, so one standard cannot fill the window; --all (show_all) shows everything.
        import curation_queue as k
        entries = [dict(standard='p', note='p%d' % i) for i in range(4)] + [dict(standard='t', note='t0'), dict(standard='p', note='p4'), dict(standard='t', note='t1')]
        shown, held = k.night_window(entries, {'p': 2}, 10)
        self.assertEqual([x['note'] for x in shown], ['p0', 'p1', 't0', 't1'])
        self.assertEqual(held, {'p': 3})
        shown, held = k.night_window(entries, {'p': 2}, 3)
        self.assertEqual(([x['note'] for x in shown], held), (['p0', 'p1', 't0'], {'p': 3}))  # --limit cuts after the night limits
        shown, held = k.night_window(entries, {'p': 2}, None, show_all=True)
        self.assertEqual((len(shown), held), (7, {}))
        self.assertEqual(k.night_window(entries, {}, 10), (entries, {}))  # no limits: as before


if __name__ == '__main__':
    unittest.main()
