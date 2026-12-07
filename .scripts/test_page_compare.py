import json
import tempfile
import unittest
from pathlib import Path
from page_compare import (Vocabulary, addresses, image_reason, word_errors, entries, reading_order, compare,
                               lost, undecided, repeated_lines)
import bank_schema

N = bank_schema.names()
PAGE_COMPARISON = N.words['phrases']['page_comparison']  # the prefix of the page comparison's points

try:
    import pypdfium2  # noqa: F401
    from PIL import Image
    PDFIUM = True
except ImportError:
    PDFIUM = False

# Made-up examples of the kinds of errors found in real PDFs.
LINE = 'patchy, although the crew rehearsed each step and was'
LAYER = ('Harbour logistics was called\n' + LINE + '\nconsidered a weak point for the ferry office. '
         'Left column ends here.\nRight column starts with lanterns and ropes on the lower quay of the old pier.')


def bundle(folder, layers, readings, alltexts=None):
    folder = Path(folder)
    (folder / 'docling-pages').mkdir(parents=True)
    pages = [dict(page=i, text=t) for i, t in enumerate(layers, 1)]
    (folder / 'raw-pdf.json').write_text(json.dumps(dict(source_sha256='x', pages=pages)), encoding='utf-8')
    for i, text in enumerate(readings, 1):
        (folder / f'docling-pages/{i:03d}-reading.txt').write_text(text, encoding='utf-8')
        extra = (alltexts or [''] * len(readings))[i - 1]
        (folder / f'docling-pages/{i:03d}-all-text.txt').write_text(text + '\n' + extra, encoding='utf-8')
    return folder


class LostTests(unittest.TestCase):
    def test_finds_lost_line(self):
        docling = ('Right column starts with lanterns and ropes on the lower quay of the old pier.\n\n'
                   'Harbour logistics was called considered a weak point for the ferry office. Left column ends here.')
        self.assertEqual(lost(LAYER, docling), [LINE])

    def test_column_order_spaces_and_ligatures_are_not_losses(self):
        docling = ('## Right column starts with lanterns and ropes on the lower quay of the old pier.\n\n'
                   'Harbour logistics was called patchy, although the crew rehear- sed each step and '
                   'was considered a weak point for the ferry office. Left column ends here.')
        self.assertEqual(lost(LAYER, docling), [])
        self.assertEqual(lost('the scientiﬁc inquiry of the past fifty years', 'the scienti fic inquiry of the past fifty years'), [])

    def test_short_credit_line_on_empty_page(self):
        self.assertEqual(lost('PHOTOGRAPHER/AGENCY', ''), ['PHOTOGRAPHER/AGENCY'])
        self.assertEqual(lost('42', ''), [])


class WordErrorTests(unittest.TestCase):
    LAYER = ('Integrity and clarity matter. The rules and order view of Smith\'s study is common in rules and '
             'practice and in research on the rules. Ongoing changes such as rainfall help workers. '
             'The con flicts are many and the in fluential work too. We help.')

    def test_finds_merged_and_split_words(self):
        vocab = Vocabulary(self.LAYER)
        docling = ('Integrity andclarity matter. The rulesand order view of Smith \'s study. Ongoingchanges such '
                   'as rainfall helpworkers. clarity and rules and help workers ongoing changes.')
        found = word_errors(docling, vocab, {w: 2 for w in ['and', 'clarity', 'rules', 'ongoing', 'changes', 'help',
                                                        'workers', 'smith']})
        self.assertIn(N.text('page_compare_word_error', docling='andclarity', layer='and clarity'), found)
        self.assertIn(N.text('page_compare_word_error', docling='rulesand', layer='rules and'), found)
        self.assertIn(N.text('page_compare_word_error', docling='Smith \'s', layer='smith\'s'), found)
        self.assertIn(N.text('page_compare_word_error', docling='Ongoingchanges', layer='ongoing changes'), found)
        self.assertIn(N.text('page_compare_word_error', docling='helpworkers', layer='help workers'), found)

    def test_text_layer_breaks_are_not_docling_errors(self):
        vocab = Vocabulary(self.LAYER)
        found = word_errors('The conflicts are many and the influential work too.', vocab, {'the': 3, 'conflicts': 1})
        self.assertEqual(found, [])


