#!/usr/bin/env python3
"""browse_overviews.py: the source, person and tension overviews are built from frontmatter and are stable on rerun."""
import json, tempfile, unittest
from pathlib import Path
import browse_overviews


def write_plan(root, rel, text_value):
    p = Path(root) / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text_value, encoding='utf-8')


class OverviewsTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup); r = self.root = Path(td.name)
        write_plan(r, '00-System/bank.json', json.dumps({'owner': 'person-owner', 'content_language': 'en'}))
        write_plan(r, '00-System/types.json', json.dumps({'relations': ['by', 'sources', 'topics', 'between', 'authors']}))
        write_plan(r, '20-Topics/Beekeeping.md', '---\nid: d\ntype: topic\nkind: domain\ndomains:\n- cooking\n---\n# Beekeeping\n')
        write_plan(r, '20-Topics/Trust.md', "---\nid: u\ntype: topic\nkind: subdomain\nparent:\n- '[[Beekeeping]]'\n---\n# Trust\n")
        write_plan(r, '13-People/Owner.md', '---\nid: person-owner\ntype: person\nkind: owner\n---\n# Owner\n')
        write_plan(r, '13-People/Alice.md', '---\nid: p\ntype: person\n---\n# Alice\n')
        write_plan(r, '14-Organizations/Gazette.md', '---\nid: o\ntype: organization\nkind: media\n---\n# Gazette\n')
        write_plan(r, '10-Sources/K — 1/K.md', "---\nid: k\ntype: source\nkind: article\npublished: '2026-01-02'\nauthors:\n- '[[Alice]]'\ntopics:\n- '[[Trust]]'\n---\n# K\n")
        write_plan(r, '15-Opinions/H.md', "---\nid: h\ntype: opinion\nkind: opinion\nby:\n- '[[Alice]]'\ntopics:\n- '[[Trust]]'\n---\n# H\n")
        write_plan(r, '16-First-principles/G.md', "---\nid: g\ntype: first_principle\ntopics:\n- '[[Trust]]'\n---\n# G\n")
        write_plan(r, '12-Tensions/S.md', "---\nid: s\ntype: tension\nkind: dilemma\nstatus: confirmed-by-agent\ntopics:\n- '[[Trust]]'\nbetween:\n- '[[H]]'\n- '[[G]]'\n---\n# S\n")

    def page_list(self):
        return {p.name: t for p, t in browse_overviews.writings(self.root).items()}

    def test_sources_by_domain_and_kind(self):
        t = self.page_list()['Source overview.md']
        self.assertIn('[[README|Start]] · **Overview** · 1 sources by topic and kind', t)
        self.assertIn('| article | 1 |', t)
        self.assertIn('### [[Beekeeping]] (1)', t)
        self.assertIn('#### [[Trust]]', t)
        self.assertIn('[[10-Sources/K — 1/K|K]] · article · by [[Alice]] · 2026-01-02', t)

    def test_people_with_numbers_and_organizations_by_kind(self):
        t = self.page_list()['People overview.md']
        self.assertIn('| [[Alice]] | person | 1 | 1 | 1 |', t)
        self.assertIn('[[Alice]] · 1 statements, 1 opinions and advice, 1 sources', t)
        self.assertIn('### Media', t)
        self.assertIn('Owner of the bank: [[Owner]]', t)

    def test_tensions_by_status(self):
        t = self.page_list()['Tension overview.md']
        self.assertIn('## Confirmed by the agent – waiting for you (1)', t)
        self.assertIn('[[S]] · dilemma · [[H]] ↔ [[G]]', t)

    def test_up_to_date_after_writing(self):
        for p, t in browse_overviews.writings(self.root).items():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(t, encoding='utf-8')
        self.assertEqual(browse_overviews.not_up_to_date(self.root), [])


if __name__ == '__main__':
    unittest.main()
