#!/usr/bin/env python3
"""No script defines the same function or class twice at the top level.

A script whose content had been written twice into its own file passed every test: the second copy's functions
silently replaced the first copy's, so a fix in the first copy did not work. This test reads every `00-System/scripts/*.py`
with `ast` and fails with the file, the name and both line numbers.

Only definitions directly in the module's body count. A name defined once in each branch of an `if`/`else` or a
`try`/`except` is a deliberate choice between two variants and is not reported.

  python3 00-System/scripts/test_duplicate_definitions.py

Standard library only.
"""
import ast
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def duplicate_definitions(source, name='<script>'):
    """[(name, first line, second line)] for each function or class defined more than once directly in the module's
    body. A third definition is reported against the first as well."""
    first, found = {}, []
    for node in ast.parse(source, filename=name).body:
        if isinstance(node, DEFINITIONS):
            if node.name in first:
                found.append((node.name, first[node.name], node.lineno))
            else:
                first[node.name] = node.lineno
    return found


class DuplicateDefinitions(unittest.TestCase):
    def test_finds_a_function_defined_twice(self):
        source = 'def a():\n    return 1\n\n\ndef b():\n    return 2\n\n\ndef a():\n    return 3\n'
        self.assertEqual(duplicate_definitions(source), [('a', 1, 9)])

    def test_finds_a_class_and_a_function_with_the_same_name(self):
        self.assertEqual(duplicate_definitions('class A:\n    pass\n\n\ndef A():\n    pass\n'), [('A', 1, 5)])

    def test_a_whole_file_written_twice_reports_every_definition(self):
        once = 'def a():\n    return 1\n\n\ndef b():\n    return 2\n'
        self.assertEqual([n for n, _, _ in duplicate_definitions(once + '\n\n' + once)], ['a', 'b'])

    def test_branches_and_methods_are_not_reported(self):
        source = ('try:\n    import x\n    def a():\n        return 1\nexcept ImportError:\n    def a():\n        return 2\n'
                  'if True:\n    def b():\n        pass\nelse:\n    def b():\n        pass\n'
                  'class A:\n    def m(self):\n        pass\nclass B:\n    def m(self):\n        pass\n'
                  'def c():\n    def inner():\n        pass\ndef d():\n    def inner():\n        pass\n')
        self.assertEqual(duplicate_definitions(source), [])

    def test_no_script_defines_a_name_twice(self):
        found = []
        for path in sorted(SCRIPTS.glob('*.py')):
            for name, a, b in duplicate_definitions(path.read_text(encoding='utf-8'), path.name):
                found.append('%s: %s is defined at line %d and again at line %d' % (path.name, name, a, b))
        self.assertEqual(found, [], 'A script defines the same top-level name twice; the later definition replaces '
                                    'the earlier one:\n' + '\n'.join(found))


if __name__ == '__main__':
    unittest.main()