class AddressTests(unittest.TestCase):
    def test_changed_doi_is_reported_and_link_targets_ignored(self):
        layer = 'Doe, J. (2019). https://doi.org/10.1234/example-0001 and www.example.org/a_b'
        self.assertEqual(addresses('https://doi.org/10.1234/example–0001', layer),
                         ['https://doi.org/10.1234/example–0001'])
        self.assertEqual(addresses('https://doi.org/10.1234/example-0001 www.example.org/a\\_b', layer), [])
        self.assertEqual(addresses('[Link](http://links.example.org/a/ref12)', layer), [])

    def test_address_split_over_lines_in_text_layer(self):
        self.assertEqual(addresses('https://doi.org/10.1234/example-0001', 'https://doi.org/10.1234/example-\n0001'), [])


class OrderTests(unittest.TestCase):
    def test_browser_print_out_of_order(self):
        printed = {1: 1, 2: 3, 3: 4, 4: 2, 5: 5}
        result = reading_order({p: f'text\nhttps://news.example.org/article\n{n}/5' for p, n in printed.items()})
        self.assertEqual(result['order'], [1, 4, 2, 3, 5])

    def test_in_order_or_no_footer(self):
        self.assertIsNone(reading_order({p: f'text {p}/3' for p in (1, 2, 3)}))
        self.assertIsNone(reading_order({1: 'text', 2: 'text'}))


