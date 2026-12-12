#!/usr/bin/env python3
"""The test gate before script commits exists and is active."""
import os, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / '00-System/hooks' / 'pre-commit'


def git(*args, cwd=ROOT):
    return subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True, encoding='utf-8')


def check_commit_with_paths():
    """`git commit -- <files>` gives the hook a temporary index. A test that runs git in its own folder must
    not write to it, or the commit gets the wrong content. This makes a real commit through the hook and the runner."""
    with tempfile.TemporaryDirectory() as d:
        repo = Path(d, 'repo')
        (repo / '00-System/scripts').mkdir(parents=True)
        (repo / '00-System/hooks').mkdir()
        shutil.copy(HOOK, repo / '00-System/hooks/pre-commit')
        shutil.copy(ROOT / '00-System/scripts/run_tests.py', repo / '00-System/scripts/run_tests.py')
        (repo / '00-System/scripts/local_env.py').write_text(
            'from pathlib import Path\n'
            'def env_for(role, root): return None, None\n'
            'def interpreter(env): return Path(__file__).parent / "no-such-python"\n', encoding='utf-8')
        (repo / '00-System/scripts/test_writes.py').write_text(
            'import subprocess, tempfile\nfrom pathlib import Path\n'
            'with tempfile.TemporaryDirectory() as d:\n'
            '    Path(d, "stray.md").write_text("x")\n'
            '    for a in (["init", "-q"], ["add", "-A"]):\n'
            '        subprocess.run(["git", *a], cwd=d, check=True)\n', encoding='utf-8')
        (repo / '00-System/scripts/x.py').write_text('a = 1\n', encoding='utf-8')
        (repo / 'note.md').write_text('x\n', encoding='utf-8')
        env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}

        def run(*args):
            r = subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', *args], cwd=repo, capture_output=True, text=True, encoding='utf-8', env=env)
            assert r.returncode == 0, (args, r.stdout + r.stderr)
            return r

        run('init', '-q')
        run('add', '-A')
        run('commit', '-q', '-m', 'start')
        before = run('ls-tree', '-r', '--name-only', 'HEAD').stdout
        run('config', 'core.hooksPath', '00-System/hooks')
        (repo / '00-System/scripts/x.py').write_text('a = 2\n', encoding='utf-8')
        r = run('commit', '-m', 'change', '--', '00-System/scripts/x.py')
        assert '1 tests, 0 failed' in r.stderr, r.stderr
        assert run('ls-tree', '-r', '--name-only', 'HEAD').stdout == before, 'the commit got the wrong files'
        assert run('show', '--format=', '--name-only', 'HEAD').stdout.split() == ['00-System/scripts/x.py']
        assert run('status', '--porcelain', '--untracked-files=no').stdout == ''


def check_first_commit_after_setup():
    """the bank's first commit after setup, with the scripts as setup wrote them, gets the short check and says
    that the suite was not run; a script changed by hand, or any later commit, gets the whole suite."""
    import hashlib, json
    sys.path.insert(0, str(ROOT / '00-System/scripts'))
    import run_tests
    with tempfile.TemporaryDirectory() as d:
        repo = Path(d, 'repo')
        (repo / '00-System/scripts').mkdir(parents=True)
        (repo / '00-System/scripts/x.py').write_text('a = 1\n', encoding='utf-8')
        (repo / '00-System/scripts/bank_schema.py').write_text('print("{}")\n', encoding='utf-8')
        env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}

        def run(*args):
            r = subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', *args], cwd=repo, capture_output=True, text=True, encoding='utf-8', env=env)
            assert r.returncode == 0, (args, r.stdout + r.stderr)
            return r

        def installed():
            sums = {p.relative_to(repo).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in (repo / '00-System/scripts').glob('*.py')}
            (repo / '00-System/export.json').write_text(json.dumps({'installed': sums}), encoding='utf-8')

        run('init', '-q')
        run('add', '-A')
        run('commit', '-q', '-m', 'the brain as cloned')
        # Setup renders a script, records the checksums and writes the settings.
        (repo / '00-System/scripts/x.py').write_text('a = 1  # rendered\n', encoding='utf-8')
        installed()
        run('add', '-A')
        assert run_tests.setup_scripts(repo) is None, 'without the settings file it is not the first commit after setup'
        (repo / '03-Bank').mkdir()
        (repo / '03-Bank/bank.json').write_text('{}', encoding='utf-8')
        run('add', '-A')
        scripts = run_tests.setup_scripts(repo)
        assert scripts is not None and sorted(scripts) == ['00-System/scripts/x.py'], scripts
        assert run_tests.short_check(scripts, repo) == []
        assert 'does not compile' in run_tests.short_check({'00-System/scripts/x.py': b'a = (\n'}, repo)[0]
        # A script changed after setup: the whole suite.
        (repo / '00-System/scripts/x.py').write_text('a = 2\n', encoding='utf-8')
        run('add', '-A')
        assert run_tests.setup_scripts(repo) is None, 'a script changed by hand must run the suite'
        # A new script setup did not write, and a deleted one: the whole suite.
        (repo / '00-System/scripts/x.py').write_text('a = 1  # rendered\n', encoding='utf-8')
        (repo / '00-System/scripts/new.py').write_text('b = 1\n', encoding='utf-8')
        run('add', '-A')
        assert run_tests.setup_scripts(repo) is None
        (repo / '00-System/scripts/new.py').unlink()
        (repo / '00-System/scripts/x.py').unlink()
        run('add', '-A')
        assert run_tests.setup_scripts(repo) is None
        # Once the settings file is committed, every commit that changes a script runs the suite.
        (repo / '00-System/scripts/x.py').write_text('a = 1  # rendered\n', encoding='utf-8')
        run('add', '-A')
        run('commit', '-q', '-m', 'set up')
        (repo / '00-System/scripts/x.py').write_text('a = 1  # rendered again\n', encoding='utf-8')
        installed()
        run('add', '-A')
        assert run_tests.setup_scripts(repo) is None


def main():
    assert HOOK.is_file(), '00-System/hooks/pre-commit is missing'
    assert os.access(HOOK, os.X_OK), '00-System/hooks/pre-commit is not executable'
    note_path_value = git('config', 'core.hooksPath').stdout.strip()
    assert note_path_value == '00-System/hooks', 'the test gate is not active; run: git config core.hooksPath 00-System/hooks'
    # The hook skips the test suite when the commit does not touch 00-System/scripts/.
    with tempfile.TemporaryDirectory() as d:
        git('init', '-q', cwd=d)
        Path(d, 'note.md').write_text('x\n', encoding='utf-8')
        git('add', 'note.md', cwd=d)
        r = subprocess.run(['sh', str(HOOK)], cwd=d, capture_output=True, text=True, encoding='utf-8')
        assert r.returncode == 0 and 'running the test suite' not in r.stderr, r.stderr
        # and it reacts when 00-System/scripts/ is included (here without run_tests.py, so it must fail).
        Path(d, '00-System/scripts').mkdir(parents=True)
        Path(d, '00-System/scripts', 'x.py').write_text('pass\n', encoding='utf-8')
        git('add', '00-System/scripts/x.py', cwd=d)
        r = subprocess.run(['sh', str(HOOK)], cwd=d, capture_output=True, text=True, encoding='utf-8')
        assert r.returncode != 0 and 'running the test suite' in r.stderr, r.stderr
    check_commit_with_paths()
    check_first_commit_after_setup()
    print('OK')


if __name__ == '__main__':
    main()
