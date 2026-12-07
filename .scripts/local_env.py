#!/usr/bin/env python3
"""The bank's local Python environments: create, build, check and use them. Standard library only.

Environments, models and work files live in the bank's hidden folder .local/, which Git ignores and
Obsidian does not show. Everything is relative to the bank's root, so Claude, Codex and other agents find
the same place on macOS, Windows and Linux. A worktree uses the main folder's .local/.

  python3 .scripts/local_env.py --init                       # create .local/ and default settings
  python3 .scripts/local_env.py --build docling --python <3.12-interpreter>   # requires the owner's permission
  python3 .scripts/local_env.py --build pdf
  python3 .scripts/local_env.py --status                     # check all roles in their environment
  python3 .scripts/local_env.py --run docling -- .scripts/validate.py
  python3 .scripts/local_env.py --where docling               # path to the environment's interpreter
  python3 .scripts/local_env.py --role validate             # check the current environment

--build fetches packages from the requirement files with pip and may only be used within the owner's permission.
All other options change and fetch nothing. The exit code is 0 on success, otherwise 1.
"""
import bank_schema
from bank_schema import own_term as term  # the machine's names in the bank's own language, also under the tests
import argparse, json, os, platform, re, subprocess, sys
from importlib import metadata
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent

# role: (requirement file, minimum Python, maximum Python (exclusive) or None, description, packages to check or None)
ROLES = {
    'validate': ('requirements.txt', (3, 9), None, 'validate.py and read-only checks of PDF reading editions',
                 ['PyYAML', 'pypdf', 'cryptography']),
    'pdf': ('requirements-pdf.txt', (3, 9), None, 'shrink_pdf.py, prepare_sources.py --check and validate.py', None),
    'docling': ('requirements-docling.txt', (3, 12), (3, 13), 'PDF raw bundle with Docling, page check and publication', None),
    'ocr': ('requirements-ocr.txt', (3, 12), (3, 13), 'ocr_image.py and shrink_image_text.py', None),
    term('transcript'): ('requirements-yt.txt', (3, 9), None, 'fetch_transcript.py', None),
}
# Packages required beyond the requirement file for the role to actually work.
EXTRA = {'validate': {'pypdf': '>=5', 'cryptography': '>=3.1'}}


def requirements(name):
    """Read names and version requirements from a requirement file. Comments and blank lines are skipped."""
    out = {}
    for line in (SCRIPTS / name).read_text(encoding='utf-8').splitlines():
        line = line.split('#', 1)[0].strip()
        if not line:
            continue
        m = re.match(r'^([A-Za-z0-9_.\-]+)\s*(.*)$', line)
        if m:
            out[m.group(1)] = m.group(2).replace(' ', '')
    return out


def parse(v):
    parts = []
    for x in re.split(r'[.+\-]', v):
        if not x.isdigit():
            break
        parts.append(int(x))
    return tuple(parts) or (0,)


def satisfies(installed, spec):
    """Simple requirements: ==, >=, <=, >, <, !=, comma-separated. Unknown operators are rejected."""
    if not spec:
        return True
    iv = parse(installed)
    for part in spec.split(','):
        m = re.match(r'^(==|>=|<=|!=|>|<)(.+)$', part)
        if not m:
            raise ValueError('Unknown version requirement: ' + part)
        op, want = m.group(1), parse(m.group(2))
        n = max(len(iv), len(want))
        a, b = iv + (0,) * (n - len(iv)), want + (0,) * (n - len(want))
        ok = {'==': a == b, '>=': a >= b, '<=': a <= b, '!=': a != b, '>': a > b, '<': a < b}[op]
        if not ok:
            return False
    return True