class CompareTests(unittest.TestCase):
    def test_report_points_image_reason_and_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            reading = ('Harbour logistics was called considered a weak point for the ferry office. Left column '
                       'ends here.\n\nRight column starts with lanterns and ropes on the lower quay of the old pier.')
            folder = bundle(tmp, [LAYER, '', 'Header 2/3'], [reading, 'Scanned text that Docling has read with OCR.', 'x'])
            report = compare(folder)
            page = report['pages']['1']
            self.assertEqual(page['lost'], [LINE])
            self.assertEqual(image_reason(page), N.text('page_compare_reason_lost'))
            self.assertTrue(any(LINE in x for x in entries(page)))
            self.assertEqual(report['pages']['2']['scanning'], N.text('page_compare_no_text_layer'))
            self.assertEqual(report['pages']['2']['lost'], [])
            # With the check file, the fragment is settled when it is inserted or mentioned in an observation.
            inserted = {'1': dict(changes=[dict(before='called considered', after='called\n' + LINE + ' considered')])}
            self.assertEqual(compare(folder, reviews=inserted)['pages']['1']['undecided'], [])
            noted = {'1': dict(changes=[], observations=['The line »patchy, although the crew …« is not on the page.'])}
            self.assertEqual(compare(folder, reviews=noted)['pages']['1']['undecided'], [])
            self.assertEqual(compare(folder, reviews={'1': dict(changes=[])})['pages']['1']['undecided'], [LINE])

    def test_running_heads_are_not_losses(self):
        heads = [f'JXMPL 12,7 55{p}\nBody text number {p} goes here and continues for a while.' for p in range(1, 4)]
        readings = [f'Body text number {p} goes here and continues for a while.' for p in range(1, 4)]
        with tempfile.TemporaryDirectory() as tmp:
            report = compare(bundle(tmp, heads, readings))
        self.assertTrue(all(not e['lost'] for e in report['pages'].values()))

    def test_postprocessing_writes_points_and_image_reason(self):
        from text_check import digest
        from pdf_postprocess import process_note
        reading = ('Harbour logistics was called considered a weak point for the ferry office. Left column '
                   'ends here.\n\nRight column starts with lanterns and ropes on the lower quay of the old pier.')
        with tempfile.TemporaryDirectory() as tmp:
            folder = bundle(tmp, [LAYER], [reading])
            (folder / 'reviews-template.json').write_text(json.dumps({'1': dict(
                raw_file='docling-pages/001-reading.txt', raw_text_sha256=digest(reading), image_needed=None,
                issues=[], changes=[])}), encoding='utf-8')
            reviews, total = process_note(folder)
        review = reviews['1']
        self.assertEqual(review['image_needed'], N.text('page_compare_reason_lost'))
        self.assertTrue(any(LINE in x and x.startswith(PAGE_COMPARISON) for x in review['issues']))
        self.assertEqual(total['page_compare'], 1)

    def test_joined_word_a_proposal_restores_is_not_reported_again(self):
        # the dash Docling dropped is restored by R2, so the joined word is settled; a joined word that no
        # proposal touches is still reported.
        from text_check import digest
        from pdf_postprocess import process_note
        layer = ('The share rose forty percent—making the whole crew glad about the season. The percent mark was new, '
                 'and the making of ropes went on. A sense of clarity and trust grew, and trust in the rules grew.')
        reading = layer.replace('percent—making', 'percentmaking').replace('clarity and trust', 'clarity andtrust')
        with tempfile.TemporaryDirectory() as tmp:
            folder = bundle(tmp, [layer], [reading])
            raw = compare(folder)['pages']['1']['word_errors']
            (folder / 'reviews-template.json').write_text(json.dumps({'1': dict(
                raw_file='docling-pages/001-reading.txt', raw_text_sha256=digest(reading), image_needed=None,
                issues=[], changes=[])}), encoding='utf-8')
            reviews, total = process_note(folder)
            same = compare(folder, suggested={1: reading})['pages']['1']
        review = reviews['1']
        self.assertEqual(len(raw), 2)
        self.assertTrue(any('percent—making' in c['after'] for c in review['changes']))
        self.assertFalse(any('percentmaking' in x for x in review['issues']))
        self.assertTrue(any('andtrust' in x and x.startswith(PAGE_COMPARISON) for x in review['issues']))
        solved = review['postprocessing']['page_compare']['solved_by_suggestions']
        self.assertEqual(len(solved), 1)
        self.assertIn('percentmaking', solved[0])
        self.assertEqual(total['page_compare'], 1)
        # Without a proposal that changes the text, nothing counts as solved.
        self.assertEqual(same['word_errors'], raw)
        self.assertNotIn('solved_words', same)

    def test_undecided_ignores_unrelated_notes(self):
        self.assertEqual(undecided(['a b c d e'], 'x', dict(observations=['something else'])), ['a b c d e'])

    def test_inserted_footnote_mark_in_front_of_a_removed_print_line(self):
        # the text layer ends with the mark »[ 1 ]« and the printout's line; the mark is put in as »Bill[1]«.
        stump = '1 17.11.2026, 20.36 Example Talks | Example'
        text = 'He thanked Bill[1] for the advice.'
        line = '17.11.2026, 20.36 Example Talks | Example'
        self.assertEqual(undecided([stump], text, dict(preserved_metadata=[line])), [])
        self.assertEqual(undecided([stump], text, dict(observations=['Print line removed: ' + line])), [])
        # the print line itself must still be mentioned, and a mark the text does not hold is still part of the loss
        self.assertEqual(undecided([stump], text, dict(preserved_metadata=['[ 1 ]'])), [stump])
        self.assertEqual(undecided([stump], 'He thanked Bill for the advice.', dict(preserved_metadata=[line])), [stump])
        # a removed footnote text is still reported, with or without its mark
        note = '1 See the full interview in the appendix'
        self.assertEqual(undecided([note], text, dict(observations=['something else'])), [note])
        # what is left after the mark must still be a fragment by itself
        self.assertEqual(undecided(['1 ab cd'], text, dict(observations=['ab cd'])), ['1 ab cd'])


class RepeatedLineTests(unittest.TestCase):
    """A browser printout's invisible copy of the next page's first line; the PDF's facts are invented."""
    COPY = 'harbour office opened the ledger again and'
    ONE = 'The ferry crew counted every crate on the quay before the\n' + COPY
    TWO = COPY + '\nfound nothing missing from the winter stores.'

    def test_found_only_when_invisible_here_and_visible_on_the_next_page(self):
        layer = {1: self.ONE, 2: self.TWO}
        hidden = dict(invisible_words=self.COPY.split())
        self.assertEqual(repeated_lines(layer, {1: hidden}), {1: self.COPY})
        self.assertEqual(repeated_lines(layer, {}), {})  # without the PDF the text alone decides nothing
        self.assertEqual(repeated_lines(layer, {1: dict(invisible_words=['other', 'hidden', 'words'])}), {})
        self.assertEqual(repeated_lines(layer, {1: hidden, 2: hidden}), {})  # invisible on both pages: not a copy
        self.assertEqual(repeated_lines({1: self.ONE, 2: 'Another page begins.'}, {1: hidden}), {})

    def test_report_names_the_line_and_a_proposal_settles_it(self):
        reading = self.ONE.replace('\n', '\n\n')
        with tempfile.TemporaryDirectory() as tmp:
            folder = bundle(tmp, [self.ONE, self.TWO], [reading, self.TWO.replace('\n', ' ')])
            facts = {1: dict(scanning=None, invisible=[self.COPY, 'Hidden production marker'],
                             invisible_words=self.COPY.split() + ['Hidden', 'production', 'marker'])}
            page = compare(folder, facts=facts)['pages']['1']
            self.assertEqual(page['repeated_line'], self.COPY)
            self.assertEqual(page['invisible'], ['Hidden production marker'])
            self.assertNotIn('invisible_words', page)
            self.assertIn(N.text('page_compare_issue_repeated_line', line=self.COPY), entries(page))
            self.assertTrue(image_reason(page))
            solved = compare(folder, facts=facts, suggested={1: reading.split('\n\n')[0]})['pages']['1']
            self.assertEqual(solved.get('repeated_line_solved'), self.COPY)
            self.assertNotIn('repeated_line', solved)
            self.assertNotIn(N.text('page_compare_issue_repeated_line', line=self.COPY), entries(solved))


