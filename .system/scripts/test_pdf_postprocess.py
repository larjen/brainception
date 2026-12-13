import json
import tempfile
import unittest
from pathlib import Path
import bank_schema
from text_check import digest
from pdf_postprocess import (_word_evidence, _wordlist, ligatures, process_note, propose, check_results, heading_levels, r1, r3, r4, r5, r6, r7,
                                 r8, r9, r10, r11, r12, r13, r14, r15, page_headers)
from pdf_three_layers import apply_review

LAYER = ('1.1. Listening\nSmith & Jones said choosing—the “best” don’t. Unlike top-\ndown firms '
         'in 1993 pp. 79−84 and more text here. The top-down view is common.')
RAW = ('## 1.1. Listening\n\nSmith &amp; Jones said choosing-the "best" don\'t. Unlike topdown firms '
       'in 1993 pp. 79-84 and more text here. The top-down view is common.')


class PostprocessingTests(unittest.TestCase):
    def test_repeated_address_is_a_stamp_and_a_single_one_is_not(self):
        # A buyer's stamp stands on every page; an author's contact address stands once.
        import pdf_postprocess
        pages = {1: 'Robin Example robin@example.org\nLicensed to Sam Field, sam.field@example.com', 2: 'Text\nLicensed to Sam Field, SAM.FIELD@example.com',
                 3: 'More\nLicensed to Sam Field, sam.field@example.com', 4: 'End'}
        self.assertEqual(pdf_postprocess.stamped_pages(pages), {'sam.field@example.com': [1, 2, 3]})
        self.assertEqual(pdf_postprocess.stamped_pages({1: 'robin@example.org', 2: 'x', 3: 'y'}), {})
        self.assertEqual(pdf_postprocess.stamped_pages({1: 'robin@example.org'}), {})  # one page cannot show a repetition
        text = bank_schema.names().text('pdf_postprocess_personal_stamp', count=1, pages=3)
        self.assertNotIn('example', text)

    def test_r4_soft_hyphen_inside_a_word_is_counted_and_never_removed(self):
        raw = 'The pro\u00adinflammatory response and N\u00admethyl groups on employ\u00adees.\n\nA line\u00ad break stays with its own rule.'
        text, changes, issues, _ = propose(raw, layer=raw, doc=raw)
        self.assertEqual((text, changes), (raw, []))
        item = next(i for i in issues if 'pro|inflammatory' in i)
        self.assertIn('3 ', item)
        self.assertIn('N|methyl', item)
        self.assertNotIn('line|', item)

    def test_r1_entities_one_change_per_line(self):
        text, changes = r1('A &amp; B &amp; C\nA &amp; B &amp; C\nD &lt; E')
        self.assertEqual(text, 'A & B & C\nA & B & C\nD < E')
        self.assertEqual(len(changes), 3)
        check_results('A &amp; B &amp; C\nA &amp; B &amp; C\nD &lt; E', changes, text)

    def test_r2_restores_from_text_layer(self):
        text, changes, issues, count = propose(RAW, LAYER)
        self.assertIn('choosing—the "best" don\'t', text)  # straight quotation marks are accepted
        self.assertIn('top-down firms', text)
        self.assertIn('79–84', text)
        self.assertEqual(issues, [])
        check_results(RAW, changes, text)

    def test_r2_keeps_straight_quotes_next_to_dash(self):
        raw = 'The actor said "no" -in essence, a refusal that was clear to everyone present then.'
        layer = 'The actor said “no” —in essence, a refusal that was clear to everyone present then.'
        text = propose(raw, layer, rules=('R2',))[0]
        self.assertEqual(text, raw.replace('-in', '—in'))

    def test_r2_never_deletes_and_skips_pages_without_layer(self):
        raw = '- Item with "straight" marks'
        self.assertEqual(propose(raw, 'Item with straight marks', rules=('R2',))[0], raw)
        self.assertEqual(propose(raw, '', rules=('R2',))[1], [])

    def test_r2_linebreak_hyphen_without_evidence_is_a_marker(self):
        raw = 'Here the Rivera Holt study and the RiveraHolt model are discussed in some detail today.'
        layer = 'Here the Rivera Holt study and the Rivera-\nHolt model are discussed in some detail today.'
        text, changes, issues, _ = propose(raw, layer, rules=('R2',))
        self.assertEqual(changes, [])
        self.assertTrue(any('Rivera-Holt' in i for i in issues))

    def test_r3_numbered_headings(self):
        text, changes = r3('## 1. Intro\n\n## 1.1 Part\n\n## 1.1.2. Subpart\n\n## No number')
        self.assertEqual(text, '## 1. Intro\n\n### 1.1 Part\n\n#### 1.1.2. Subpart\n\n## No number')
        self.assertEqual(len(changes), 2)

    def test_r4_markers_without_changes(self):
        issues = r4('<!-- image -->\nB¨ugel and it´s\x07 ı ð')
        joined = ' '.join(issues)
        for word in ['image marker', 'Bügel', 'U+0007', 'Dotless', 'ð']:
            self.assertIn(word, joined)
        self.assertNotIn('it´s', joined)

    def test_r4_names_a_word_ocr_confused_with_one_in_the_text_layer(self):
        # OCR of a diagram reads »AI« as »Al«; the text layer, which has »AI«, is the evidence.
        from pdf_postprocess import confusable_words
        doc = 'The use of AI grows, and AI usage differs. NovaAI and NovaAI again. Of 10 firms, IO and IO ports. et al.'
        raw = 'AI in the body.\n\nAl transformations and Al usage at NovaAl, 10 of them &lt; al.'
        self.assertEqual(confusable_words(raw, doc), [('Al', 'AI', 2), ('NovaAl', 'NovaAI', 1)])
        issues = [i for i in r4(raw, doc, doc) if 'Al«' in i]  # an export removes the FB reference from the text
        self.assertEqual(len(issues), 2)
        self.assertIn('»Al«', issues[0]); self.assertIn('»AI«', issues[0])
        # the word stands in the text layer itself, the layer's word stands only once, or there is no text layer
        self.assertEqual(confusable_words('Al usage', 'Al Jones said AI and AI'), [])
        self.assertEqual(confusable_words('Al usage', 'AI once'), [])
        self.assertEqual(confusable_words('Al usage', ''), [])
        self.assertEqual([i for i in propose(raw, doc, rules=('R4',), doc=doc)[2] if 'Al«' in i], issues)

    def test_r5_broken_ligatures_and_split_words(self):
        doc = ' '.join(['infl uence fl ows signifi cant'] * 3) + ' gives gives gen tle gentle gentle.'
        text, ch = r5('Large infl uence and fl ows. He gi ves us it and for man.', doc, _word_evidence(doc))
        self.assertIn('influence', text); self.assertIn('flows', text)
        self.assertIn('gives', text)
        self.assertIn('for man', text)  # stop words are never joined

    def test_r5_real_word_pairs_kept(self):
        doc = 'University of Testby. Universityof x. University of Oslo and University of Bergen.'
        self.assertEqual(r5('at the University of Testby', doc, _word_evidence(doc))[1], [])

    def test_r6_reference_list_becomes_paragraphs(self):
        raw = 'Text\n- Hale, B. K. (2000). Planning. TestNews, 4, 12.\n- ---, ---, and B. (2003). More. X, 3.\n* Footnote'
        text, ch = r6(raw, 'Hale, B. K. (2000) ——— , ———')
        self.assertIn('Text\nHale, B. K. (2000)', text)
        self.assertIn('\n\n———, ———, and B. (2003)', text)
        self.assertIn('\n\\* Footnote', text)
        self.assertEqual(r6(raw, '• Hale, B. K. (2000)')[0].count('- Hale'), 1)  # bullet in the PDF: untouched

    def test_r6_initials_first_and_split_numbered_reference(self):
        raw = ('## References\n\n- L. A. Northam, S. Sample, and O. Testen. TEST: An Invented Paper Title. In International '
               'Conference on\n2. [Annual Meetings, 2024. URL https: //proceedings.example.org/x.html\n'
               '3. Testlab. Introducing Widget, September 2026. URL https://www.example.org/widget.\n'
               '- J. Bay, L. Sand, and B. Pine. Another invented title. Preprint, 2025.\n'
               '- M. van Testen and F. Cove. A third title. NAACL, 2019.')
        text, ch = r6(raw, 'no bullets here')
        self.assertNotIn('\n- ', text)
        self.assertNotIn('\n2. ', text)
        self.assertIn('International Conference on [Annual Meetings, 2024. URL https://proceedings', text)
        self.assertIn('\n\nTestlab. Introducing Widget', text)
        self.assertIn('\n\nM. van Testen and F. Cove', text)
        check_results(raw, ch, text)

    def test_r2_dash_outside_alignment_from_same_page(self):
        raw = 'Sidebar: plan for tomorrow-not at the level of tasks. Main column text continues with other words.'
        layer = 'Main column text continues with other words.\nSidebar: plan for\ntomorrow—not at the level of tasks.'
        text = propose(raw, layer, rules=('R2',))[0]
        self.assertIn('tomorrow—not', text)
        self.assertEqual(propose('A well-known fact here.', 'A well-known fact here. Also well—known?', rules=('R2',))[0],
                         'A well-known fact here.')  # if the word pair has a hyphen in the text layer, it is not touched

    @unittest.skipUnless(_wordlist(), 'requires the system word list /usr/share/dict/words')
    def test_r2_compound_split_at_line_end_is_a_marker(self):
        body = 'The team will convene the people who decide and prepare the materials for the meeting this week. '
        raw = body * 3 + 'They convene decisionmakers and a prepared group.'
        layer = body * 3 + 'They convene decision-\nmakers and a pre-\npared group.'
        issues = propose(raw, layer, rules=('R2',))[2]
        self.assertTrue(any('decision-makers' in i for i in issues))
        self.assertFalse(any('pre-pared' in i for i in issues))  # a word in the word list is an ordinary hyphenation

    def test_r4_stray_character_not_in_text_layer(self):
        raw = '## Title\n\n<!-- image -->\n\nZ\n\nPhoto by A. Person\n\n2\n\nI'
        issues = r4(raw, 'Title\nPhoto by A. Person\n2\nI')
        self.assertTrue(any('»Z«' in i for i in issues))
        self.assertFalse(any('»I«' in i or '»2«' in i for i in issues))

    def test_ligatures_for_text_layer_path(self):
        raw = 'It deﬁnes the ﬁrst step.\nThey brieﬂy agree.'
        text, ch = ligatures(raw)
        self.assertEqual(text, 'It defines the first step.\nThey briefly agree.')
        self.assertEqual(len(ch), 2)
        check_results(raw, ch, text)

    def test_r7_links_and_urls(self):
        raw = 'See [Hale 2011](https://example.org/ref/4) and https://ex.com/a\\_b plus www.ex.com/ new-page here.'
        text, ch = r7(raw, 'See Hale 2011 and https://ex.com/a_b plus www.ex.com/\nnew-page here.')
        self.assertEqual(text, 'See Hale 2011 and https://ex.com/a_b plus www.ex.com/new-page here.')

    def test_r8_formula_codes_only_with_paired_brackets(self):
        self.assertEqual(r8('f ðxÞ ¼ a þ b')[0], 'f (x) = a + b')
        self.assertEqual(r8('Sam ¼ x')[1], [])

    def test_r9_joins_paragraph_split_at_column_break(self):
        text, ch = r9('It was an important\n\ndecision for everyone.\n\nNew sentence.\n\nends here.')
        self.assertEqual(text, 'It was an important decision for everyone.\n\nNew sentence.\n\nends here.')

    def test_r9_skips_text_ocr_from_picture(self):
        # text Docling OCRed from a screenshot is not joined; the body text still is.
        page_part = dict(pictures=[dict(self_ref='#/pictures/0')], groups=[dict(self_ref='#/groups/0', parent={'$ref': '#/pictures/0'})],
                    texts=[dict(text='User: what is', parent={'$ref': '#/pictures/0'}),
                           dict(text='the answer to that', parent={'$ref': '#/groups/0'}),
                           dict(text='It was an important', parent={'$ref': '#/body'})])
        text, ch = r9('User: what is\n\nthe answer to that\n\nIt was an important\n\ndecision for everyone.', page_part)
        self.assertEqual(text, 'User: what is\n\nthe answer to that\n\nIt was an important decision for everyone.')

    def test_r4_new_markers(self):
        joined = ' '.join(r4('Questions about data. QUILLON:\n\nsmall start\n\n' + 'A repeated paragraph with many words in it here. ' * 1 + '\n\n'
                             + 'A repeated paragraph with many words in it here. \n\nx^c and $5 or $x$ here'))
        for word in ['QUILLON', 'lowercase letter', 'twice', '<sup>', 'dollar sign']:
            self.assertIn(word, joined)

    def test_bundle_output_passes_contract_after_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Path(tmp)
            (b / 'docling-pages').mkdir()
            (b / 'docling-pages/001-reading.txt').write_text(RAW, encoding='utf-8')
            (b / 'raw-pdf.json').write_text(json.dumps(dict(pages=[dict(page=1, text=LAYER)])), encoding='utf-8')
            template = {'1': dict(source_sha256='s', page=1, raw_file='docling-pages/001-reading.txt',
                                  raw_text_sha256=digest(RAW), reading_sha256=digest(RAW), status=bank_schema.term('not-rechecked'),
                                  issues=[bank_schema.names().text('prepare_review_unchecked')], changes=[])}
            (b / 'reviews-template.json').write_text(json.dumps(template), encoding='utf-8')
            reviews, total = process_note(b)
            r = reviews['1']
            self.assertEqual(r['status'], bank_schema.term('not-rechecked'))
            self.assertEqual(r['raw_text_sha256'], digest(RAW))
            self.assertEqual(total['R1'], 1)
            # The agent approves the proposals on the page image and closes the page
            r.update(reviewer='Tester', date='2026-11-10', status=bank_schema.term('checked'), issues=[])
            text, changes, status, issues = apply_review(RAW, r, 's', digest(RAW), 1)
            self.assertEqual(digest(text), r['reading_sha256'])
            proposal = bank_schema.names().text('pdf_postprocess_reason').split('(')[0].strip()  # 'Machine proposal'
            self.assertTrue(all(c['reason'].startswith(proposal) for c in changes))

    def test_stale_template_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Path(tmp)
            (b / 'docling-pages').mkdir()
            (b / 'docling-pages/001-reading.txt').write_text(RAW, encoding='utf-8')
            (b / 'raw-pdf.json').write_text(json.dumps(dict(pages=[dict(page=1, text=LAYER)])), encoding='utf-8')
            (b / 'reviews-template.json').write_text(json.dumps({'1': dict(page=1, raw_file='docling-pages/001-reading.txt',
                raw_text_sha256='wrong', changes=[], issues=[])}), encoding='utf-8')
            with self.assertRaises(ValueError):
                process_note(b)


