"""Git as an option: one place that says whether Git is installed and whether the bank is a Git repository,
and runs Git commands without failing when Git is missing.

A bank works without Git. With Git it also has history: a deleted file can be fetched back, a check can be scoped
to what changed since the last commit, and the nightly maintenance can be reviewed commit by commit. Scripts ask
here and fall back when the answer is no: a full check instead of a scoped one, a plain move instead of `git mv`,
a move to the trash folder instead of a deletion.

  python3 .scripts/vcs.py     # {"git_installed": ..., "repository": ...} for the bank
"""
import argparse
import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def installed():
    """True when the git command exists on this machine."""
    return shutil.which('git') is not None


def run(root, *args, text=True):
    """git -C <root> <args> as a CompletedProcess, or None when Git is not installed."""
    if not installed():
        return None
    try:
        return subprocess.run(['git', '-C', str(root), *args], capture_output=True, text=text)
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


def status(root=ROOT):
    return dict(git_installed=installed(), repository=repository(root), has_commit=has_commit(root))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--root', type=Path, default=ROOT, help='the bank (default: the bank this script is in)')
    print(json.dumps(status(ap.parse_args().root), indent=1))
