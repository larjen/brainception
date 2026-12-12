#!/usr/bin/env python3
"""Rebuild every generated page and section that the changes in the working copy can affect, in one command.

  python3 00-System/scripts/refresh.py            # write
  python3 00-System/scripts/refresh.py --check    # write nothing; exit 1 if anything is out of date

Runs, in this order: topic_overview.py (the theme front page), opinion_overview.py (the opinion overview and the
senders' sections), browse_overviews.py (sources, people, tensions and projects) and
navigation.py --changed --apply (type line and navigation on the notes the changes affect, and the front page).
Use it before the final validate.py of a task instead of the four commands; `validate.py` then has no warning that a
page is not up to date. Each program still runs on its own. Only Python; the programs it runs need PyYAML.
"""
import explain_errors  # an error is explained in plain words above the traceback
import json, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WRITE = (['topic_overview.py'], ['opinion_overview.py'], ['browse_overviews.py'], ['navigation.py', '--changed', '--apply'])
CHECK = (['opinion_overview.py', '--check'], ['browse_overviews.py', '--check'], ['navigation.py', '--changed', '--check'])


def run(root=ROOT, check=False):
    """Run the generators from the bank's own scripts folder; returns ([{program, returncode, output}], ok)."""
    rows, ok = [], True
    for cmd in (CHECK if check else WRITE):
        r = subprocess.run([sys.executable, str(Path(root) / '00-System/scripts' / cmd[0]), *cmd[1:]], cwd=root, capture_output=True, text=True, encoding='utf-8')
        out = (r.stdout if r.returncode in (0, 1) and r.stdout.strip() else r.stderr or r.stdout).strip()
        try:
            out = json.loads(out)
        except ValueError:
            out = out[-500:]
        rows.append(dict(program=' '.join(cmd), returncode=r.returncode, output=out))
        ok = ok and r.returncode == 0
    return rows, ok


def main():
    if {'-h', '--help'} & set(sys.argv[1:]):
        print(__doc__.strip())
        return
    rows, ok = run(ROOT, check='--check' in sys.argv[1:])
    print(json.dumps(dict(ran=rows, ok=ok), ensure_ascii=False, indent=1))
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
