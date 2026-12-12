#!/usr/bin/env python3
"""Run the whole test suite before a commit that changes a script.

Each `00-System/scripts/test_*.py` runs on its own in the bank's validate environment (it has pypdf, pypdfium2 and the Docling
packages), so a test that needs PDF packages does not fail for environment reasons.

The suite proves the same in every bank: it pins the locale to English (BANK_TEST_LOCALE=en) and uses English fixtures
and examples, test banks get the type registry with fixed test domains from testbank.py, and tests on this bank's own
content find it with the bank's own names (testbank.own_locale) and skip when it is missing. Before
the environments are built (a new bank), the tests run with this Python and the tests that need PDF packages skip.
Run single test files through this script in a bank whose language is not English.

  python3 00-System/scripts/run_tests.py            # all unit tests
  python3 00-System/scripts/run_tests.py traces statements  # only tests whose name contains one of the words
  python3 00-System/scripts/run_tests.py --commit   # what the hook runs: the whole suite, or the short check below

The bank's first commit after setup gets a short check instead of the suite: when the commit adds the bank's
settings file and every staged script is byte for byte what setup wrote (the checksums setup recorded in
00-System/export.json), each staged script is compiled and the schema is checked, and the message says that the suite
was not run and how to run it. Any other commit that changes a script, also a first commit with a script changed by
hand, runs the whole suite.
Why: setup changes only names in the scripts' comments and docstrings, the suite ran on those scripts before they were
published, and a new owner should not wait many minutes for the first commit.

Exit code 1 if one test fails. Do not commit a script change with a red test.
"""
import hashlib, json, os, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_env():
    """The environment for a test, without the variables that tie git to one repository. In a hook,
    GIT_INDEX_FILE can name the commit's own temporary index, and a test that runs `git add` in its own folder would
    overwrite it. Git itself lists the variables; GIT_INDEX_FILE, GIT_DIR and GIT_WORK_TREE are always removed."""
    r = subprocess.run(['git', 'rev-parse', '--local-env-vars'], capture_output=True, text=True, encoding='utf-8')
    drop = {'GIT_INDEX_FILE', 'GIT_DIR', 'GIT_WORK_TREE'} | set(r.stdout.split() if r.returncode == 0 else [])
    return dict({k: v for k, v in os.environ.items() if k not in drop}, BANK_TEST_LOCALE='en')


SETTINGS = '03-Bank/bank.json'  # written by setup, never part of the brain
EXPORT = '00-System/export.json'  # setup records the checksum of every system file as installed


def setup_scripts(root=ROOT):
    """The staged scripts as {path: bytes} when the commit being made is the bank's first one after setup and every
    staged file under 00-System/scripts/ is exactly what setup wrote; else None, and the whole suite runs."""
    def git(*args):
        return subprocess.run(['git', '-C', str(root), *args], capture_output=True)
    names = lambda r: [n for n in r.stdout.decode('utf-8').split('\0') if n]
    staged = git('diff', '--cached', '--name-only', '-z', '--diff-filter=ACMRD')
    added = git('diff', '--cached', '--name-only', '-z', '--diff-filter=A')
    if staged.returncode or added.returncode or SETTINGS not in names(added):
        return None
    try:
        installed = json.loads((Path(root) / EXPORT).read_text(encoding='utf-8'))['installed']
    except (OSError, ValueError, KeyError, TypeError):
        return None
    scripts = {}
    for rel in names(staged):
        if rel.startswith('00-System/scripts/'):
            blob = git('show', ':' + rel)  # the file as staged; a deleted one has none
            if blob.returncode or not isinstance(installed, dict) or hashlib.sha256(blob.stdout).hexdigest() != installed.get(rel):
                return None
            scripts[rel] = blob.stdout
    return scripts


def short_check(scripts, root=ROOT):
    """The check for the bank's first commit after setup: every staged script compiles, and the schema holds. Returns
    the failures; the caller says what was left out."""
    failures = []
    for rel, data in sorted(scripts.items()):
        if rel.endswith('.py'):
            try:
                compile(data.decode('utf-8'), rel, 'exec')
            except (SyntaxError, ValueError) as e:
                failures.append('%s does not compile: %s' % (rel, e))
    r = subprocess.run([sys.executable, str(Path(root) / '00-System/scripts/bank_schema.py'), '--check'], cwd=root,
                       capture_output=True, text=True, encoding='utf-8', env=bank_env())
    if r.returncode:
        failures.append('bank_schema.py --check failed:\n' + (r.stdout + r.stderr).strip())
    return failures


def bank_env():
    """The environment for a check of the bank itself: without git's repository variables and without the test locale."""
    return {k: v for k, v in test_env().items() if k != 'BANK_TEST_LOCALE'}


def main():
    if {'-h', '--help'} & set(sys.argv[1:]):
        print(__doc__.strip())
        return
    if '--commit' in sys.argv[1:]:
        scripts = setup_scripts()
        if scripts is not None:
            failures = short_check(scripts)
            for f in failures:
                print(f)
            print('The bank\'s first commit after setup: the %d staged scripts are as setup wrote them, so a short check ran '
                  '(each script compiles, and the schema is checked): %s.\nThe whole test suite was NOT run. Run it with: '
                  'python3 00-System/scripts/run_tests.py' % (len(scripts), '%d failed' % len(failures) if failures else 'passed'))
            sys.exit(1 if failures else 0)
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    tests = sorted((ROOT / '00-System/scripts').glob('test_*.py'))
    if args:
        tests = [t for t in tests if any(a in t.stem for a in args)]
    failed_tests = []
    sys.path.insert(0, str(ROOT / '00-System/scripts'))
    import local_env
    has_environment = local_env.interpreter(local_env.env_for('validate', ROOT)[1]).exists()
    if not has_environment:  # a new bank before the owner has allowed the environments to be built
        print('The validate environment is not built; the tests run with this Python, and tests that need PDF packages are skipped.')
    env = test_env()
    for t in tests:
        start = time.time()
        cmd = [str(ROOT / '00-System/scripts/local_env.py'), '--run', 'validate', '--'] if has_environment else []
        r = subprocess.run([sys.executable, *cmd, str(t.relative_to(ROOT))],
                           cwd=ROOT, capture_output=True, text=True, encoding='utf-8', env=env)
        output_lines = (r.stdout + r.stderr).strip().splitlines()
        status = 'OK' if r.returncode == 0 else 'FAIL'
        print('%-4s %-38s %5.1fs  %s' % (status, t.name, time.time() - start, output_lines[-1] if output_lines else ''))
        if r.returncode:
            failed_tests.append((t.name, '\n'.join(output_lines[-25:])))
    for name_text, excerpt_text in failed_tests:
        print('\n=== %s ===\n%s' % (name_text, excerpt_text))
    print('\n%d tests, %d failed' % (len(tests), len(failed_tests)))
    sys.exit(1 if failed_tests else 0)


if __name__ == '__main__':
    main()
