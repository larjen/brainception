#!/usr/bin/env python3
"""The bank's local Python environments: create, build, check and use them. Standard library only.

Environments, models and work files live in the bank's hidden folder .local/, which Git ignores and
Obsidian does not show. Everything is relative to the bank's root, so Claude, Codex and other agents find
the same place on macOS, Windows and Linux. A worktree uses the main folder's .local/.

  python3 00-System/scripts/local_env.py --init                       # create .local/ and default settings; fetches nothing
  python3 00-System/scripts/local_env.py --packages                   # the extra packages: installed or not, and their size on disk
  python3 00-System/scripts/local_env.py --add pdf-light              # requires the owner's permission; fetches from the internet
  python3 00-System/scripts/local_env.py --add pdf-full               # also adds pdf-light; requires the owner's permission
  python3 00-System/scripts/local_env.py --remove pdf-full            # requires the owner's permission; deletes the environment and models
  python3 00-System/scripts/local_env.py --find-python docling        # find a Python 3.12 or newer, also one installed by uv
  python3 00-System/scripts/local_env.py --build docling --python <interpreter>   # requires the owner's permission
  python3 00-System/scripts/local_env.py --build pdf
  python3 00-System/scripts/local_env.py --fetch-models               # Docling's layout and table models; requires the owner's permission
  python3 00-System/scripts/local_env.py --status                     # check all roles in their environment
  python3 00-System/scripts/local_env.py --run docling -- 00-System/scripts/validate.py
  python3 00-System/scripts/local_env.py --run validate -- 00-System/scripts/validate.py   # without the environment: runs with this Python and says so
  python3 00-System/scripts/local_env.py --where docling               # path to the environment's interpreter
  python3 00-System/scripts/local_env.py --role validate             # check the current environment

The bank itself needs no package. An extra package (PACKAGES) is one or more environments, and for pdf-full also models,
that a part of the bank needs which the bank works without. pdf-light reads a PDF's text layer and runs the page check,
publication, validation and shrinking; pdf-full adds Docling and OCR for long, complex and scanned PDFs. --add builds a
package and the ones it needs, --remove deletes it again, and --packages shows what is there. The skill manage-packages
says what each package is for and against.

--add, --build and --fetch-models fetch from the internet, and --remove deletes environments and models; all four may only
be used within the owner's permission. All other options change and fetch nothing. The exit code is 0 on success, otherwise 1.

Python versions are minimums. The PDF roles need Python 3.12 or newer and were tested with 3.12 (TESTED); a newer
version is allowed and only gives a warning. A version is never locked, because the pinned packages say themselves
when they do not fit (pip finds no matching version), and the hash check of the PDF raw bundles catches any change
in the extraction. Locking the version would only stop a new bank on a machine where the packages work.

Fetching YouTube subtitles needs no environment: fetch_transcript.py uses only the standard library. A settings file
from before that may still name a role and a requirement file for it; both are left out when the file is read (RETIRED).
"""
import bank_schema
from bank_schema import own_term as term  # the machine's names in the bank's own language, also under the tests
import argparse, json, os, platform, re, shutil, subprocess, sys
from importlib import metadata
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent

