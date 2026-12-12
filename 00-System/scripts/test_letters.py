"""The letters a locale file writes out before a name becomes an id or a file name."""
import unittest

import bank_schema


class Letters(unittest.TestCase):
    def test_letters_are_written_out_from_every_locale_file(self):
        # A name keeps its letters whatever language the bank is set up in.
        self.assertEqual(bank_schema.letters('ærø å'), 'aeroe aa')
        self.assertEqual(bank_schema.page_id('Ærø – Århus'), 'system-aeroe-aarhus')
        self.assertEqual(bank_schema.letters('zoë'), 'zoë')  # other accents are dropped later, by the caller

    def test_every_locale_file_has_a_table_of_single_lower_case_letters(self):
        root = bank_schema.SYSTEM_ROOT
        tables = [bank_schema.locale(root, x).get('letters') for x in bank_schema.available_locales(root)]
        self.assertTrue(all(isinstance(t, dict) for t in tables) and any(tables), tables)
        for table in tables:
            self.assertTrue(all(len(k) == 1 and k == k.lower() and v.isascii() and v for k, v in table.items()), table)


if __name__ == '__main__':
    unittest.main()