class LaterRuleTests(unittest.TestCase):
    """R12-R15 on invented pages."""

    def test_r12_joins_soft_hyphen_at_line_break_only_with_evidence(self):
        raw = 'The plan was imple\u00ad mented last year.'
        text, ch = r12(raw, 'The plan was imple-\nmented last year. It was implemented quickly.')
        self.assertEqual(text, 'The plan was implemented last year.')
        self.assertEqual([c['rule'] for c in ch], ['R12'])
        # The joined word stands nowhere unbroken: the soft hyphen may be the word's own hyphen.
        self.assertEqual(r12(raw, 'The plan was imple-\nmented last year.'), (raw, []))
        self.assertEqual(r12(raw), (raw, []))

    def test_r12_leaves_a_word_the_text_layer_also_hyphenates(self):
        raw = 'A top\u00ad down model.'
        self.assertEqual(r12(raw, 'A top-\ndown model. Topdown and top-down are both used.'), (raw, []))

    def test_r12_joins_a_word_broken_twice(self):
        text, ch = r12('On socio\u00ad eco\u00ad nomics.', 'Socioeconomics is a subject.')
        self.assertEqual(text, 'On socioeconomics.')

    def test_r13_empties_copies_of_a_spanning_group_heading(self):
        raw = '| Name | 2024 | 2025 |\n|---|---|---|\n| Group AB | Group AB | Group AB |\n| Robin | 5 | 5 |\n| 7 | 7 | 7 |\n| Yes | Yes |'
        text, ch = r13(raw)
        self.assertEqual(text.split('\n')[2], '| Group AB |          |          |')
        self.assertEqual(len(ch), 1)
        self.assertEqual(text.split('\n')[3:], raw.split('\n')[3:])  # equal numbers and a two-cell row are left alone

    def test_r13_requires_the_span_in_doclings_table_when_it_is_known(self):
        raw = '| Group AB | Group AB | Group AB |'
        cell = dict(text='Group AB', col_span=3)
        self.assertEqual(len(r13(raw, dict(tables=[dict(data=dict(table_cells=[cell]))]))[1]), 1)
        cell = dict(text='Group AB', col_span=1)
        self.assertEqual(r13(raw, dict(tables=[dict(data=dict(table_cells=[cell] * 3))])), (raw, []))

    def test_r14_removes_the_repeated_line_only_from_the_end_of_the_page(self):
        line = 'next page begins with these words and'
        text, ch = r14('First paragraph ends here.\n\n' + line, line)
        self.assertEqual(text, 'First paragraph ends here.')
        self.assertEqual([c['rule'] for c in ch], ['R14'])
        self.assertEqual(r14('The last paragraph runs on ' + line, line)[0], 'The last paragraph runs on')
        moved = line + '\n\nThe page goes on after it.'
        self.assertEqual(r14(moved, line), (moved, []))
        twice = line + '\n\nText between.\n\n' + line
        self.assertEqual(r14(twice, line), (twice, []))
        self.assertEqual(r14('Text\n\n' + line), ('Text\n\n' + line, []))

    def test_page_headers_at_the_top_of_three_pages(self):
        body = 'continues here in the text with more words, so the paragraph is longer than a header line.'
        texts = {1: 'NORTHWIND\n\n# Title\n\nBody text.', 2: '<!-- image -->\n\nNORTHWIND\n\nMARKET NOTES\n\n' + body,
                 3: 'NORTHWIND\n\nMARKET NOTES\n\n' + body, 4: 'NORTHWIND\n\nMARKET NOTES\n\n' + body, 5: 'Only here\n\n' + body}
        self.assertEqual(page_headers(texts), {1: ['NORTHWIND'], 2: ['NORTHWIND', 'MARKET NOTES'], 3: ['NORTHWIND', 'MARKET NOTES'],
                                               4: ['NORTHWIND', 'MARKET NOTES']})
        self.assertEqual(page_headers({p: texts[p] for p in (2, 3)}), {})  # two pages do not show a repetition

    def test_r15_removes_the_header_and_r9_does_not_join_it(self):
        raw = '<!-- image -->\n\nNORTHWIND\n\nMARKET NOTES\n\ncontinues here in the text.'
        text, ch = r15(raw, ['NORTHWIND', 'MARKET NOTES'])
        self.assertEqual(text, '<!-- image -->\n\ncontinues here in the text.')
        self.assertEqual([c['rule'] for c in ch], ['R15', 'R15'])
        self.assertEqual(r15('NORTHWIND', ['NORTHWIND']), ('NORTHWIND', []))  # nothing else on the page
        plain = 'NORTHWIND\n\ncontinues here in the text.'
        self.assertEqual(r9(plain)[0], 'NORTHWIND continues here in the text.')
        self.assertEqual(r9(plain, headers=['NORTHWIND']), (plain, []))

    def test_bundle_keeps_removed_header_as_metadata_and_spares_the_first_page(self):
        body = 'continues here in the text with more words than a header.'
        with tempfile.TemporaryDirectory() as tmp:
            b = Path(tmp)
            (b / 'docling-pages').mkdir()
            template, layers = {}, []
            for n in range(1, 5):
                raw = 'NORTHWIND\n\n' + body
                (b / f'docling-pages/{n:03d}-reading.txt').write_text(raw, encoding='utf-8')
                layers.append(dict(page=n, text='NORTHWIND\n' + body))
                template[str(n)] = dict(page=n, raw_file=f'docling-pages/{n:03d}-reading.txt', raw_text_sha256=digest(raw),
                                        reading_sha256=digest(raw), preserved_metadata=['Page %d' % n], issues=[], changes=[])
            (b / 'raw-pdf.json').write_text(json.dumps(dict(pages=layers)), encoding='utf-8')
            (b / 'reviews-template.json').write_text(json.dumps(template), encoding='utf-8')
            reviews, total = process_note(b)
        self.assertEqual(total['R15'], 3)
        self.assertEqual(total['R9'], 0)
        self.assertEqual(reviews['1']['changes'], [])
        self.assertEqual(reviews['1']['preserved_metadata'], ['Page 1'])
        self.assertEqual(reviews['2']['preserved_metadata'], ['Page 2', 'NORTHWIND'])
        self.assertEqual(reviews['2']['reading_sha256'], digest(body))
        self.assertEqual(reviews['2']['postprocessing']['version'], 7)