# role: (requirement file, minimum Python, maximum Python (exclusive) or None, description, packages to check or None)
ROLES = {
    'validate': ('requirements.txt', (3, 9), None, 'validate.py and read-only checks of PDF reading editions',
                 ['pypdf', 'cryptography']),
    'pdf': ('requirements-pdf.txt', (3, 9), None, 'the text layer route with page check and publication, shrink_pdf.py, '
            'prepare_sources.py --check and validate.py', None),
    'docling': ('requirements-docling.txt', (3, 12), None, 'PDF raw bundle with Docling, page check and publication', None),
    'ocr': ('requirements-ocr.txt', (3, 12), None, 'ocr_image.py and shrink_image_text.py', None),
}
# The Python the pinned packages of a role were tested with. A newer version gives a warning, not a problem.
TESTED = {'docling': (3, 12), 'ocr': (3, 12)}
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
    elif not any(Path(models).iterdir()):
        problems.append("No Docling models in %s; fetch them with the owner's permission: python3 00-System/scripts/local_env.py --fetch-models" % models)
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
    problems, warnings = [], []
    if py[:2] < low or (high and py[:2] >= high):
        problems.append('Python %s does not fit; the role requires %s%s' % (
            '.'.join(map(str, py)), '.'.join(map(str, low)), (' to below ' + '.'.join(map(str, high))) if high else ' or newer'))
    elif role in TESTED and py[:2] > TESTED[role]:
        warnings.append('Python %s is newer than the tested %s; check that a known PDF still gives the same raw bundle'
                        % ('.'.join(map(str, py)), '.'.join(map(str, TESTED[role]))))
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
                interpreter=sys.executable, requirements_file='00-System/scripts/' + reqfile, package_list=packages, problems=problems,
                warnings=warnings,
                guidance=None if not problems else
                "Add the package, only with the owner's permission: python3 00-System/scripts/local_env.py --add "
                + package_of(DEFAULT['roles'][role]) + ', then run with --run.')


ROOT = SCRIPTS.parents[1]
LOCAL = term('.local')
DEFAULT = {
    'format': 'bank-environment-v1',
    'environments': {
        'pdf': {'path': 'venv-pdf', 'requirement_files': ['requirements-pdf.txt'], 'python': None},
        # 'python' is the minimum version, not a lock (see the module text).
        'docling': {'path': 'venv-docling', 'requirement_files': ['requirements-docling.txt'], 'python': '3.12'},
    },
    'roles': {'validate': 'pdf', 'docling': 'docling', 'ocr': 'docling', 'pdf': 'pdf'},
    'pdf_config': 'pdf-config.json',
}
# Validation reads PDFs with pypdf, which both environments have in the same version. It runs in the one its role names
# when that is built, otherwise in the other, so a bank with either package validates its PDFs.
ALSO = {'validate': ['pdf', 'docling']}
# The extra packages. `needs` are packages that must be there first; `models` says whether the package has models in
# .local/. The sizes are what the package took on disk when measured on macOS in December 2026.
PACKAGES = {
    'pdf-light': dict(environments=['pdf'], models=False, needs=[], measured_mb=80,
                      purpose="PDF sources from the PDF's own text layer, with page check, bound citations, validation and shrinking"),
    'pdf-full': dict(environments=['docling'], models=True, needs=['pdf-light'], measured_mb=2200,
                     purpose='Docling and OCR on this machine for long, complex and scanned PDFs'),
}


def local_dir(root=ROOT):
    """.local/ in the bank; in a worktree the main folder's .local/ via Git."""
    own = Path(root) / LOCAL
    if own.is_dir():
        return own
    try:
        common = subprocess.run(['git', '-C', str(root), 'rev-parse', '--path-format=absolute', '--git-common-dir'],
                                capture_output=True, text=True, encoding='utf-8', check=True).stdout.strip()
        main = Path(common).parent / LOCAL
        if main.is_dir():
            return main
    except (OSError, subprocess.CalledProcessError):
        pass
    return own


# Requirement files that no longer exist: fetching subtitles needs no packages any more.
RETIRED = {'requirements-yt.txt'}


def settings(root=ROOT):
    """The bank's settings file, or the default. A file from before a role or a requirement file was retired is read
    without them, so an older bank neither checks a role that is gone nor asks pip for a file that is gone."""
    f = local_dir(root) / term('environments.json')
    if not f.is_file():
        return DEFAULT
    s = json.loads(f.read_text(encoding='utf-8'))
    s['roles'] = {role: name for role, name in s['roles'].items() if role in ROLES}
    for spec in s['environments'].values():
        spec['requirement_files'] = [r for r in spec['requirement_files'] if r not in RETIRED]
    return s


def interpreter(venv):
    venv = Path(venv)
    return venv / 'Scripts' / 'python.exe' if os.name == 'nt' else venv / 'bin' / 'python'


