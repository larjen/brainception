#!/usr/bin/env python3
"""The page check must state how the page was reviewed: images only when needed."""
import unittest
from bank_schema import names, term
from pdf_contract import seen_errors, image_required

NAMES = names()
IMAGE, TEXT_SEEN = term('image'), term('text')

TEXT = 'Ordinary body text. ' * 20
SET = 'The whole page was seen in the rendering and compared with the text layer.'


def rev(seen, obs, status=term('checked')):
    return dict(seen_as=seen, observations=obs, status=status)


class SeenTests(unittest.TestCase):
    def test_reasons(self):
        self.assertIsNone(image_required(TEXT, term('checked')))
        self.assertEqual(NAMES.text('pdf_contract_image_found'), image_required(TEXT + '\n<!-- image -->', term('checked')))
        self.assertEqual(NAMES.text('pdf_contract_not_fully_checked'), image_required(TEXT, term('partly-checked')))
        self.assertEqual(NAMES.text('pdf_contract_little_text'), image_required('Short.', term('checked')))

    def test_text_pages_and_image_pages_pass(self):
        reviews = {'1': rev(TEXT_SEEN, ['Compared with the text layer; names and figures match.']),
                   '2': rev(IMAGE, ['The photo has a caption, which is included.'])}
        raws = {'1': TEXT, '2': TEXT + '<!-- image -->'}
        self.assertEqual(seen_errors(reviews, raws), [])

    def test_missing_seen_as(self):
        self.assertTrue(any('set seen_as' in e for e in seen_errors({'1': rev(None, ['x'])}, {'1': TEXT})))

    def test_image_page_cannot_be_text_only(self):
        errs = seen_errors({'1': rev(TEXT_SEEN, ['Compared.'])}, {'1': TEXT + '<!-- image -->'})
        self.assertTrue(any('must be seen as an image' in e for e in errs))
        errs = seen_errors({'1': rev(TEXT_SEEN, ['Compared.'], term('partly-checked'))}, {'1': TEXT})
        self.assertTrue(any('must be seen as an image' in e for e in errs))

    def test_text_page_cannot_claim_seen(self):
        errs = seen_errors({'1': rev(TEXT_SEEN, [SET])}, {'1': TEXT})
        self.assertTrue(any('says the page was seen' in e for e in errs))

    def test_copied_observation_is_not_enough(self):
        reviews = {str(p): rev(IMAGE, [SET]) for p in range(1, 4)}
        errs = seen_errors(reviews, {str(p): TEXT for p in range(1, 4)})
        self.assertEqual(len(errs), 3)
        reviews['2']['observations'].append('Pull quote rendered as a quote.')
        errs = seen_errors(reviews, {str(p): TEXT for p in range(1, 4)})
        self.assertEqual([e[:6] for e in errs], ['Page 1', 'Page 3'])

    def test_majority_boilerplate_is_copied_even_if_one_page_differs(self):
        reviews = {str(p): rev(IMAGE, [SET]) for p in range(1, 6)}
        reviews['5'] = rev(IMAGE, ['The page is a photo without text.'])
        errs = seen_errors(reviews, {str(p): TEXT for p in range(1, 6)})
        self.assertEqual([e[:6] for e in errs], ['Page 1', 'Page 2', 'Page 3', 'Page 4'])


    def test_supplement_page_must_be_seen_as_image(self):
        # a gap in the saved PDF can only be settled on the page image.
        review = rev(TEXT_SEEN, ['Compared with the text layer.'])
        review['supplements'] = [dict(id='web-1')]
        errs = seen_errors({'1': review}, {'1': TEXT})
        self.assertTrue(any('supplement' in e for e in errs))

if __name__ == '__main__':
    unittest.main()