def font_value(*parts):
    """The text layer's characters as pdf_fonts() returns them: (char, size, weight, italic, font family)."""
    out = []
    for text, size, weight in parts:
        out += [(c, size if c.isalnum() else 0.0, weight if c.isalnum() else 0, False, 'Body' if weight < 600 else 'Head')
                for c in text + ' ']
    return out


BODY = ('Ordinary body text with many words, so the body text font is clear. ' * 5, 10.0, 400)


class HeadingTests(unittest.TestCase):
    def test_r10_levels_from_font_size(self):
        texts = {1: '## Document title\n\n## First section\n\n## A subsection\n\nText.',
                 2: '## Second section\n\n## Another subsection\n\n## Third section\n\n## Last subsection'}
        sk = {1: font_value(('Document title', 24.0, 700), BODY, ('First section', 14.0, 700), ('A subsection', 10.0, 700)),
              2: font_value(BODY, ('Second section', 14.0, 700), ('Another subsection', 10.0, 700), ('Third section', 14.0, 700),
                        ('Last subsection', 10.0, 700))}
        lv = heading_levels(texts, sk)
        got = {line: prop for items in lv.values() for line, level, prop, style in items}
        self.assertIsNone(got['## Document title'])  # once and largest: the title is not touched
        self.assertEqual(got['## First section'], 2)
        self.assertEqual(got['## A subsection'], 3)
        issues = r10(texts[1], lv[1])
        self.assertEqual(len(issues), 1)
        names = bank_schema.names()
        self.assertIn(names.text('pdf_postprocess_r10_item', title='A subsection', level=3,
                                 style='10 pt ' + names.text('pdf_postprocess_r10_bold')), issues[0])
        self.assertNotIn('First section', issues[0])
        self.assertEqual(propose(texts[1], level_map=lv[1], rules=('R10',))[0], texts[1])  # only items, no correction

    def test_r10_numbered_headings_calibrate_and_body_font_is_ignored(self):
        texts = {1: '## 1. Introduction\n\n## 1.1 Background\n\n## Basis of the method\n\n## JXMPL 12,7\n\n## 2. Data'}
        sk = {1: font_value(BODY, ('1. Introduction', 12.0, 700), ('1.1 Background', 10.0, 700), ('Basis of the method', 10.0, 700),
                        ('JXMPL 12,7', 10.0, 400), ('2. Data', 12.0, 700))}
        got = {line: prop for line, level, prop, style in heading_levels(texts, sk)[1]}
        self.assertEqual(got['## Basis of the method'], 3)  # same font as 1.1
        self.assertIsNone(got['## JXMPL 12,7'])  # the body text's font settles nothing
        issues = r10(texts[1], heading_levels(texts, sk)[1])
        self.assertIn('Basis of the method', issues[0])
        self.assertNotIn('Background', issues[0])  # numbered headings belong to R3

    def test_r10_no_proposal_without_hierarchy_or_text_layer(self):
        texts = {1: '## One\n\n## Two\n\n## Three'}
        sk = {1: font_value(BODY, ('One', 12.0, 700), ('Two', 12.0, 700), ('Three', 12.0, 700))}
        self.assertEqual(r10(texts[1], heading_levels(texts, sk)[1]), [])
        self.assertEqual(heading_levels(texts, {1: []}), {})

    def test_r11_caption_from_page_header_above_picture(self):
        raw = 'Body text.\n\n<!-- image -->\n\nMore text.'
        doc = {'body': {'children': [{'$ref': '#/texts/1'}, {'$ref': '#/pictures/0'}]},
               'texts': [{'text': 'Figure 1: Sample flow model', 'content_layer': 'furniture', 'label': 'page_header',
                          'prov': [{'bbox': {'l': 100, 't': 500, 'r': 300, 'b': 490, 'coord_origin': 'BOTTOMLEFT'}}]},
                         {'text': 'Body text.', 'content_layer': 'body', 'label': 'text'}],
               'pictures': [{'content_layer': 'body', 'prov': [{'bbox': {'l': 90, 't': 485, 'r': 320, 'b': 200}}]}],
               'tables': []}
        text, changes, issues = r11(raw, doc)
        self.assertEqual(text, 'Body text.\n\nFigure 1: Sample flow model\n\n<!-- image -->\n\nMore text.')
        self.assertEqual(issues, [])
        check_results(raw, changes, text)
        doc['pictures'][0]['prov'][0]['bbox']['t'] = 300  # far below the title: only an item
        text, changes, issues = r11(raw, doc)
        self.assertEqual((text, changes), (raw, []))
        self.assertIn('Figure 1: Sample flow model', issues[0])

    def test_r11_caption_above_second_table(self):
        raw = '| a | b |\n|---|---|\n| 1 | 2 |\n\nText\n\n| c | d |\n|---|---|'
        box = lambda t, b: {'l': 50, 't': t, 'r': 500, 'b': b}
        doc = {'body': {'children': [{'$ref': '#/tables/0'}, {'$ref': '#/texts/1'}, {'$ref': '#/tables/1'}]},
               'texts': [{'text': 'TABLE 2 Sample results', 'content_layer': 'furniture', 'prov': [{'bbox': box(400, 390)}]},
                         {'text': 'Text', 'content_layer': 'body'}],
               'tables': [{'content_layer': 'body', 'prov': [{'bbox': box(700, 600)}]},
                          {'content_layer': 'body', 'prov': [{'bbox': box(388, 100)}]}], 'pictures': []}
        text = r11(raw, doc)[0]
        self.assertIn('Text\n\nTABLE 2 Sample results\n\n| c | d |', text)