def env_for(role, root=ROOT):
    """(environment, its folder) for a role: the environment the settings name, or for a role in ALSO the first that is built."""
    s = settings(root)
    names = [s['roles'][role]] + [n for n in ALSO.get(role, []) if n != s['roles'][role]]
    for name in names:
        if interpreter(local_dir(root) / s['environments'][name]['path']).exists():
            break
    else:
        name = names[0]
    return name, local_dir(root) / s['environments'][name]['path']


def package_of(environment):
    return next(name for name, spec in PACKAGES.items() if environment in spec['environments'])


def folder_mb(folder):
    """Megabytes of the files in a folder; links are not followed."""
    total = 0
    for base, _, files in os.walk(folder):
        for name in files:
            f = os.path.join(base, name)
            if not os.path.islink(f):
                total += os.path.getsize(f)
    return round(total / 1e6)


def model_folders(root=ROOT):
    return [local_dir(root) / term('models/docling'), local_dir(root) / term('models/tessdata')]


def packages(root=ROOT):
    """Each extra package: whether it is installed, what is there of it, and its size on disk. Fetches and changes nothing."""
    s, rows = settings(root), []
    for name, spec in PACKAGES.items():
        folders = [local_dir(root) / s['environments'][e]['path'] for e in spec['environments']]
        built = [interpreter(f).exists() for f in folders]
        models = [f for f in model_folders(root) if f.is_dir() and any(f.iterdir())] if spec['models'] else []
        have_models = (local_dir(root) / term('models/docling')) in models
        row = dict(package=name, purpose=spec['purpose'], installed=all(built) and (have_models or not spec['models']),
                   partly=(any(built) or bool(models)) and not (all(built) and (have_models or not spec['models'])),
                   needs=spec['needs'], models=have_models if spec['models'] else None, on_disk_mb=sum(folder_mb(f) for f in folders + models if f.exists()),
                   measured_mb=spec['measured_mb'],
                   roles=sorted(r for r, e in s['roles'].items() if e in spec['environments']),
                   add='python3 00-System/scripts/local_env.py --add ' + name, remove='python3 00-System/scripts/local_env.py --remove ' + name)
        if row['partly']:
            row['missing'] = ([e for e, b in zip(spec['environments'], built) if not b]
                              + (['models'] if spec['models'] and not have_models else []))
        rows.append(row)
    return rows


def add(name, python=None, root=ROOT):
    """Build a package and the packages it needs. Fetches from the internet: requires the owner's permission."""
    init(root)
    s, steps = settings(root), []
    for package in PACKAGES[name]['needs'] + [name]:
        # An environment that is already there is built again: pip fetches only what is missing or has a new requirement.
        for environment in PACKAGES[package]['environments']:
            low = version_tuple(s['environments'][environment].get('python') or '3.9')
            steps.append(dict(package=package, step='build', result=build(environment, python if low > (3, 9) else None, root)))
        if PACKAGES[package]['models'] and not next(r for r in packages(root) if r['package'] == package)['models']:
            steps.append(dict(package=package, step='fetch models', result=fetch_models(root)))
    rows = status(root)
    return dict(added=name, steps=steps, packages=packages(root), status=rows, ok=all(r['ok'] is not False for r in rows))


