"""Git as an option: one place that says whether Git is installed and whether the bank is a Git repository,
and runs Git commands without failing when Git is missing.

A bank works without Git. With Git it also has history: a deleted file can be fetched back, a check can be scoped
to what changed since the last commit, and the nightly maintenance can be reviewed commit by commit. Scripts ask
here and fall back when the answer is no: a full check instead of a scoped one, a plain move instead of `git mv`,
a move to the trash folder instead of a deletion.

  python3 00-System/scripts/vcs.py     # {"git_installed": ..., "repository": ...} for the bank
  python3 00-System/scripts/vcs.py --stage-setup   # after setup_bank.py: stage every file setup wrote, changed or moved, by name

--stage-setup is for the bank's first commit only. Setup writes new files, and in a bank cloned from the brain's
repository it also changes the system files it renders in the bank's language and moves the template set, so those
files are changed or gone in a repository that already tracks them. All of them belong in the first commit. The
command refuses once the bank's settings file is committed: after that, files are staged one by one by the task
that changed them.
"""
import explain_errors  # an error is explained in plain words above the traceback
import argparse
import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def installed():
    """True when the git command exists on this machine."""
    return shutil.which('git') is not None


def run(root, *args, text=True):
    """git -C <root> <args> as a CompletedProcess, or None when Git is not installed."""
    if not installed():
        return None
    try:
        return subprocess.run(['git', '-C', str(root), *args], capture_output=True, text=text, encoding='utf-8' if text else None)
    except OSError:
        return None


def output(root, *args):
    """The command's stripped output, or None when Git is missing or the command fails."""
    r = run(root, *args)
    return r.stdout.strip() if r is not None and r.returncode == 0 else None


def repository(root=ROOT):
    """True when the bank folder itself is the top of a Git working tree (a worktree counts). A bank that merely lies
    inside another repository, for example a home folder under Git, is not a repository of its own."""
    top = output(root, 'rev-parse', '--show-toplevel')
    if not top:
        return False
    try:
        return Path(top).resolve() == Path(root).resolve()
    except OSError:
        return False


def has_commit(root=ROOT):
    """True when the bank is a repository with at least one commit."""
    return repository(root) and output(root, 'rev-parse', '--verify', '-q', 'HEAD') is not None


SETTINGS = '03-Bank/bank.json'  # the bank's own settings: written by setup, never part of the brain


def stage_setup(root=ROOT):
    """Stage what setup left: new, changed and deleted files, each by name. Only before the bank's first commit."""
    if not repository(root):
        return dict(error='the bank is not a Git repository; there is nothing to stage')
    if not (Path(root) / SETTINGS).is_file():
        return dict(error='the bank is not set up (no %s); run setup_bank.py first' % SETTINGS)
    if has_commit(root) and run(root, 'cat-file', '-e', 'HEAD:' + SETTINGS).returncode == 0:
        return dict(error='the bank\'s first commit is already made (%s is committed); stage files by name with git add <file>' % SETTINGS)
    listing = run(root, 'status', '--porcelain', '-z', '--untracked-files=all', '--no-renames')
    if listing is None or listing.returncode:
        return dict(error='git status failed: ' + (listing.stderr.strip() if listing is not None else 'Git is not installed'))
    kinds, paths = dict(new=0, changed=0, deleted=0), []
    for entry in listing.stdout.split('\0'):
        if not entry:
            continue
        code, path = entry[:2], entry[3:]
        kinds['new' if code == '??' or 'A' in code else 'deleted' if 'D' in code else 'changed'] += 1
        paths.append(path)
    for i in range(0, len(paths), 50):  # short command lines, also where the system limits their length
        r = run(root, 'add', '-A', '--', *paths[i:i + 50])
        if r.returncode:
            return dict(error='git add failed: ' + r.stderr.strip())
    left = [e for e in run(root, 'status', '--porcelain', '-z', '--untracked-files=all', '--no-renames').stdout.split('\0') if e and e[1] != ' ']
    return dict(staged=len(paths), **kinds, left_unstaged=[e[3:] for e in left])


def status(root=ROOT):
    return dict(git_installed=installed(), repository=repository(root), has_commit=has_commit(root))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--root', type=Path, default=ROOT, help='the bank (default: the bank this script is in)')
    ap.add_argument('--stage-setup', action='store_true', help="stage every file setup wrote, changed or moved; only before the bank's first commit")
    a = ap.parse_args()
    result = stage_setup(a.root) if a.stage_setup else status(a.root)
    print(json.dumps(result, indent=1))
    raise SystemExit(1 if 'error' in result else 0)
