import unittest
from pdf_cells import table_cells, markdown, row_boundaries, clean, words_with_coordinates


class FakeTextPage:
    """Text and boxes for a small upright table with two columns and two rows."""
    text = 'Name Title\nRobin head of in\x02\nnovation'
    def get_text_range(self, i=0, n=None):
        return self.text if n is None else self.text[i:i + n]
    def get_charbox(self, k):
        return (10.0 * k, 0.0, 10.0 * k + 5, 100.0 - k)
    def get_text_bounded(self, left, bottom, right, top):
        return {(0, 1): 'Name', (1, 1): 'Title', (0, 0): 'Robin', (1, 0): 'head of in\x02\nnovation'}[(int(left >= 50), int(top > 60))]


class CellsTests(unittest.TestCase):
    def test_soft_hyphen_reported_not_silently_removed(self):
        meld = []
        self.assertEqual(clean('head of in\x02\nnovation', meld), 'head of in­novation')
        self.assertEqual(meld, ['in-|novation'])

    def test_upright_table_and_markdown(self):
        rows, meld = table_cells(FakeTextPage(), [0, 50, 100], [100, 60, 0], rotated=False)
        self.assertEqual(rows, [['Name', 'Title'], ['Robin', 'head of in­novation']])
        self.assertEqual(markdown(rows).splitlines()[2], '| Robin | head of innovation |')
        self.assertEqual(meld, ['in-|novation'])

    def test_each_entry_is_one_word(self):
        class Page(FakeTextPage):
            text = 'Name Title'
            def count_chars(self):
                return len(self.text)
        self.assertEqual([w['word'] for w in words_with_coordinates(Page())], ['Name', 'Title'])

    def test_row_names_give_boundaries(self):
        tp = FakeTextPage()
        self.assertEqual(row_boundaries(tp, ['Name', 'Robin'], 0.0, rotated=False), [102.0, 91.0, 0.0])
        with self.assertRaises(ValueError):
            row_boundaries(tp, ['Missing'], 0.0, rotated=False)


if __name__ == '__main__':
    unittest.main()