def remove(name, root=ROOT):
    """Delete a package's environments and models. Requires the owner's permission. Work files, settings and the PDF
    configuration stay, so the package can be added again. A package another installed package needs is not removed."""
    state = {r['package']: r for r in packages(root)}
    holders = [p for p, spec in PACKAGES.items() if name in spec['needs'] and (state[p]['installed'] or state[p]['partly'])]
    if holders:
        raise SystemExit('%s is needed by %s; remove %s first: python3 00-System/scripts/local_env.py --remove %s'
                         % (name, ', '.join(holders), holders[0], holders[0]))
    s, base, deleted = settings(root), local_dir(root).resolve(), []
    folders = [local_dir(root) / s['environments'][e]['path'] for e in PACKAGES[name]['environments']]
    for folder in folders + (model_folders(root) if PACKAGES[name]['models'] else []):
        if not folder.is_dir():
            continue
        if base not in folder.resolve().parents:
            raise SystemExit('%s is not inside %s; nothing was deleted there' % (folder, base))
        size = folder_mb(folder)
        if folder in folders:
            shutil.rmtree(folder)
        else:  # the model folder itself stays, as --init makes it
            for entry in folder.iterdir():
                shutil.rmtree(entry) if entry.is_dir() and not entry.is_symlink() else entry.unlink()
        deleted.append(dict(folder=str(folder), mb=size))
    return dict(removed=name, deleted=deleted, freed_mb=sum(d['mb'] for d in deleted), packages=packages(root))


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
                          'Create and check with: python3 00-System/scripts/local_env.py --init / --build / --status\n', encoding='utf-8')
    return dict(local=str(base), created=made)


def version_tuple(text):
    return tuple(int(x) for x in re.findall(r'\d+', str(text))[:2])


