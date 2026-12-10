#!/usr/bin/env python3
"""Run the whole test suite before a commit that changes a script.

Each `.scripts/test_*.py` runs on its own in the bank's validate environment (it has pypdf, pypdfium2 and the Docling
packages), so a test that needs PDF packages does not fail for environment reasons.

The suite proves the same in every bank: it pins the locale to English (BANK_TEST_LOCALE=en) and uses English fixtures
and examples, test banks get the type registry with fixed test domains from testbank.py, and tests on this bank's own
content find it with the bank's own names (testbank.own_locale) and skip when it is missing. Before
the environments are built (a new bank), the tests run with this Python and the tests that need PDF packages skip.
Run single test files through this script in a bank whose language is not English.

  python3 .scripts/run_tests.py            # all unit tests
  python3 .scripts/run_tests.py traces statements  # only tests whose name contains one of the words

Exit code 1 if one test fails. Do not commit a script change with a red test.
"""
import os, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_env():
    """The environment for a test, without the variables that tie git to one repository. In a hook,
    GIT_INDEX_FILE can name the commit's own temporary index, and a test that runs `git add` in its own folder would
    overwrite it. Git itself lists the variables; GIT_INDEX_FILE, GIT_DIR and GIT_WORK_TREE are always removed."""
    r = subprocess.run(['git', 'rev-parse', '--local-env-vars'], capture_output=True, text=True, encoding='utf-8')
    drop = {'GIT_INDEX_FILE', 'GIT_DIR', 'GIT_WORK_TREE'} | set(r.stdout.split() if r.returncode == 0 else [])
    return dict({k: v for k, v in os.environ.items() if k not in drop}, BANK_TEST_LOCALE='en')


def main():
    if {'-h', '--help'} & set(sys.argv[1:]):
        print(__doc__.strip())
        return
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    tests = sorted((ROOT / '.scripts').glob('test_*.py'))
    if args:
        tests = [t for t in tests if any(a in t.stem for a in args)]
    failed_tests = []
    sys.path.insert(0, str(ROOT / '.scripts'))
    import local_env
    has_environment = local_env.interpreter(local_env.env_for('validate', ROOT)[1]).exists()
    if not has_environment:  # a new bank before the owner has allowed the environments to be built
        print('The validate environment is not built; the tests run with this Python, and tests that need PDF packages are skipped.')
    env = test_env()
    for t in tests:
        start = time.time()
        cmd = [str(ROOT / '.scripts/local_env.py'), '--run', 'validate', '--'] if has_environment else []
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
