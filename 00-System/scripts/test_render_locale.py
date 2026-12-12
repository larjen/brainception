#!/usr/bin/env python3
"""render_locale.py renders the names in system text from one schema locale to another, and only the names."""
import re
import unittest
from pathlib import Path
import render_locale as r
import bank_schema

ROOT = Path(__file__).resolve().parents[2]
# The tests render from Danish, so the Danish names come from the Danish language pack, not from literals.
DA = bank_schema.locale(ROOT, 'da')
SOURCES, MATERIAL, BACK = DA['folders']['sources'], DA['subfolders']['source_material'], DA['headings']['counterpoint']
DECISIONS, IMPROVEMENTS, TEMPLATES = DA['files']['system_decisions'], DA['files']['improvements'], bank_schema.TEMPLATES
HISTORY = DA['terms']['.archive/history/']


class RenderLocale(unittest.TestCase):
    def setUp(self):
        self.da_en = r.Renderer(ROOT, 'da', 'en')

    def test_names_in_code_links_paths_and_front_matter(self):
        src = ("---\nid: system-x\nmethod: %s\n---\n# X\n\n" % DA['values']['method']['generated'] +
               "Store it in `%s/<title>/%s/` and append to `## %s`. " % (SOURCES, MATERIAL, BACK) +
               "See [[%s]] and [the register](03-Bank/%s.md) and " % (DECISIONS, IMPROVEMENTS) +
               "[template](../%s/%s%%20–%%20journal.md). %s in prose stays.\n" % (TEMPLATES, DA['files']['template'], BACK))
        out = self.da_en.text(src)
        self.assertIn('method: generated', out)
        self.assertIn('`10-Sources/<title>/Source-material/`', out)
        self.assertIn('`## Counterpoint`', out)
        self.assertIn('[[System decisions]]', out)
        self.assertIn('(03-Bank/Improvements.md)', out)
        self.assertIn('(../00-System/templates/Template%20–%20journal.md)', out)
        self.assertIn(BACK + ' in prose stays', out)

    def test_an_explanation_that_repeats_the_name_is_left_out(self):
        # `Emner` (topics) explains a Danish name, but became `Topics` (topics) in English.
        topics = DA['phrases']['nav_topics']
        self.assertEqual(self.da_en.text('The section `%s` (topics) and `%s` (on sources).' % (topics, topics)), 'The section `Topics` and `Topics` (on sources).')
        # a gloss that only repeats the rendered name in other words goes too; an explanation stays.
        r = self.da_en
        H = DA['headings']
        self.assertEqual(r.text('under `## %s` (done) and `## %s` (next night)' % (H['night_done'], H['next_night'])), 'under `## Done` and `## Next night`')
        self.assertEqual(r.text('The item (`%s`, reopened) and `%s` (without text).' % (DA['values']['register_status']['reopened'], DA['terms']['no text'])),
                         'The item (`reopened`) and `no text`.')
        self.assertEqual(r.text('`## %s` (creating the section if it is missing)' % BACK), '`## Counterpoint` (creating the section if it is missing)')
        self.assertEqual(r.text('`%s` (section 9) and `%s/` (`x.txt`)' % (DA['values']['domain']['career'], DA['terms']['.local'])),
                         '`career` (section 9) and `.local/` (`x.txt`)')

    def test_paths_in_a_description(self):
        word = HISTORY.strip('/').split('/')[-1]  # the folder's name, also an ordinary word in prose
        text = '---\nname: x\ndescription: Move it from %s to %s without %s in prose.\n---\n' % (SOURCES, HISTORY, word)
        self.assertEqual(self.da_en.text(text),
                         '---\nname: x\ndescription: Move it from 10-Sources to .archive/history/ without %s in prose.\n---\n' % word)

    def test_spaces_in_a_markdown_link_are_encoded(self):
        self.assertEqual(self.da_en.text('[%s](03-Bank/%s.md)' % (DECISIONS, DECISIONS)),
                         '[System decisions](03-Bank/System%20decisions.md)')

    def test_keys_are_never_rendered(self):
        # `opinion` is a type key and also the English name of a kind; an English source must keep the type key.
        en_da = r.Renderer(ROOT, 'en', 'da')
        self.assertEqual(en_da.text('Object types: `opinion`, `topic`.'), 'Object types: `opinion`, `topic`.')
        self.assertIn('`%s/`' % SOURCES, en_da.text('Put it in `10-Sources/`.'))
        self.assertEqual(en_da.text('---\nmethod: generated\n---\n`generated`'), '---\nmethod: %s\n---\n`generated`' % DA['values']['method']['generated'])

    def test_the_banks_system_text_renders_completely_and_once(self):
        da, en = bank_schema.locale(ROOT, 'da'), bank_schema.locale(ROOT, 'en')
        names = {v for s in r.FLAT for k, v in da[s].items() if isinstance(v, str) and v != en[s].get(k)}
        names |= {v for s in r.NESTED for g, d in da[s].items() for k, v in d.items() if v != en[s][g][k]}
        self.assertEqual(sorted(names - set(self.da_en.map)), [], 'Danish names the renderer cannot map')
        rx = re.compile(r'(?<![\w-])(%s)(?![\w-])' % '|'.join(map(re.escape, sorted(names, key=len, reverse=True))))
        for p in r.system_files(ROOT):
            self.assertNotEqual(p.parent.name, bank_schema.BANK, p)  # the bank's own pages are never rendered
            out = self.da_en.text(p.read_text(encoding='utf-8'))
            plain = re.sub(r'``[^`\n]+``', '', re.sub(r'(?ms)^```[^\n]*\bfixed\b.*?^```', '', out))  # fixed values are not rendered
            left = [m[1] for span in re.findall(r'`([^`\n]+)`', plain) for m in rx.finditer(span)]
            self.assertEqual(left, [], p.name)
            self.assertEqual(self.da_en.text(out), out, p.name + ' renders twice differently')


if __name__ == '__main__':
    unittest.main()