try:
    import pypdfium2
except ImportError:
    pypdfium2 = None


@unittest.skipUnless(pypdfium2, 'requires pypdfium2 (the docling environment)')
class PdfFontTests(unittest.TestCase):
    def test_size_and_weight_from_text_layer(self):
        import ctypes
        import pypdfium2.raw as raw
        from pdf_postprocess import pdf_fonts, body_style, _style
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 't.pdf'
            pdf = pypdfium2.PdfDocument.new()
            page = pdf.new_page(595, 842)
            y = 800
            for text, font, size in [('Main Heading', 'Helvetica-Bold', 16), ('Body text with many words in it here.', 'Times-Roman', 10),
                                     ('Sub heading', 'Helvetica-Bold', 11), ('More plain body text that is long enough.', 'Times-Roman', 10)]:
                obj = raw.FPDFPageObj_NewTextObj(pdf.raw, font.encode(), size)
                ws = (text + '\x00').encode('utf-16-le')
                raw.FPDFText_SetText(obj, ctypes.cast(ctypes.c_char_p(ws), ctypes.POINTER(raw.FPDF_WCHAR)))
                raw.FPDFPageObj_Transform(obj, 1, 0, 0, 1, 50, y)
                raw.FPDFPage_InsertObject(page.raw, obj)
                y -= 30
            raw.FPDFPage_GenerateContent(page.raw)
            pdf.save(str(path))
            page.close(); pdf.close()
            sk = pdf_fonts(path)
        body = body_style(sk)
        self.assertEqual(body[:2], (10.0, 400))
        self.assertEqual(_style(sk[1], 'Main Heading', body)[:2], (16.0, 700))
        self.assertEqual(_style(sk[1], 'Sub heading', body)[:2], (11.0, 700))
        self.assertIsNone(_style(sk[1], 'does not exist', body))


if __name__ == '__main__':
    unittest.main()