def pdf_config_problems(config):
    """Check that local model paths in a PDF configuration exist. Nothing is fetched."""
    problems = []
    try:
        settings = json.loads(Path(config).read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        return ['The PDF configuration cannot be read: %s' % e]
    models = settings.get('docling_models')
    if not models or not Path(models).is_dir():
        problems.append('docling_models does not exist locally: %s' % models)
    ocr = settings.get('ocr', 'rapidocr')
    if ocr == 'tesseract':
        tess = settings.get('ocr_models')
        for lang in settings.get('languages') or bank_schema.ocr_languages(ROOT):
            if not tess or not (Path(tess) / (lang + '.traineddata')).is_file():
                problems.append('Tesseract model missing: %s/%s.traineddata' % (tess, lang))
        if not tess or not (Path(tess) / 'osd.traineddata').is_file():
            # Docling's Tesseract model always starts a reader for page orientation
            problems.append("Tesseract model missing: %s/osd.traineddata (Docling needs it for page orientation; fetching requires the owner's permission)" % tess)
    elif ocr != 'rapidocr':
        problems.append('Unknown OCR engine: %s' % ocr)
    return problems


def check(role, pdf_config=None):
    reqfile, low, high, purpose, only = ROLES[role]
    reqs = requirements(reqfile)
    if only:
        reqs = {k: v for k, v in reqs.items() if k in only}
    reqs.update(EXTRA.get(role, {}))
    py = sys.version_info[:3]
    problems = []
    if py[:2] < low or (high and py[:2] >= high):
        problems.append('Python %s does not fit; the role requires %s%s' % (
            '.'.join(map(str, py)), '.'.join(map(str, low)), (' to below ' + '.'.join(map(str, high))) if high else ' or newer'))
    packages = {}
    for name, spec in reqs.items():
        try:
            v = metadata.version(name)
        except metadata.PackageNotFoundError:
            packages[name] = dict(requirement=spec, installed_version=None, ok=False)
            problems.append('Missing %s%s' % (name, spec))
            continue
        ok = satisfies(v, spec)
        packages[name] = dict(requirement=spec, installed_version=v, ok=ok)
        if not ok:
            problems.append('%s %s does not satisfy %s' % (name, v, spec))
    if pdf_config and role in ('docling', 'ocr'):
        problems.extend(pdf_config_problems(pdf_config))
    return dict(role=role, purpose=purpose, ok=not problems, python=platform.python_version(),
                interpreter=sys.executable, requirements_file='.scripts/' + reqfile, package_list=packages, problems=problems,
                guidance=None if not problems else
                "Build the bank's local environment, only with the owner's permission: python3 .scripts/local_env.py --build "
                + ('pdf' if role in ('pdf', term('transcript')) else 'docling') + ', then run with --run.')


ROOT = SCRIPTS.parent
LOCAL = term('.local')
DEFAULT = {
    'format': 'bank-environment-v1',
    'environments': {
        'pdf': {'path': 'venv-pdf', 'requirement_files': ['requirements-pdf.txt', 'requirements-yt.txt'], 'python': None},
        'docling': {'path': 'venv-docling', 'requirement_files': ['requirements-docling.txt'], 'python': '3.12'},
    },
    'roles': {'validate': 'docling', 'docling': 'docling', 'ocr': 'docling', 'pdf': 'pdf', term('transcript'): 'pdf'},
    'pdf_config': 'pdf-config.json',
}


def local_dir(root=ROOT):
    """.local/ in the bank; in a worktree the main folder's .local/ via Git."""
    own = Path(root) / LOCAL
    if own.is_dir():
        return own
    try:
        common = subprocess.run(['git', '-C', str(root), 'rev-parse', '--path-format=absolute', '--git-common-dir'],
                                capture_output=True, text=True, check=True).stdout.strip()
        main = Path(common).parent / LOCAL
        if main.is_dir():
            return main
    except (OSError, subprocess.CalledProcessError):
        pass
    return own


def settings(root=ROOT):
    f = local_dir(root) / term('environments.json')
    return json.loads(f.read_text(encoding='utf-8')) if f.is_file() else DEFAULT


def interpreter(venv):
    venv = Path(venv)
    return venv / 'Scripts' / 'python.exe' if os.name == 'nt' else venv / 'bin' / 'python'


def env_for(role, root=ROOT):
    s = settings(root)
    name = s['roles'][role]
    return name, local_dir(root) / s['environments'][name]['path']


def pdf_config_path(root=ROOT):
    return local_dir(root) / settings(root).get('pdf_config', 'pdf-config.json')


def init(root=ROOT):
    """Create .local/ with settings and PDF configuration. Existing files are kept."""
    base = Path(root) / LOCAL
    made = []
    for d in [term('models/docling'), term('models/tessdata'), term('work/docling'), term('work/shrink')]:
        (base / d).mkdir(parents=True, exist_ok=True)
    files = {
        term('environments.json'): DEFAULT,
        # Absolute paths are fine here: the file is local to the machine and never goes into Git.
        'pdf-config.json': {'docling_models': str((base / term('models/docling')).resolve()), 'ocr': 'rapidocr', 'threads': 2, 'dpi': 144},
        'pdf-config-tesseract.json': {'docling_models': str((base / term('models/docling')).resolve()), 'ocr': 'tesseract',
                                      'ocr_models': str((base / term('models/tessdata')).resolve()), 'languages': bank_schema.ocr_languages(ROOT),
                                      'threads': 2, 'dpi': 144},
    }
    for name, content in files.items():
        f = base / name
        if not f.exists():
            f.write_text(json.dumps(content, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            made.append(name)
    readme = base / term('README.txt')
    if not readme.exists():
        readme.write_text('Local Python environments, models and work files for this machine. Ignored by Git and not shown in Obsidian.\n'
                          'Create and check with: python3 .scripts/local_env.py --init / --build / --status\n', encoding='utf-8')
    return dict(local=str(base), created=made)


def build(name, python=None, root=ROOT):
    """Create the environment with venv and install the requirement files with pip. Fetches packages: requires the owner's permission."""
    s = settings(root)
    spec = s['environments'][name]
    python = python or sys.executable
    version = subprocess.run([python, '-c', 'import platform;print(platform.python_version())'],
                             capture_output=True, text=True, check=True).stdout.strip()
    if spec.get('python') and not version.startswith(spec['python'] + '.'):
        raise SystemExit('%s requires Python %s; %s is %s. Give another with --python' % (name, spec['python'], python, version))
    venv = local_dir(root) / spec['path']
    if not interpreter(venv).exists():
        subprocess.run([python, '-m', 'venv', str(venv)], check=True)
    py = str(interpreter(venv))
    args = [py, '-m', 'pip', 'install', '--disable-pip-version-check']
    for req in spec['requirement_files']:
        args += ['-r', str(SCRIPTS / req)]
    subprocess.run(args, check=True)
    return dict(environment=name, path=str(venv), python=version, requirement_files=spec['requirement_files'])


def status(root=ROOT):
    rows = []
    for role, name in settings(root)['roles'].items():
        _, venv = env_for(role, root)
        py = interpreter(venv)
        if not py.exists():
            rows.append(dict(role=role, environment=name, ok=False, problems=['The environment does not exist: run --build ' + name]))
            continue
        cmd = [str(py), str(SCRIPTS / 'local_env.py'), '--role', role]
        if role in ('docling', 'ocr'):
            cmd += ['--pdf-config', str(pdf_config_path(root))]
        out = subprocess.run(cmd, capture_output=True, text=True)
        try:
            r = json.loads(out.stdout)
        except ValueError:
            r = dict(ok=False, problems=[out.stderr.strip()[-500:]])
        rows.append(dict(role=role, environment=name, ok=r['ok'], python=r.get('python'), problems=r['problems']))
    return rows


def main():
    argv = sys.argv[1:]
    rest = []
    if '--' in argv:
        k = argv.index('--'); argv, rest = argv[:k], argv[k + 1:]
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--role', choices=sorted(ROLES))
    ap.add_argument('--all', action='store_true', help='check all roles in the current environment')
    ap.add_argument('--pdf-config', type=Path, help='also check local model paths for docling/ocr')
    ap.add_argument('--init', action='store_true')
    ap.add_argument('--build', choices=sorted(DEFAULT['environments']))
    ap.add_argument('--python', help='interpreter the environment is built from (e.g. a Python 3.12)')
    ap.add_argument('--status', action='store_true')
    ap.add_argument('--where', choices=sorted(ROLES))
    ap.add_argument('--run', choices=sorted(ROLES), help="run a script with the role's interpreter; arguments after --")
    a = ap.parse_args(argv)
    if a.init:
        print(json.dumps(init(), ensure_ascii=False, indent=2)); return
    if a.build:
        print(json.dumps(build(a.build, a.python), ensure_ascii=False, indent=2)); return
    if a.status:
        rows = status()
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        raise SystemExit(0 if all(r['ok'] for r in rows) else 1)
    if a.where or a.run:
        role = a.where or a.run
        name, venv = env_for(role)
        py = interpreter(venv)
        if not py.exists():
            raise SystemExit('The environment %s does not exist in %s; run python3 .scripts/local_env.py --build %s' % (name, venv, name))
        if a.where:
            print(py); return
        if not rest:
            ap.error('--run requires a script after --')
        raise SystemExit(subprocess.run([str(py)] + rest).returncode)
    if not a.role and not a.all:
        ap.error('give --init, --build, --status, --where, --run, --role or --all')
    rows = [check(r, a.pdf_config) for r in (sorted(ROLES) if a.all else [a.role])]
    print(json.dumps(rows if a.all else rows[0], ensure_ascii=False, indent=2))
    if not a.all:
        raise SystemExit(0 if rows[0]['ok'] else 1)


if __name__ == '__main__':
    main()
