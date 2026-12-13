#!/usr/bin/env python3
"""Tests of explain_errors.py: an uncaught error gives an explanation with the traceback right below. Writes only in temporary folders."""
import ast, os, subprocess, sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
import explain_errors

THIRD_PARTY = set(explain_errors.PACKAGES) | {'yaml'}


def run(body, env=None):
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / 'step.py'
        f.write_text('import sys\nsys.path.insert(0, %r)\nimport explain_errors\n%s\n' % (str(HERE), body), encoding='utf-8')
        e = dict(os.environ); e.pop('BANK_TRACEBACK', None); e.update(env or {})
        return subprocess.run([sys.executable, str(f)], capture_output=True, text=True, encoding='utf-8', env=e)


class ExplainErrors(unittest.TestCase):
    def test_an_error_is_explained_and_the_traceback_is_shown_below(self):
        r = run("raise ValueError('the title must not contain :')")
        self.assertEqual(r.returncode, 1)
        # The explanation comes first, the whole traceback after it: nothing is hidden or saved elsewhere.
        self.assertLess(r.stderr.index('could not run'), r.stderr.index('Traceback (most recent call last)'))
        self.assertIn("ValueError: the title must not contain :", r.stderr.split('Traceback')[1])
        self.assertNotIn('bank-error-', r.stderr)
        self.assertIn('step.py could not run', r.stderr)
        self.assertIn('Cause: ValueError: the title must not contain :', r.stderr)
        self.assertIn('Where: step.py, line 4', r.stderr)
        self.assertIn('not something the owner did wrong', r.stderr)

    def test_a_missing_package_names_the_python_and_the_remedy(self):
        r = run('import yaml_that_is_not_there')
        self.assertIn('the Python package `yaml_that_is_not_there` is missing', r.stderr)
        self.assertIn(sys.executable, r.stderr)
        self.assertIn('ModuleNotFoundError', r.stderr.split('Traceback')[1])
        lines = explain_errors.explanation(ModuleNotFoundError, ModuleNotFoundError("No module named 'yaml'", name='yaml'), None, 'x.py')
        self.assertTrue(any(explain_errors.YAML_MISSING in l for l in lines))
        lines = explain_errors.explanation(ModuleNotFoundError, ModuleNotFoundError('x', name='pikepdf'), None, 'x.py')
        self.assertTrue(any('--add pdf-light' in l for l in lines))

    def test_a_certificate_error_is_a_fault_of_the_machine_with_the_owners_step(self):
        import urllib.error
        error = urllib.error.URLError('[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get local issuer certificate')
        text = '\n'.join(explain_errors.explanation(type(error), error, None, script='fetch_webpage.py'))
        self.assertIn('could not check the certificate', text)
        self.assertIn('Install Certificates.command', text)
        self.assertIn('Never turn the certificate check off', text)

    def test_only_the_package_program_installs(self):
        """No script but local_env.py runs or recommends an installer (rule 14)."""
        import re
        from pathlib import Path
        here = Path(__file__).resolve().parent
        found = [p.name for p in sorted(here.glob('*.py'))
                 if p.name != 'local_env.py' and not p.name.startswith('test_')
                 and re.search(r"pip install|'pip'|-m pip|uv pip|brew install|apt install|apt-get", p.read_text(encoding='utf-8'))]
        self.assertEqual(found, [])

    def test_other_exits_are_untouched(self):
        r = run("raise SystemExit('a message the script wrote itself')")
        self.assertEqual((r.returncode, r.stderr.strip()), (1, 'a message the script wrote itself'))
        r = run("print('ok')")
        self.assertEqual((r.returncode, r.stdout.strip(), r.stderr), (0, 'ok', ''))

    def test_every_script_explains_before_it_needs_a_package(self):
        """No script imports a package from outside before explain_errors is in place, directly or through a module of the bank."""
        local = {p.stem for p in HERE.glob('*.py')}
        reaches = {}

        def first_imports(name):
            out = []
            for node in ast.parse((HERE / (name + '.py')).read_text(encoding='utf-8')).body:
                if isinstance(node, ast.Import):
                    out += [a.name.split('.')[0] for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    out.append(node.module.split('.')[0])
            return out

        def ok(name, seen=()):
            """True if importing the module installs the explanation before any outside package is imported."""
            if name in reaches:
                return reaches[name]
            result = None
            for m in first_imports(name):
                if m == 'explain_errors':
                    result = True
                elif m in THIRD_PARTY:
                    result = False
                elif m in local and m not in seen and ok(m, seen + (name,)) is not None:
                    result = reaches[m]
                if result is not None:
                    break
            reaches[name] = result
            return result

        bad = sorted(n for n in local if not n.startswith('test_') and n != 'explain_errors' and ok(n) is False)
        self.assertEqual(bad, [])


if __name__ == '__main__':
    unittest.main()