def probe(cmd):
    """Version and real path of an interpreter, or None. Runs only `-c` with the standard library."""
    try:
        out = subprocess.run(list(cmd) + ['-c', 'import platform,sys;print(platform.python_version());print(sys.executable)'],
                             capture_output=True, text=True, encoding='utf-8', timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    lines = out.stdout.split()
    if out.returncode != 0 or len(lines) < 2:
        return None
    return dict(version=lines[0], path=lines[1])


WITHOUT_VENV = ('%s cannot make an environment for packages: its modules venv and ensurepip are missing. Nothing was installed. '
                'Some systems ship Python without them (on Debian and Ubuntu they are in the system package python3-venv); '
                'adding them is the owner\'s own step. Tell the owner, or give another Python with --python.')


def uv_command():
    """The uv program, also where its folder is not on PATH (uv installs itself in ~/.local/bin or ~/.cargo/bin)."""
    found = shutil.which('uv')
    if found:
        return found
    for d in ('.local/bin', '.cargo/bin'):
        f = Path.home() / d / ('uv.exe' if os.name == 'nt' else 'uv')
        if f.is_file():
            return str(f)
    return None


def find_python(name='docling', root=ROOT):
    """Find an interpreter for the environment: the tested version first, otherwise the lowest that fits.
    Searches PATH (python3.X, python3, python), the Windows launcher py and the Pythons uv has installed.
    Fetches and installs nothing; installing a Python with uv requires the owner's permission."""
    spec = settings(root)['environments'][name]
    low = version_tuple(spec.get('python') or '3.9')
    tested = max([TESTED[r] for r, e in settings(root)['roles'].items() if e == name and r in TESTED] or [low])
    cmds = [[c] for c in ['python3.%d' % m for m in range(low[1], low[1] + 10)] + ['python3', 'python'] if shutil.which(c)]
    if shutil.which('py'):
        cmds += [['py', '-3.%d' % m] for m in range(low[1], low[1] + 10)]
    uv = uv_command()
    if uv:
        for want in ('%d.%d' % tested, '>=%d.%d' % low):
            # --system: never a virtual environment in the current folder
            r = subprocess.run([uv, 'python', 'find', '--system', want], capture_output=True, text=True, encoding='utf-8')
            if r.returncode == 0 and r.stdout.strip():
                cmds.append([r.stdout.strip()])
    found = {}
    for cmd in cmds:
        r = probe(cmd)
        if r and version_tuple(r['version']) >= low:
            found.setdefault(os.path.realpath(r['path']), r)
    candidates = sorted(found.values(), key=lambda r: (version_tuple(r['version']) != tested, version_tuple(r['version'])))
    best = candidates[0] if candidates else None
    out = dict(environment=name, minimum='%d.%d' % low, tested='%d.%d' % tested, ok=bool(best),
               python=best and best['path'], version=best and best['version'],
               is_tested=bool(best) and version_tuple(best['version']) == tested,
               candidates=[r['path'] + ' (' + r['version'] + ')' for r in candidates], uv=uv)
    if not best:
        out['guidance'] = ('No Python %s or newer was found. With the owner\'s yes: ' % out['minimum']
                           + ('%s python install %s (fetches Python from the internet)' % (uv, out['tested']) if uv else
                              'install Python %s from python.org, then run --find-python again' % out['tested']))
    return out


def build(name, python=None, root=ROOT):
    """Create the environment with venv and install the requirement files with pip. Fetches packages: requires the owner's permission.
    Without --python it uses this Python if it fits, otherwise the one find_python finds."""
    s = settings(root)
    spec = s['environments'][name]
    low = version_tuple(spec.get('python') or '3.9')
    if not python:
        python = sys.executable if sys.version_info[:2] >= low else find_python(name, root)['python']
        if not python:
            raise SystemExit('%s requires Python %d.%d or newer, and none was found: run --find-python %s' % ((name,) + low + (name,)))
    version = subprocess.run([python, '-c', 'import platform;print(platform.python_version())'],
                             capture_output=True, text=True, encoding='utf-8', check=True).stdout.strip()
    if version_tuple(version) < low:
        raise SystemExit('%s requires Python %d.%d or newer; %s is %s. Give another with --python' % ((name,) + low + (python, version)))
    venv = local_dir(root) / spec['path']
    if not interpreter(venv).exists():
        if subprocess.run([python, '-c', 'import venv, ensurepip'], capture_output=True).returncode:
            raise SystemExit(WITHOUT_VENV % python)
        subprocess.run([python, '-m', 'venv', str(venv)], check=True)
    py = str(interpreter(venv))
    args = [py, '-m', 'pip', 'install', '--disable-pip-version-check']
    for req in spec['requirement_files']:
        args += ['-r', str(SCRIPTS / req)]
    subprocess.run(args, check=True)
    tested = [TESTED[r] for r, e in s['roles'].items() if e == name and r in TESTED]
    out = dict(environment=name, path=str(venv), python=version, requirement_files=spec['requirement_files'])
    if tested and version_tuple(version) > max(tested):
        out['warning'] = 'Python %s is newer than the tested %d.%d; check that a known PDF still gives the same raw bundle' % (
            (version,) + max(tested))
    return out


# The models the PDF extraction uses (pdf_docling.py): page layout and tables. RapidOCR's models come with its package.
DOCLING_MODELS = ['layout', 'tableformer']


def fetch_models(root=ROOT):
    """Fetch Docling's models into the folder pdf-config.json names, with docling-tools in the docling environment.
    Fetches from the internet: requires the owner's permission."""
    _, venv = env_for('docling', root)
    tool = interpreter(venv).parent / ('docling-tools.exe' if os.name == 'nt' else 'docling-tools')
    if not tool.exists():
        raise SystemExit('The docling environment is not built; run --build docling first')
    folder = Path(json.loads(pdf_config_path(root).read_text(encoding='utf-8'))['docling_models'])
    folder.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(tool), 'models', 'download', '-o', str(folder)] + DOCLING_MODELS, check=True)
    return dict(models=DOCLING_MODELS, folder=str(folder), contents=sorted(f.name for f in folder.iterdir()))


def status(root=ROOT):
    rows = []
    for role, name in settings(root)['roles'].items():
        _, venv = env_for(role, root)
        py = interpreter(venv)
        if not py.exists():
            # Not installed is not an error: the package is the owner's choice. ok is None, so it is neither passed nor failed.
            package = package_of(name)
            rows.append(dict(role=role, environment=name, package=package, installed=False, ok=None, problems=[],
                             note='The package %s is not installed; with the owner\'s yes: python3 00-System/scripts/local_env.py --add %s'
                                  % (package, package)))
            continue
        cmd = [str(py), str(SCRIPTS / 'local_env.py'), '--role', role]
        if role in ('docling', 'ocr'):
            cmd += ['--pdf-config', str(pdf_config_path(root))]
        out = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8')
        try:
            r = json.loads(out.stdout)
        except ValueError:
            r = dict(ok=False, problems=[out.stderr.strip()[-500:]])
        rows.append(dict(role=role, environment=name, package=package_of(name), installed=True, ok=r['ok'],
                         python=r.get('python'), problems=r['problems'], warnings=r.get('warnings', [])))
    return rows


