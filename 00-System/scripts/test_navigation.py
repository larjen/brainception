#!/usr/bin/env python3
"""navigation.py: the type line and navigation are built from frontmatter and written as the type line and the trailing ## Navigation section."""
import json, tempfile, unittest
from pathlib import Path
import navigation as nav


def write_plan(root, rel, text_value):
    p = Path(root) / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text_value, encoding='utf-8')


class NavigationTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup); r = self.root = Path(td.name)
        write_plan(r, '00-System/types.json', json.dumps({'relations': ['by', 'sources', 'topics', 'between', 'based_on']}))
        write_plan(r, '20-Topics/Beekeeping.md', '---\nid: d\ntype: topic\nkind: domain\ndomains:\n- cooking\n---\n# Beekeeping\n')
        write_plan(r, '20-Topics/Trust.md', "---\nid: u\ntype: topic\nkind: subdomain\nparent:\n- '[[Beekeeping]]'\n---\n# Trust\n")
        write_plan(r, '13-People/Alice.md', '---\nid: p\ntype: person\ndomains:\n- cooking\n---\n# Alice\n\nBiography.\n')
        write_plan(r, '10-Sources/Post — 1/Post.md', "---\nid: k\ntype: source\nkind: linkedin-post\nurl: https://www.linkedin.com/posts/alice_x\npublished: '2026-01-02'\ndomains:\n- cooking\nauthors:\n- '[[Alice]]'\n---\n# Post\n")
        write_plan(r, '10-Sources/Feed — 2/Feed.md', "---\nid: k2\ntype: source\nkind: linkedin-post\nurl: https://www.linkedin.com/feed/\n---\n# Feed\n")
        write_plan(r, '15-Opinions/Trust first.md', "---\nid: o\ntype: opinion\nkind: advice\nby:\n- '[[Alice]]'\nsources:\n- '[[10-Sources/Post — 1/Post.md|Post]]'\ntopics:\n- '[[Trust]]'\nbased_on:\n- '[[Control]]'\n---\n# Trust first\n\nContent.\n\n## Connections\n\n- based on [[Control]]: because\n")
        write_plan(r, '16-First-principles/Control.md', "---\nid: g\ntype: first_principle\ntopics:\n- '[[Trust]]'\n---\n# Control\n")
        write_plan(r, '12-Tensions/S.md', "---\nid: s\ntype: tension\nkind: dilemma\nstatus: confirmed-by-agent\nbetween:\n- '[[Trust first]]'\n- '[[Control]]'\n---\n# S\n")

    def text_value(self, rel, long_lists='fold'):
        bank = nav.Bank(self.root)
        return nav.new_text(bank, Path(rel).stem, long_lists)

    def test_type_line_under_title_with_path_and_original(self):
        t = self.text_value('10-Sources/Post — 1/Post.md')
        self.assertIn('# Post\n\n[[README|Start]] › [[Beekeeping]] · **Source · LinkedIn post** · by [[Alice]] · published 2026-01-02 · [↗ Open the post on LinkedIn](https://www.linkedin.com/posts/alice_x)', t)

    def test_feed_link_is_not_original(self):
        self.assertIn('no direct link to the original', self.text_value('10-Sources/Feed — 2/Feed.md'))

    def test_text_original_shown_as_saved_copy(self):
        # a fetched transcript is shown in the navigation; a material entry on the reading edition is not.
        write_plan(self.root, '10-Sources/Video — 3/Video.md', "---\nid: k3\ntype: source\nkind: video\nmaterials:\n- kind: transcript\n  path: 10-Sources/Video — 3/Source-material/v.json\n- kind: full-source-text\n  path: 10-Sources/Video — 3/Reading-edition.md\n---\n# Video\n")
        write_plan(self.root, '10-Sources/Video — 3/Reading-edition.md', '# Video\n')
        t = self.text_value('10-Sources/Video — 3/Video.md')
        self.assertIn('- [Transcript-JSON](<Source-material/v.json>) · saved copy in the bank', t)
        self.assertNotIn('Full text-MD', t)

    def test_person_opinions_before_sources(self):
        t = self.text_value('13-People/Alice.md')
        self.assertTrue(t.startswith('---\nid: p\ntype: person\ndomains:\n- cooking\n---\n# Alice\n\n[[README|Start]] › [[People overview]] · **Person**\n\nBiography.'))  # actors under People overview, not a theme
        self.assertNotIn('<!--', t)
        self.assertTrue(t.rstrip().endswith('[[Topic overview]] – domains and subdomains'))
        self.assertIn('Biography.', t)
        self.assertLess(t.index('### Statements – opinions and advice'), t.index('### Sources'))
        self.assertIn('[[Trust first]] · Advice', t)

    def test_statement_disagreement_without_self_link_and_no_double_connection(self):
        t = self.text_value('15-Opinions/Trust first.md')
        self.assertIn('[[S]] · dilemma · against [[Control]]', t)
        self.assertNotIn('### Links', t)  # based_on is already in Connections
        self.assertIn('[[Trust]] under [[Beekeeping]]', t)

    def test_long_lists_are_folded_or_truncated(self):
        for i in range(14):
            write_plan(self.root, '15-Opinions/H%02d.md' % i, "---\nid: h%d\ntype: opinion\nkind: opinion\nby:\n- '[[Alice]]'\n---\n# H\n" % i)
        self.assertNotIn('[!abstract]', self.text_value('13-People/Alice.md'))  # 15 items: not folded
        write_plan(self.root, '15-Opinions/H99.md', "---\nid: h99\ntype: opinion\nkind: opinion\nby:\n- '[[Alice]]'\n---\n# H\n")
        self.assertIn('> [!abstract]- Show all 16', self.text_value('13-People/Alice.md'))

    def test_written_text_preserved(self):
        t = self.text_value('13-People/Alice.md')
        self.assertEqual(nav.without_generated(t), '---\nid: p\ntype: person\ndomains:\n- cooking\n---\n# Alice\n\nBiography.\n')

    def test_text_after_navigation_is_moved_up(self):
        p = self.root / '13-People/Alice.md'
        p.write_text(self.text_value('13-People/Alice.md') + '\n## Counterpoint\n\nNew counterpoint.\n', encoding='utf-8')
        t = self.text_value('13-People/Alice.md')
        self.assertLess(t.index('New counterpoint.'), t.index('## Navigation'))
        self.assertEqual(nav.before_navigation('# A\n\nText\n\n## Navigation\n\n- x\n', '## New\n\ny'), '# A\n\nText\n\n## New\n\ny\n\n## Navigation\n\n- x\n')

    def test_generated_opinion_section_replaced(self):
        p = self.root / '13-People/Alice.md'
        p.write_text(p.read_text(encoding='utf-8') + '\n## Opinions\n\nGenerated by `00-System/scripts/opinion_overview.py` from the statements\' `by`. 1.\n\n- old\n', encoding='utf-8')
        t = self.text_value('13-People/Alice.md')
        self.assertNotIn('- old', t)
        self.assertIn('Biography.', t)

    def test_topic_gathers_overview(self):
        write_plan(self.root, '15-Opinions/Mine.md', "---\nid: m\ntype: opinion\nkind: opinion\norigin: own\nendorsement: confirmed\ntopics:\n- '[[Trust]]'\n---\n# Mine\n")
        write_plan(self.root, '11-Claims/P.md', "---\nid: c\ntype: claim\nkind: finding\nconfidence: moderate\ncheck_depth: passage\ntopics:\n- '[[Trust]]'\n---\n# P\n")
        p = self.root / '20-Topics/Trust.md'
        p.write_text(p.read_text(encoding='utf-8') + '\n## Overview\n\nGenerated by `00-System/scripts/topic_overview.py`. stale\n', encoding='utf-8')
        t = self.text_value('20-Topics/Trust.md')
        self.assertNotIn('stale', t)
        self.assertLess(t.index('### Your opinions and words'), t.index('### Statements'))
        self.assertIn('[[Mine]] · Your opinion · endorsed: confirmed', t)
        self.assertIn('[[P]] · Finding · confidence: moderate · check: passage', t)
        d = self.text_value('20-Topics/Beekeeping.md')
        self.assertIn('[[Trust]] · 1 claims, findings and predictions · 2 opinions and advice · 1 first principles', d)

    def test_product_text_and_project(self):
        write_plan(self.root, '17-Products/Tool.md', "---\nid: pr\ntype: product\ndomains:\n- cooking\n---\n# Tool\n")
        write_plan(self.root, '10-Sources/K2 — 2/K2.md', "---\nid: k2b\ntype: source\nkind: article\nmentions:\n- '[[Tool]]'\n---\n# K2\n")
        write_plan(self.root, '36-Projects/Article.md', "---\nid: pj\ntype: project\nstatus: active\ndomains:\n- cooking\ngoal: Write about trust.\nnext_step: First draft.\n---\n# Article\n")
        write_plan(self.root, '33-Writing/Medium/Draft.md', "---\nid: pc\ntype: piece\nkind: medium\nstatus: draft\ntopics:\n- '[[Trust]]'\npart_of:\n- '[[Article]]'\ndevelops:\n- '[[Trust first]]'\n---\n# Draft\n\nText.\n")
        p = self.text_value('17-Products/Tool.md')
        self.assertIn('**Product**', p)
        self.assertIn('### Sources', p)
        self.assertIn('[[10-Sources/K2 — 2/K2|K2]]', p)
        u = self.text_value('33-Writing/Medium/Draft.md')
        self.assertIn('**Piece · Medium · draft** · part of [[Article]]', u)
        self.assertIn('[[Trust first]] · Advice', u)
        self.assertIn('[[S]] · dilemma', u)
        a = self.text_value('36-Projects/Article.md')
        self.assertIn('**Project · active**', a)
        self.assertIn('- **Goal:** Write about trust.', a)
        self.assertIn('[[Draft]] · Piece · Medium · draft', a)

    def test_career_note_goes_through_the_career_domain(self):
        write_plan(self.root, '20-Topics/Career.md', '---\nid: kd\ntype: topic\nkind: domain\ndomains:\n- career\n---\n# Career\n')
        write_plan(self.root, '40-Career/Positions/Ranger.md', '---\nid: st\ntype: position\ndomains:\n- career\n---\n# Ranger\n')
        self.assertIn('[[README|Start]] › [[Career]]', self.text_value('40-Career/Positions/Ranger.md'))

    def test_rerun_is_stable(self):
        p = self.root / '13-People/Alice.md'
        p.write_text(self.text_value('13-People/Alice.md'), encoding='utf-8')
        self.assertEqual(self.text_value('13-People/Alice.md'), p.read_text(encoding='utf-8'))
        self.assertEqual(nav.not_up_to_date(self.root), [])


if __name__ == '__main__':
    unittest.main()
