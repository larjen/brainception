#!/usr/bin/env python3
"""create_actor.py: a new sender gets a complete note, and an existing name or alias is refused."""
import argparse, json, tempfile, unittest
from pathlib import Path
import bank_schema, testbank
import create_actor
from note_io import load

N = bank_schema.names()
PEOPLE, ORGS, PRODUCTS, CLAIMS, OPINIONS = (N.folder(k) for k in ('people', 'organizations', 'products', 'claims', 'opinions'))
ACTOR = dict(agent='Claude', model='M', model_version=N.field('marker', 'unknown'), model_id='m-1', evidence='Stated in the session.', log='[[Log]]')
ORG = "---\nid: organization-nit\ntype: organization\norigin: agent\nkind: %s\naliases:\n- Northfield Institute of Technology\n---\n# NIT\n" % N.field('kind', 'research', 'organization')


class CreateActor(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup); self.root = Path(td.name).resolve()
        testbank.copy_types(self.root)
        bank_schema.write_settings(self.root, 'person-owner', 'en', locales_from=testbank.ROOT)
        for f in (PEOPLE, ORGS, PRODUCTS, CLAIMS):
            (self.root / f).mkdir()
        (self.root / ORGS / 'NIT.md').write_text(ORG, encoding='utf-8')
        self.actor = self.root / 'actor.json'; self.actor.write_text(json.dumps(ACTOR), encoding='utf-8')

    def args(self, **kw):
        base = dict(type='person', name='Anna Hughes', kind=None, alias=None, affiliated_with=None, maker=None, role='Researcher at NIT, according to the source',
                    basis='Read in source S, page 2.', identity_incomplete=False, actor_file=self.actor, date='2026-12-04', apply=True)
        base.update(kw)
        return argparse.Namespace(**base)

    def existing(self, **kw):
        base = dict(type=None, name=None, kind=None, alias=None, affiliated_with=None, maker=None, role=None, identity_incomplete=False,
                    existing='A. Hughes', rename=None, owner_present=False, basis='Source S, page 1, writes the name out in full.',
                    actor_file=self.actor, date='2026-12-05', apply=True)
        base.update(kw)
        return argparse.Namespace(**base)

    def old_note(self):
        (self.root / PEOPLE / 'A. Hughes.md').write_text(
            "---\nid: person-a-hughes-1234\ntype: person\norigin: agent\ncreated: '2026-09-16'\nupdated: '2026-10-24'\naliases:\n- A. Hughes\n---\n# A. Hughes\n\nResearcher.\n", encoding='utf-8')
        (self.root / CLAIMS / 'Statement.md').write_text(
            "---\nid: claim-s\ntype: claim\nby:\n- '[[A. Hughes]]'\n---\n# Statement\n\nAccording to [[A. Hughes]] and [[%s/A. Hughes|Hughes]].\n" % PEOPLE, encoding='utf-8')

    def test_existing_note_gets_an_alias_with_basis_and_history(self):
        self.old_note()
        dry = create_actor.run(self.root, self.existing(alias=['Anna Hughes'], apply=False))
        self.assertEqual((dry.get('errors'), dry['apply'], dry['aliases']), (None, False, ['A. Hughes', 'Anna Hughes']))
        self.assertNotIn('Anna Hughes', (self.root / PEOPLE / 'A. Hughes.md').read_text(encoding='utf-8'))
        out = create_actor.run(self.root, self.existing(alias=['Anna Hughes']))
        d, body = load((self.root / PEOPLE / 'A. Hughes.md').read_text(encoding='utf-8'))
        self.assertEqual((out.get('errors'), d['id'], d['aliases'], d['updated']), (None, 'person-a-hughes-1234', ['A. Hughes', 'Anna Hughes'], '2026-12-05'))
        self.assertIn('»Anna Hughes«', d['ai_history'][-1]['scope'][0]); self.assertIn('Source S, page 1', d['ai_history'][-1]['scope'][0])
        self.assertIn('# A. Hughes', body)
        # a new note with that name is now refused, and the alias cannot be added twice
        self.assertTrue(any('already the name or an alias' in e for e in create_actor.run(self.root, self.args())['errors']))
        self.assertTrue(any('already carries' in e for e in create_actor.run(self.root, self.existing(alias=['anna hughes']))['errors']))

    def test_existing_note_gets_its_full_name_and_links_follow(self):
        # the id is stable, the old name becomes an alias, and links by name and by path point to the new name.
        self.old_note()
        dry = create_actor.run(self.root, self.existing(rename='Anna Hughes', apply=False))
        self.assertEqual((dry.get('errors'), dry['relinked']), (None, [CLAIMS + '/Statement.md']))
        self.assertTrue((self.root / PEOPLE / 'A. Hughes.md').exists())
        out = create_actor.run(self.root, self.existing(rename='Anna Hughes'))
        self.assertEqual((out.get('errors'), out['path']), (None, PEOPLE + '/Anna Hughes.md'))
        self.assertFalse((self.root / PEOPLE / 'A. Hughes.md').exists())
        d, body = load((self.root / PEOPLE / 'Anna Hughes.md').read_text(encoding='utf-8'))
        self.assertEqual((d['id'], d['aliases']), ('person-a-hughes-1234', ['Anna Hughes', 'A. Hughes']))
        self.assertIn('# Anna Hughes', body); self.assertIn('»A. Hughes«', d['ai_history'][-1]['scope'][0])
        claim = (self.root / CLAIMS / 'Statement.md').read_text(encoding='utf-8')
        self.assertIn("- '[[Anna Hughes]]'", claim); self.assertIn('[[Anna Hughes]] and [[%s/Anna Hughes|Hughes]]' % PEOPLE, claim)
        self.assertNotIn('A. Hughes', claim)

    def test_existing_note_refusals(self):
        self.old_note()
        cases = ((dict(existing='Does Not Exist', alias=['X Y']), 'no person, organisation or product note'),
                 (dict(alias=['NIT']), 'already the name or an alias'), (dict(rename='NIT'), 'already the name or an alias'),
                 (dict(), 'give --alias or --rename'), (dict(alias=['Anna Hughes'], basis=' '), '--basis is empty'),
                 (dict(rename='Anna: Hughes'), 'must not contain'), (dict(rename='Anna Hughes', role='Researcher'), 'only for a new note'))
        for kw, word in cases:
            out = create_actor.run(self.root, self.existing(**kw))
            self.assertTrue(any(word in e for e in out.get('errors', [])), (kw, out))
        # a link from one of the owner's own notes closes the rename without the owner
        (self.root / OPINIONS).mkdir()
        (self.root / OPINIONS / 'My opinion.md').write_text("---\nid: opinion-m\ntype: opinion\norigin: %s\n---\n# My opinion\n\nAs [[A. Hughes]] says.\n" % N.field('origin', 'own'), encoding='utf-8')
        out = create_actor.run(self.root, self.existing(rename='Anna Hughes'))
        self.assertTrue(any('--owner-present' in e for e in out['errors']), out)
        self.assertTrue((self.root / PEOPLE / 'A. Hughes.md').exists())
        out = create_actor.run(self.root, self.existing(rename='Anna Hughes', owner_present=True))
        self.assertIn('[[Anna Hughes]]', (self.root / OPINIONS / 'My opinion.md').read_text(encoding='utf-8'))

    def test_person_gets_id_origin_method_history_and_role_sentence(self):
        out = create_actor.run(self.root, self.args(alias=['A. Hughes'], affiliated_with=['nit']))
        self.assertEqual((out['path'], out.get('errors')), (PEOPLE + '/Anna Hughes.md', None))
        d, body = load((self.root / out['path']).read_text(encoding='utf-8'))
        self.assertEqual((d['id'], d['type'], d['origin'], d['method'], d['aliases'], d['affiliated_with']),
                         ('person-anna-hughes', 'person', N.field('origin', 'agent'), N.field('method', 'extracted'), ['Anna Hughes', 'A. Hughes'], ['[[NIT]]']))
        self.assertEqual((d['ai_history'][0]['action'], d['ai_history'][0]['scope'], d['ai_history'][0]['log']), (bank_schema.term('extraction'), ['Read in source S, page 2.'], '[[Log]]'))
        self.assertIn('Researcher at NIT, according to the source. ' + N.value('phrases', 'role_as_stated'), body)

    def test_dry_run_writes_nothing_and_shows_similar_names(self):
        (self.root / PEOPLE / 'Anna Maria Hughes.md').write_text("---\nid: person-anna-maria-hughes\ntype: person\n---\n# Anna Maria Hughes\n", encoding='utf-8')
        out = create_actor.run(self.root, self.args(apply=False))
        self.assertFalse((self.root / PEOPLE / 'Anna Hughes.md').exists())
        self.assertEqual([x['name'] for x in out['similar']], ['Anna Maria Hughes'])
        self.assertIn('id: person-anna-hughes', out['note'])

    def test_existing_name_alias_and_file_name_are_refused(self):
        for kw, word in ((dict(type='organization', kind=N.field('kind', 'research', 'organization'), name='Northfield Institute of Technology'), 'already the name or an alias'),
                         (dict(alias=['nit']), 'already the name or an alias')):
            out = create_actor.run(self.root, self.args(**kw))
            self.assertTrue(any(word in e for e in out['errors']), out)
        (self.root / CLAIMS / 'Anna Hughes.md').write_text("---\nid: c1\ntype: claim\n---\n# Anna Hughes\n", encoding='utf-8')
        out = create_actor.run(self.root, self.args())
        self.assertTrue(any('already has this file name' in e for e in out['errors']), out)
        self.assertFalse((self.root / PEOPLE / 'Anna Hughes.md').exists())

    def test_fields_follow_the_type(self):
        cases = ((dict(type='organization', name='New Media', kind='newspaper'), '--kind must be one of'),
                 (dict(type='product', name='Widget'), 'a product needs --maker'),
                 (dict(affiliated_with=['Does Not Exist']), 'no organisation note named'),
                 (dict(role=' '), '--role is empty'), (dict(basis=''), '--basis is empty'), (dict(kind=N.field('kind', 'media', 'organization')), 'only for an organisation'))
        for kw, word in cases:
            out = create_actor.run(self.root, self.args(**kw))
            self.assertTrue(any(word in e for e in out['errors']), (kw, out))
        out = create_actor.run(self.root, self.args(type='product', name='Widget', maker='NIT', identity_incomplete=True))
        d, _ = load((self.root / PRODUCTS / 'Widget.md').read_text(encoding='utf-8'))
        self.assertEqual((d['maker'], d['identity'], 'kind' in d), (['[[NIT]]'], N.field('identity', 'incomplete'), False))
        out = create_actor.run(self.root, self.args(type='organization', name='New Media', kind=N.field('kind', 'media', 'organization')))
        self.assertEqual(load((self.root / out['path']).read_text(encoding='utf-8'))[0]['kind'], N.field('kind', 'media', 'organization'))


if __name__ == '__main__':
    unittest.main()
