#!/usr/bin/env python3
"""Skill contracts: the section exists, the kind is valid, Uses names only existing skills, and the calls form no loop."""
import json, tempfile, unittest
from pathlib import Path
from validate import validate_skill_contracts, validate_standards, skill_warnings
from bank_schema import term

GOOD = """---
name: {n}
description: x
---
# {n}

Introduction.

## Contract

| | |
| --- | --- |
| Kind | {kind} |
| Takes | a |
| Delivers | b |
| Object types | c |
| Uses | {uses} |
| Needs the owner's yes | no |
| Runs without the owner | yes |

## 1. Step

Record gaps with `log-improvement`.
"""


class SkillContractTests(unittest.TestCase):
    def make(self, skills):
        td = tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup)
        root = Path(td.name)
        for n, text in skills.items():
            (root / '.claude/skills' / n).mkdir(parents=True)
            (root / '.claude/skills' / n / 'SKILL.md').write_text(text, encoding='utf-8')
        return root

    def test_valid_contracts(self):
        root = self.make({'a': GOOD.format(n='a', kind='block', uses='–'),
                          'b': GOOD.format(n='b', kind='recipe', uses='`a`')})
        self.assertEqual(validate_skill_contracts(root), [])

    def test_missing_unknown_and_bad_kind(self):
        root = self.make({'a': '# a\n\n## 1. Step\n',
                          'b': GOOD.format(n='b', kind='something', uses='`does-not-exist`')})
        errors = validate_skill_contracts(root)
        self.assertTrue(any('a: missing ## Contract' in e for e in errors))
        self.assertTrue(any('Kind must be' in e for e in errors))
        self.assertTrue(any('unknown skill does-not-exist' in e for e in errors))

    def test_all_skills_must_use_log_improvement(self):
        root = self.make({'log-improvement': GOOD.format(n='log-improvement', kind='block', uses='–'),
                          'a': GOOD.format(n='a', kind='block', uses='`log-improvement`'),
                          'b': GOOD.format(n='b', kind='recipe', uses='`a`')})
        errors = validate_skill_contracts(root)
        self.assertEqual(errors, ['skill b: Uses must name `log-improvement`'])

    def test_mentioned_script_must_exist(self):
        # a reference to a script that does not exist is an error.
        root = self.make({'a': GOOD.format(n='a', kind='block', uses='–') + 'Run `python3 00-System/scripts/exists.py` and `00-System/scripts/missing.py`.\n'})
        (root / '00-System/scripts').mkdir(parents=True); (root / '00-System/scripts/exists.py').write_text('', encoding='utf-8')
        self.assertEqual(validate_skill_contracts(root), ['skill a: names 00-System/scripts/missing.py, which does not exist'])

    def test_text_must_say_that_gaps_are_recorded(self):
        nf = GOOD.format(n='log-improvement', kind='block', uses='–')
        ok = GOOD.format(n='a', kind='block', uses='`log-improvement`')
        a = ok.replace('Record gaps with `log-improvement`.', 'The end.')
        self.assertTrue(any('after the contract' in e for e in validate_skill_contracts(self.make({'log-improvement': nf, 'a': a}))))
        self.assertEqual(validate_skill_contracts(self.make({'log-improvement': nf, 'a': ok})), [])

    def test_without_owner_uses_skill_that_requires_owner(self):
        no = GOOD.format(n='b', kind='block', uses='–').replace('| Runs without the owner | yes |', '| Runs without the owner | no |')
        root = self.make({'a': GOOD.format(n='a', kind='recipe', uses='`b`; afterwards `c`'), 'b': no,
                          'c': no.replace('name: b', 'name: c')})
        self.assertEqual(skill_warnings(root), ['skill a runs without the owner, but uses b, which does not'])
        # a call settled as 'only with the owner' gives no warning
        root = self.make({'a': GOOD.format(n='a', kind='recipe', uses='`b` (only with the owner)'), 'b': no})
        self.assertEqual(skill_warnings(root), []); self.assertEqual(validate_skill_contracts(root), [])

    def test_header_must_be_strict_yaml(self):
        # a colon in an unquoted description is invalid YAML for strict readers.
        bad = GOOD.format(n='a', kind='block', uses='–').replace('description: x', 'description: Use (text layer: the text layer) here')
        wrong_name = GOOD.format(n='b', kind='block', uses='–').replace('name: b', 'name: c')
        root = self.make({'a': bad, 'b': wrong_name})
        self.assertEqual(validate_skill_contracts(root),
                         ['skill a: the header must be valid YAML with name (a) and description',
                          'skill b: the header must be valid YAML with name (b) and description'])

    def test_loops_are_reported_once(self):
        root = self.make({'a': GOOD.format(n='a', kind='block', uses='`b`'),
                          'b': GOOD.format(n='b', kind='block', uses='`c`'),
                          'c': GOOD.format(n='c', kind='recipe', uses='`a`, `d`'),
                          'd': GOOD.format(n='d', kind='block', uses='`d`')})
        self.assertEqual(validate_skill_contracts(root),
                         ['skill loop: a → b → c → a', 'skill loop: d → d'])

    def test_handover_after_semicolon_is_not_a_call(self):
        root = self.make({'a': GOOD.format(n='a', kind='block', uses='`b`'),
                          'b': GOOD.format(n='b', kind='recipe', uses='–; afterwards `a`')})
        self.assertEqual(validate_skill_contracts(root), [])

    def test_handover_must_still_name_existing_skill(self):
        root = self.make({'a': GOOD.format(n='a', kind='block', uses='–; afterwards `x`')})
        self.assertEqual(validate_skill_contracts(root), ['skill a: Uses names unknown skill x'])

    def test_uses_names_every_skill_the_text_names(self):
        # a skill named in the text, in backticks or as a link, must be in Uses, as a call or after the semicolon.
        nf = GOOD.format(n='log-improvement', kind='block', uses='–')
        b = GOOD.format(n='b', kind='block', uses='`log-improvement`')
        text = GOOD.format(n='a', kind='recipe', uses='`log-improvement`') + 'Use `b` and see [c](../c/SKILL.md). `unknown-word` is not a skill.\n'
        root = self.make({'log-improvement': nf, 'b': b, 'c': b.replace('name: b', 'name: c'), 'a': text})
        self.assertEqual(validate_skill_contracts(root), [
            'skill a: the text names `b`, which is not in Uses (a call before the semicolon; a hand-over, caller or neighbour after it)',
            'skill a: the text names `c`, which is not in Uses (a call before the semicolon; a hand-over, caller or neighbour after it)'])
        root = self.make({'log-improvement': nf, 'b': b, 'c': b.replace('name: b', 'name: c'),
                          'a': text.replace('| Uses | `log-improvement` |', '| Uses | `b`, `log-improvement`; afterwards `c` |')})
        self.assertEqual(validate_skill_contracts(root), [])
        # the other rows of the contract table are not read: an object type may share its name with a skill
        typed = b.replace('| Object types | c |', '| Object types | `c` |')
        self.assertEqual(validate_skill_contracts(self.make({'log-improvement': nf, 'b': typed, 'c': b.replace('name: b', 'name: c')})), [])

    def test_standards_must_name_existing_skills(self):
        # a renamed skill must not leave its old name in the curation standards.
        root = self.make({'a': GOOD.format(n='a', kind='block', uses='–')})
        self.assertEqual(validate_standards(root), [])  # a new bank has no standards file
        path = root / term('03-Bank/curation/standards.json')
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({'standards': [{'id': 's1', 'skill': 'a'}, {'id': 's2', 'skill': 'old'}]}), encoding='utf-8')
        self.assertEqual(validate_standards(root), [path.name + ': standard s2 names unknown skill old'])
        for broken in ('{', '[]', json.dumps({'standards': [{'id': 's1'}]})):
            path.write_text(broken, encoding='utf-8')
            self.assertEqual(len(validate_standards(root)), 1, broken)


if __name__ == '__main__':
    unittest.main()