WITHOUT_PDF = ('local_env.py: no PDF package is installed, so the script runs with this Python (%s), which has no PDF packages. '
               'Everything that is not a PDF is checked as usual; a check that has to read a PDF file reports an error instead of '
               'passing. For the PDF checks, ask the owner before: python3 00-System/scripts/local_env.py --add pdf-light\n')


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
    ap.add_argument('--python', help='interpreter the environment is built from (e.g. a Python 3.12); without it --find-python chooses')
    ap.add_argument('--find-python', choices=sorted(DEFAULT['environments']), help='find an interpreter for the environment; fetches nothing')
    ap.add_argument('--fetch-models', action='store_true', help="fetch Docling's models; requires the owner's permission")
    ap.add_argument('--status', action='store_true', help='check every role whose package is installed')
    ap.add_argument('--packages', action='store_true', help='the extra packages, installed or not, with their size on disk')
    ap.add_argument('--add', choices=sorted(PACKAGES), help="build a package and the ones it needs; requires the owner's permission")
    ap.add_argument('--remove', choices=sorted(PACKAGES), help="delete a package's environments and models; requires the owner's permission")
    ap.add_argument('--where', choices=sorted(ROLES))
    ap.add_argument('--run', choices=sorted(ROLES), help="run a script with the role's interpreter; arguments after --")
    a = ap.parse_args(argv)
    if a.init:
        print(json.dumps(init(), ensure_ascii=False, indent=2)); return
    if a.find_python:
        r = find_python(a.find_python)
        print(json.dumps(r, ensure_ascii=False, indent=2))
        raise SystemExit(0 if r['ok'] else 1)
    if a.build:
        print(json.dumps(build(a.build, a.python), ensure_ascii=False, indent=2)); return
    if a.fetch_models:
        print(json.dumps(fetch_models(), ensure_ascii=False, indent=2)); return
    if a.packages:
        print(json.dumps(packages(), ensure_ascii=False, indent=2)); return
    if a.add:
        r = add(a.add, a.python)
        print(json.dumps(r, ensure_ascii=False, indent=2))
        raise SystemExit(0 if r['ok'] else 1)
    if a.remove:
        print(json.dumps(remove(a.remove), ensure_ascii=False, indent=2)); return
    if a.status:
        rows = status()
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        raise SystemExit(0 if all(r['ok'] is not False for r in rows) else 1)
    if a.where or a.run:
        role = a.where or a.run
        name, venv = env_for(role)
        py = interpreter(venv)
        if not py.exists() and a.run == 'validate':
            # A bank without PDF support has no environment for validation. The checks still run, with this Python, and the
            # line below says so every time, so a check that was left out is never taken for a check that passed.
            sys.stderr.write(WITHOUT_PDF % sys.executable)
            py = Path(sys.executable)
        elif not py.exists():
            raise SystemExit('The role %s needs the package %s, which is not installed (the environment %s does not exist in %s). '
                             'With the owner\'s yes: python3 00-System/scripts/local_env.py --add %s'
                             % (role, package_of(name), name, venv, package_of(name)))
        if a.where:
            print(py); return
        if not rest:
            ap.error('--run requires a script after --')
        raise SystemExit(subprocess.run([str(py)] + rest).returncode)
    if not a.role and not a.all:
        ap.error('give --init, --packages, --add, --remove, --find-python, --build, --fetch-models, --status, --where, --run, --role or --all')
    rows = [check(r, a.pdf_config) for r in (sorted(ROLES) if a.all else [a.role])]
    print(json.dumps(rows if a.all else rows[0], ensure_ascii=False, indent=2))
    if not a.all:
        raise SystemExit(0 if rows[0]['ok'] else 1)


if __name__ == '__main__':
    main()