def _pdf_with_text(path, visible, hidden, inherited=None):
    """A PDF page with visible text and text with invisible rendering (Tr 3), written with pypdf. inherited: a
    (width, height) the page does not carry itself but inherits from the document's page tree."""
    from pypdf import PdfWriter
    from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject
    writer = PdfWriter()
    page = writer.add_blank_page(*(inherited or (300, 200)))
    if inherited:
        for box in ('/MediaBox', '/CropBox', '/TrimBox', '/BleedBox', '/ArtBox'):
            if box in page:
                del page[NameObject(box)]
        tree = writer._root_object['/Pages'].get_object()
        tree[NameObject('/MediaBox')] = ArrayObject([FloatObject(0), FloatObject(0)] + [FloatObject(x) for x in inherited])
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'),
                             NameObject('/BaseFont'): NameObject('/Helvetica')})
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
    stream = DecodedStreamObject()
    stream.set_data(f'BT /F1 12 Tf 20 150 Td ({visible}) Tj ET BT /F1 12 Tf 3 Tr 20 100 Td ({hidden}) Tj ET'.encode('latin-1'))
    page[NameObject('/Contents')] = writer._add_object(stream)
    with open(path, 'wb') as out:
        writer.write(out)


@unittest.skipUnless(PDFIUM, 'requires pypdfium2 and Pillow (role docling)')
class PdfTests(unittest.TestCase):
    def test_invisible_text_is_reported(self):
        from page_compare import pdf_pages
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / 'a.pdf'
            _pdf_with_text(pdf, 'Visible words on the page', 'Hidden production marker')
            page = pdf_pages(pdf)[1]
        self.assertIsNone(page['scanning'])
        self.assertEqual(page['invisible'], ['Hidden production marker'])

    def test_page_that_inherits_its_box_is_judged_in_its_own_size(self):
        # a page without a box of its own inherits the document's. With a default page size the words were
        # looked for in the wrong place of the rendering, and visible text counted as invisible.
        import pypdfium2 as pdfium
        from page_compare import pdf_pages
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / 'inherited.pdf'
            _pdf_with_text(pdf, 'Visible words on the page', 'Hidden production marker', inherited=(300, 200))
            document = pdfium.PdfDocument(str(pdf))
            try:
                self.assertEqual(tuple(document[0].get_size()), (300, 200))
                self.assertEqual(tuple(document[0].get_bbox()), (0, 0, 300, 200))
            finally:
                document.close()
            page = pdf_pages(pdf)[1]
            own = Path(tmp) / 'own.pdf'
            _pdf_with_text(own, 'Visible words on the page', 'Hidden production marker')
            same = pdf_pages(own)[1]
        self.assertIsNone(page['scanning'])
        self.assertEqual(page['invisible'], ['Hidden production marker'])
        self.assertEqual(page, same)  # the same page with its own box gives the same result

    def test_full_page_image_without_text_is_a_scan(self):
        from page_compare import pdf_pages
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / 'scan.pdf'
            Image.new('L', (850, 1100), 255).save(pdf, resolution=100)
            page = pdf_pages(pdf)[1]
        self.assertEqual(page['scanning'], N.text('page_compare_scan_no_layer'))


if __name__ == '__main__':
    unittest.main()
