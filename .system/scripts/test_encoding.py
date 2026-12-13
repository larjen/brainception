"""The bank reads and writes UTF-8 on a machine whose own character set is another, as on Windows."""
import ast, os, subprocess, sys, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNNERS = ('run', 'check_output', 'check_call', 'call', 'Popen')


def other_character_set():
    """An environment where Python's own character set is not UTF-8, or None when this machine cannot give one."""
    env = dict(os.environ, LC_ALL='en_US.ISO8859-1', LANG='en_US.ISO8859-1', PYTHONCOERCECLOCALE='0')
    env.pop('PYTHONIOENCODING', None)
    env.pop('PYTHONUTF8', None)  # unset, as on a machine nobody has prepared
    try:
        found = subprocess.run([sys.executable, '-c', 'import locale, sys; print(locale.getpreferredencoding(False)); print(sys.stdout.encoding)'],
                               capture_output=True, env=env, timeout=60).stdout.decode('ascii', 'replace').lower().split()
    except (OSError, subprocess.SubprocessError):
        return None
    return env if found and not any(name.replace('-', '') == 'utf8' for name in found) else None


class Encoding(unittest.TestCase):
    def test_every_call_of_another_program_names_its_encoding(self):
        missing = []
        for path in sorted(HERE.glob('*.py')):
            for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in RUNNERS
                        and getattr(node.func.value, 'id', '') == 'subprocess'):
                    names = {k.arg for k in node.keywords}
                    if names & {'text', 'universal_newlines'} and 'encoding' not in names:
                        missing.append('%s:%d' % (path.name, node.lineno))
        self.assertEqual(missing, [], "give these calls encoding='utf-8'; without it the machine's own character set is used")

    def test_scripts_write_utf8_when_the_machine_does_not(self):
        env = other_character_set()
        if env is None:
            self.skipTest('this machine gives Python no other character set than UTF-8 to try with')
        for script in ('traces.py', 'navigation.py', 'improvement_register.py', 'setup_bank.py', 'local_env.py'):
            done = subprocess.run([sys.executable, str(HERE / script), '--help'], capture_output=True, env=env, timeout=120)
            self.assertEqual(done.returncode, 0, script + ': ' + done.stderr.decode('utf-8', 'replace')[-400:])
            done.stdout.decode('utf-8')  # raises when the help text was not written as UTF-8
        self.assertIn('\u2192'.encode('utf-8'), subprocess.run([sys.executable, str(HERE / 'traces.py'), '--help'], capture_output=True, env=env).stdout)

    def test_a_script_started_by_a_script_also_writes_utf8(self):
        env = other_character_set()
        if env is None:
            self.skipTest('this machine gives Python no other character set than UTF-8 to try with')
        code = ("import sys; sys.path.insert(0, %r); import explain_errors, subprocess; "
                "print(subprocess.run([sys.executable, '-c', 'print(chr(0x2192) + chr(0xe6))'], capture_output=True, text=True, encoding='utf-8').stdout)" % str(HERE))
        done = subprocess.run([sys.executable, '-c', code], capture_output=True, env=env, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', 'replace')[-400:])
        self.assertEqual(done.stdout.decode('utf-8').strip(), '\u2192\u00e6')


if __name__ == '__main__':
    unittest.main()
