#!/usr/bin/env python3
"""Fetch a newer version of the brain into a bank that was installed from an export, and take only the system layer.

A bank installed from a blank brain keeps, in 00-System/export.json, the version it came from, the public repository
and a checksum of every system file as it was installed. This script fetches a newer export, prepares it for this bank
in a folder nothing runs from, shows what would change, and writes only on a separate command.

An update is code that runs on the owner's machine (scripts, the hook) and instructions the agent follows (skills,
rules), so every step is built to keep the fetched text data until the owner has said yes:

- The source is fixed. The address is read from this bank's own export.json and must be a GitHub repository over
  https; nothing in the fetched copy can change it. `--from` takes a folder or a ZIP file the owner already has.
- Nothing fetched is run. The download is a ZIP file read in memory: links, absolute paths, `..` and oversized files
  are refused, and only paths that can be system files are unpacked, into `.local/update/<version>/`.
- The installed code does the work. The names of this bank's locale are put into the new files by the scripts already
  in the bank, never by a fetched script.
- A fixed list says what may be written: scripts, skills, the hook, AGENTS.md, CLAUDE.md, the type registry, the
  locale files, the rule notes and the template sets. Never notes, settings, the bank's own pages, agent settings
  (`.claude/settings*.json`) or anything in `.git`. What the copy holds beyond the list is reported and left.
- The bank's own changes are never overwritten. A file whose checksum differs from the one recorded at installation
  was changed in this bank: it is a conflict and is taken only when the owner names it with `--take`. A file without a
  recorded checksum (a bank installed before checksums were kept) is `unverified` and treated the same way.
- What the bank fills in itself is kept: the domains, renamed notes and rule dates of the type registry, the bank's
  own lines of the export list, and the rows in the tables of rule notes that hold note titles.
- Only forward: a version older than the installed one is refused. Versions are numbers, major.minor.revision, with
  a build that tells two copies with the same number apart (versions.py); the dated versions from before the brain had
  numbers are still read and are older than every number.
- A copy written with the names of another locale and without places for them (an English bank's export) gets this
  bank's names from the version it builds on, line by line: that version is fetched by its tag, or given with
  `--base`. The lines the copy added or changed stand as written and are listed when they hold a schema name
  (`names_to_review`).
- A rule note that differs only in the day the export stamped on it is not a change: the bank keeps its own dates.
- A change of schema names (a folder, heading or field value that existing notes use) stops the update, because the
  notes would have to be converted first.
- Everything replaced is copied to `.local/update/<version>/backup/` first, and `--rollback` puts it back.

The check also counts, in the lines the update adds, what deserves a careful reading: network calls, subprocesses and
dynamic code in scripts; addresses and words about pushing, sending or permissions in instructions; and changed
requirements. The counts point at lines to read; they prove nothing about the rest.
Why: releases are not signed, so the review of the difference is the only barrier against a compromised source.

The script never commits, pushes, installs packages or runs tests; the skill update-bank does that with the owner.

  python3 .scripts/update_bank.py --check                      # fetch, prepare and show the plan; writes only under the local folder
  python3 .scripts/update_bank.py --check --from <folder|zip>  # the same from a copy the owner already has
  python3 .scripts/update_bank.py --check --from <folder|zip> --base <folder|zip>  # a copy without places, and the version it builds on
  python3 .scripts/update_bank.py --diff [<file> ...]          # the difference for the prepared version, as text
  python3 .scripts/update_bank.py --apply --version <prepared_as> [--take <glob> ...]
  python3 .scripts/update_bank.py --rollback <version>
"""
import argparse
import datetime
import difflib
import fnmatch
import hashlib
import io
import json
import os
import re
import shutil
import stat
import sys
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

import bank_schema
import vcs
import versions

ROOT = Path(__file__).resolve().parents[1]
EXPORT = '00-System/export.json'
LIST = '.scripts/export_list.json'
REPOSITORY = re.compile(r'https://github\.com/[A-Za-z0-9][\w.-]*/[A-Za-z0-9][\w.-]*')
HOSTS = {'github.com', 'codeload.github.com'}
REF = re.compile(r'[A-Za-z0-9][\w./-]*')
MAX_ZIP, MAX_FILE, MAX_FILES = 50 * 2 ** 20, 5 * 2 ** 20, 5000
# What a blank brain holds besides the system files; never written into the bank.
EXPECTED_EXTRA = {'README.md', 'LICENSE', 'CONTRIBUTION.md'}  # the last: a sender's note on improvements (export_bank.py --notes)
# The system layer, as paths. `[^/]` keeps a pattern to one folder level.
SYSTEM = [re.compile(p) for p in (
    r'\.scripts/[^/]+\.py', r'\.scripts/requirements[^/]*\.txt', r'\.scripts/export_list\.json',
    r'\.scripts/yaml/[^/]+',  # PyYAML's source, which comes with the brain so nothing is installed
    r'\.claude/skills/[^/]+/SKILL\.md', r'\.claude/skills/[^/]+/references/[^/]+',
    r'\.githooks/pre-commit', r'AGENTS\.md', r'CLAUDE\.md', r'\.gitignore', r'\.gitattributes',
    r'00-System/types\.json', r'00-System/schema/[^/]+\.json', r'00-System/[^/]+\.md')]
# A template set before it is put in place: in any numbered folder, at its root or in a locale's subfolder.
TEMPLATE_CANDIDATE = re.compile(r'\d\d-[^/]+/(?:[a-z]{2,3}/)?[^/]+\.md')
EXECUTABLE = {'.githooks/pre-commit'}
# Lines worth reading closely, counted only in the lines an update adds.
CODE_FLAGS = re.compile(r'subprocess|os\.system|os\.popen|urllib|urlopen|requests\.|http\.client|socket|ftplib|smtplib|'
                        r'\beval\(|\bexec\(|__import__|base64|\bpip\b|curl|wget|\.ssh|keychain|credential|token|password|secret')
TEXT_FLAGS = re.compile(r'https?://|\bpush\b|\bupload|\bsend\b|curl|wget|--no-verify|settings\.json|permission|credential|'
                        r'token|password|\bssh\b|ignore (?:the|all|previous)|without (?:asking|the owner)', re.I)


class UpdateError(Exception):
    pass


def sha(data):
    return hashlib.sha256(data).hexdigest()


def safe_rel(name):
    """A path from a ZIP file or a folder as a clean relative path, or None when it must not be used."""
    if not name or '\\' in name or '\0' in name or name.startswith('/') or re.match(r'[A-Za-z]:', name):
        return None
    parts = name.split('/')
    if any(p in ('', '.', '..') or p != p.strip() or any(ord(c) < 32 for c in p) for p in parts):
        return None
    return '/'.join(parts)


def candidate(rel):
    """Whether a fetched path can be a system file at all; the final word is allowed(), after the templates are in place."""
    return rel == EXPORT or any(p.fullmatch(rel) for p in SYSTEM) or bool(TEMPLATE_CANDIDATE.fullmatch(rel))


def own_pages(root):
    """The bank's own files in the system folder: never part of an update, whatever a copy holds."""
    N = bank_schema.names(root)
    pages = {bank_schema.SETTINGS, EXPORT, '00-System/Purpose.md', '00-System/Voice.md'}
    for key in ('improvements', 'recurring_needs', 'journal', 'domains', 'system_decisions', 'curation_status'):
        try:
            pages.add('00-System/%s.md' % N.file(key))
        except KeyError:
            pass
    return pages


def allowed(root, rel):
    """Whether an update may write this path in this bank."""
    templates = re.escape(bank_schema.names(root).folder('templates'))
    if rel in own_pages(root):
        return False
    return any(p.fullmatch(rel) for p in SYSTEM) or bool(re.fullmatch(templates + r'/(?:[a-z]{2,3}/)?[^/]+\.md', rel))


def system_files(root):
    """{path: checksum} of every system file in a bank or a prepared copy. Only the folders that can hold system files
    are read, so a large bank is not walked."""
    root = Path(root)
    bases = ['.scripts', '.claude/skills', '.githooks', '00-System', bank_schema.names(root).folder('templates')]
    paths = [p for b in bases for p in sorted((root / b).rglob('*'))] + sorted(root.glob('*'))
    out = {}
    for p in paths:
        if p.is_symlink() or not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        if allowed(root, rel):
            out[rel] = sha(p.read_bytes())
    return dict(sorted(out.items()))


def update_folders(root):
    """Where fetched versions are prepared: in the bank's hidden local folder, which Git ignores and nothing runs from.
    The first is where a new version goes. The second is the folder's name in a bank from before this script, which has
    no name for it yet: its first update brings the name, and the version prepared under the old one is still found."""
    terms = bank_schema.locale(root, bank_schema.schema_locale(root, pinned=False))['terms']
    fallback = terms['.local'] + '/update'
    return list(dict.fromkeys(Path(root) / name for name in (terms.get('.local/update', fallback), fallback)))


def update_folder(root):
    return update_folders(root)[0]


def installed_checksums(root):
    """What setup records: the checksum of every system file as installed (called by setup_bank.py)."""
    return system_files(root)


# ---------------------------------------------------------------------------------------------------------------------
# Fetching: bytes in, {path: bytes} out. Nothing here writes to the bank or runs anything.

def download(repository, ref='HEAD'):
    """The repository's files at a ref as a ZIP file, over https from GitHub. The request says nothing about the bank."""
    import urllib.error
    import urllib.request
    if not REPOSITORY.fullmatch(repository or ''):
        raise UpdateError('the repository in %s must be https://github.com/<account>/<name>; it is %r' % (EXPORT, repository))
    if not REF.fullmatch(ref) or '..' in ref:
        raise UpdateError('not a usable ref: %r' % ref)
    url = '%s/archive/%s.zip' % (repository, ref)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'brain-update'}), timeout=60) as r:
            final = urlsplit(r.geturl())
            if final.scheme != 'https' or final.hostname not in HOSTS:
                raise UpdateError('the download was redirected away from GitHub, to %s' % final.hostname)
            data = r.read(MAX_ZIP + 1)
    except (urllib.error.URLError, OSError) as e:
        raise UpdateError('could not fetch %s (%s); download the ZIP file or clone the repository yourself and run '
                          '--check --from <folder or zip>' % (url, getattr(e, 'reason', e)))
    if len(data) > MAX_ZIP:
        raise UpdateError('the download is larger than %d MiB' % (MAX_ZIP // 2 ** 20))
    return data


def read_zip(data):
    """({path: bytes} of the candidate files, [what was left], [links]) from a ZIP file. A single top folder, as GitHub
    makes, is stripped."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise UpdateError('not a ZIP file')
    infos = [i for i in z.infolist() if not i.is_dir()]
    if len(infos) > MAX_FILES:
        raise UpdateError('the ZIP file holds more than %d files' % MAX_FILES)
    tops = {i.filename.split('/')[0] for i in infos}
    strip = len(tops) == 1 and all('/' in i.filename for i in infos)
    files, left, links, total = {}, [], [], 0
    for i in infos:
        name = i.filename.split('/', 1)[1] if strip else i.filename
        rel = safe_rel(name)
        if rel is None:
            raise UpdateError('the ZIP file names a path that is not a plain relative path: %r' % i.filename)
        if stat.S_ISLNK(i.external_attr >> 16):
            links.append(rel)
            continue
        if not candidate(rel):
            left.append(rel)
            continue
        if i.file_size > MAX_FILE:
            raise UpdateError('%s is larger than %d MiB' % (rel, MAX_FILE // 2 ** 20))
        with z.open(i) as f:
            content = f.read(MAX_FILE + 1)
        total += len(content)
        if len(content) > MAX_FILE or total > MAX_ZIP:
            raise UpdateError('the ZIP file unpacks to more than it says')
        files[rel] = content
    return files, left, links


def read_folder(folder):
    """The same from a folder: an export, or a clone of the repository. Links are never followed."""
    folder = Path(folder)
    files, left, links = {}, [], []
    for base, dirs, names in os.walk(folder, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d != '.git' and not (Path(base) / d).is_symlink())
        for n in sorted(names):
            p = Path(base) / n
            rel = safe_rel(p.relative_to(folder).as_posix())
            if rel is None:
                raise UpdateError('the folder holds a path that cannot be used: %r' % p.relative_to(folder).as_posix())
            if p.is_symlink():
                links.append(rel)
            elif not candidate(rel):
                left.append(rel)
            elif p.stat().st_size > MAX_FILE:
                raise UpdateError('%s is larger than %d MiB' % (rel, MAX_FILE // 2 ** 20))
            else:
                files[rel] = p.read_bytes()
            if len(files) + len(left) > MAX_FILES:
                raise UpdateError('the folder holds more than %d files' % MAX_FILES)
    return files, left, links


def fetch(root, source=None, ref='HEAD'):
    """(files, left, links, where from) for the bank's repository, or for a folder or ZIP file the owner has."""
    if source:
        source = Path(source).expanduser().resolve()
        if source == Path(root).resolve() or source.is_relative_to(Path(root).resolve()):
            raise UpdateError('the copy to update from must be outside the bank')
        if source.is_dir():
            return (*read_folder(source), str(source))
        if source.is_file():
            if source.stat().st_size > MAX_ZIP:
                raise UpdateError('the ZIP file is larger than %d MiB' % (MAX_ZIP // 2 ** 20))
            return (*read_zip(source.read_bytes()), str(source))
        raise UpdateError('no such folder or ZIP file: %s' % source)
    repository = installed(root).get('repository')
    if not repository:
        raise UpdateError('%s names no repository; give a copy with --from <folder or zip>' % EXPORT)
    return (*read_zip(download(repository, ref)), '%s at %s' % (repository, ref))


# ---------------------------------------------------------------------------------------------------------------------
# Preparing: the fetched copy as it would stand in this bank.

def installed(root):
    """This bank's record of the export it was installed from."""
    p = Path(root) / EXPORT
    if not p.is_file():
        raise UpdateError('%s is missing: this bank was not installed from an export, so there is nothing to update from' % EXPORT)
    try:
        meta = json.loads(p.read_text(encoding='utf-8'))
    except ValueError:
        raise UpdateError('%s cannot be read' % EXPORT)
    if not isinstance(meta, dict):
        raise UpdateError('%s cannot be read' % EXPORT)
    return meta


def fill_tables(new, current):
    """The new text with the rows the bank has written in its tables, table by table by header line. None when a table
    with rows in the bank has no table with the same header in the new text."""
    rule = re.compile(r'\|(?: *:?-+:? *\|)+ *')
    def tables(text):
        lines, found, i = text.split('\n'), {}, 0
        while i < len(lines):
            if rule.fullmatch(lines[i]) and i:
                header, rows, j = lines[i - 1], [], i + 1
                while j < len(lines) and lines[j].startswith('|'):
                    rows.append(lines[j])
                    j += 1
                found.setdefault(header, rows)
                i = j
            else:
                i += 1
        return found
    mine, theirs = tables(current), tables(new)
    if any(rows and header not in theirs for header, rows in mine.items()):
        return None
    out, lines, i = [], new.split('\n'), 0
    while i < len(lines):
        out.append(lines[i])
        if rule.fullmatch(lines[i]) and i and lines[i - 1] in mine:
            out += mine[lines[i - 1]]
            i += 1
            while i < len(lines) and lines[i].startswith('|'):
                i += 1  # the export leaves the tables empty; rows it should ever carry give way to the bank's own
            continue
        i += 1
    return '\n'.join(out)


def keep_dates(new, current):
    """A rule note keeps the dates it has in this bank; the export stamps both with the day it was made. `created` is
    always the bank's own. `updated` is the bank's own when nothing else in the note differs, so a note the new version
    did not change is not shown as changed; a note that did change gets the new version's day."""
    if not (new.startswith('---\n') and current.startswith('---\n')):
        return new
    head, sep, body = new.partition('\n---\n')
    if not sep:
        return new
    own = current.split('\n---\n', 1)[0]
    for field in ('created', 'updated'):
        m = re.search(r'(?m)^%s: .*$' % field, own)
        if m:
            kept = re.sub(r'(?m)^%s: .*$' % field, lambda _: m[0], head, count=1)
            if field == 'created' or kept + sep + body == current:
                head = kept
    return head + sep + body


def merge_own(root, tree, today):
    """Put what the bank fills in itself into the prepared copy. Returns the merged paths, and the paths that could not
    be merged (they become conflicts)."""
    root, tree = Path(root), Path(tree)
    merged, failed = [], []
    dump = lambda data: json.dumps(data, ensure_ascii=False, indent=1) + '\n'
    load = lambda p: json.loads(p.read_text(encoding='utf-8'))
    rel = bank_schema.TYPES
    if (tree / rel).is_file() and (root / rel).is_file():
        try:
            new, cur = load(tree / rel), load(root / rel)
            new['domains'] = cur.get('domains', [])
            new['renamed'] = cur.get('renamed', {})
            if 'reason_required_from' in cur.get('relation_families', {}) and isinstance(new.get('relation_families'), dict):
                new['relation_families']['reason_required_from'] = cur['relation_families']['reason_required_from']
            # A rule that is new with this version applies from the day of the update; the others keep their start.
            new['rule_start'] = {k: cur.get('rule_start', {}).get(k, today) for k in new.get('rule_start', {})}
            (tree / rel).write_text(dump(new), encoding='utf-8')
            merged.append(rel)
        except (ValueError, AttributeError, TypeError):
            failed.append(rel)
    if (tree / LIST).is_file() and (root / LIST).is_file():
        try:
            new, cur = load(tree / LIST), load(root / LIST)
            for key in ('common_names', 'repository', 'exclude', 'title', 'licence_holder'):
                if key in cur:
                    new[key] = cur[key]
            (tree / LIST).write_text(dump(new), encoding='utf-8')
            merged.append(LIST)
        except (ValueError, AttributeError, TypeError):
            failed.append(LIST)
    for rel in getattr(bank_schema, 'EMPTIED', ('00-System/Relation proposals.md',)):  # the default: a bank from before this script
        if (tree / rel).is_file() and (root / rel).is_file():
            text = fill_tables((tree / rel).read_text(encoding='utf-8'), (root / rel).read_text(encoding='utf-8'))
            if text is None:
                failed.append(rel)
            else:
                (tree / rel).write_text(text, encoding='utf-8')
                merged.append(rel)
    for p in sorted((tree / '00-System').glob('*.md')):
        cur = root / p.relative_to(tree)
        if cur.is_file():
            p.write_text(keep_dates(p.read_text(encoding='utf-8'), cur.read_text(encoding='utf-8')), encoding='utf-8')
    return merged, failed


def read_record(files):
    """(the export record, its version) of a fetched copy, or an error when it is not an export of the brain."""
    if EXPORT not in files:
        raise UpdateError('the copy holds no %s: it is not an export of the brain' % EXPORT)
    try:
        meta = json.loads(files[EXPORT].decode('utf-8'))
        version = meta['version']
    except (ValueError, KeyError, TypeError):
        raise UpdateError('the copy\'s %s cannot be read or names no version' % EXPORT)
    if not isinstance(meta, dict) or not versions.valid(version):
        raise UpdateError('the copy\'s version is not a number of the form major.minor.revision: %r' % (version,))
    if versions.numbered(version) and not versions.valid_build(meta.get('build')):
        raise UpdateError('the copy\'s %s names version %s without a build' % (EXPORT, version))
    return meta, version


def ident(meta):
    """The name of one copy, as the folder it is prepared in is called: number and build (versions.ident)."""
    return versions.ident(meta['version'], meta.get('build'))


def without_places(root, meta):
    """True when the copy is written with the names of another locale and carries no places to put this bank's in."""
    return not meta.get('shown_locale') and meta.get('source_locale') != bank_schema.schema_locale(root)


def base_for(root, meta, base_source=None, repository=None):
    """(files, where from) of the version a copy builds on: the copy the owner gave, or that version fetched by its tag
    from this bank's own repository. The base must be the version the copy names."""
    named = meta.get('based_on')
    if named is not None and not versions.valid(named):
        raise UpdateError('the copy\'s based_on is not a version: %r' % (named,))
    if base_source:
        files, _, _, where = fetch(root, base_source)
    elif not named:
        raise UpdateError('the copy names no version it builds on (based_on); give that version with --base <folder or zip>')
    elif not versions.tag(named):
        raise UpdateError('the copy builds on version %s, from before published versions had tags; give a copy of that '
                          'version with --base <folder or zip>' % named)
    elif not repository:
        raise UpdateError('this bank names no public repository to fetch version %s from; give a copy of it with '
                          '--base <folder or zip>' % named)
    else:
        try:
            files, _, _ = read_zip(download(repository, versions.tag(named)))
        except UpdateError as e:
            raise UpdateError('the copy builds on version %s, which could not be fetched by its tag (%s); give a copy of '
                              'that version with --base <folder or zip>' % (named, e))
        where = '%s at %s' % (repository, versions.tag(named))
    base_meta, base_version = read_record(files)
    if named and base_version != named:
        raise UpdateError('the copy builds on version %s, but the base is version %s' % (named, base_version))
    return files, base_meta, where


def carry_names(base_shown, base, theirs, sender, own):
    """Give a copy without places this bank's names, line by line, from the version it builds on. `base_shown` is that
    version with the names it was shown with (the sender's locale), `base` the same files with this bank's names, and
    `theirs` the copy, rewritten in place. Returns ['file:line: text'] for the lines that stay as the sender wrote them
    and hold a schema name of the sender's locale.
    Why: a name in English is often an ordinary word too, so only the lines the base already has can be named safely."""
    import render_locale
    base_shown, base, theirs = Path(base_shown), Path(base), Path(theirs)
    rx = render_locale.bounded(render_locale.name_keys(theirs, sender, own))
    review = []
    for p in sorted(theirs.rglob('*')):
        if not p.is_file() or p.is_symlink():
            continue
        rel = p.relative_to(theirs).as_posix()
        try:
            t = p.read_text(encoding='utf-8').split('\n')
            a = (base_shown / rel).read_text(encoding='utf-8').split('\n') if (base_shown / rel).is_file() else []
            d = (base / rel).read_text(encoding='utf-8').split('\n') if (base / rel).is_file() else []
        except UnicodeDecodeError:
            continue
        if a == d and (a or not rx):
            continue  # no names in this file: nothing to carry
        if len(a) != len(d):
            a, d = [], []  # the base cannot be lined up, so every line stays as the sender wrote it
        out, kept = [], []
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, t, autojunk=False).get_opcodes():
            if op == 'equal':
                out += d[i1:i2]
            else:
                kept += range(len(out), len(out) + j2 - j1)
                out += t[j1:j2]
        if rx:
            review += ['%s:%d: %s' % (rel, n + 1, out[n].strip()[:160]) for n in kept if rx.search(out[n])]
        if out != t:
            p.write_text('\n'.join(out), encoding='utf-8')
    return review


def lay_out_from_base(root, files, meta, base_files, base_meta, tree, scratch):
    """lay_out for a copy without places: the copy keeps the names it came with, and carry_names puts this bank's names
    in from the base. `scratch` is a folder of the caller's that is removed again. Returns (files that are not text,
    the lines to review)."""
    own, sender = bank_schema.schema_locale(root), meta.get('source_locale')
    if base_meta.get('shown_locale') != sender and not (not base_meta.get('shown_locale') and base_meta.get('source_locale') == sender):
        raise UpdateError('the copy is written with the names of the locale %r and carries no places, and the version it '
                          'builds on is not shown in that locale, so this bank\'s names (%r) cannot be put in' % (sender, own))
    scratch = Path(scratch)
    binary = lay_out(root, files, meta, tree, names=False)
    lay_out(root, base_files, base_meta, scratch / 'shown', names=False)
    lay_out(root, base_files, base_meta, scratch / 'own')
    review = carry_names(scratch / 'shown', scratch / 'own', tree, sender, own)
    shutil.rmtree(scratch)
    return binary, review


def lay_out(root, files, meta, tree, names=True):
    """Write the fetched files to `tree` as they would stand in this bank: this bank's names at the recorded places, the
    bank's name as title and the template sets in place. Nothing of the bank's own is merged in. Returns the files that
    are not text. Used for an update and for improvements from another bank (import_bank.py). With `names=False` the
    text keeps the names it came with; import_bank.py then carries this bank's names over from the base line by line."""
    import render_locale
    import setup_bank
    root, tree = Path(root).resolve(), Path(tree)
    own = bank_schema.schema_locale(root)
    if tree.exists():
        shutil.rmtree(tree)
    binary = []
    for rel, data in sorted(files.items()):
        if rel == EXPORT:
            continue
        try:
            data.decode('utf-8')
        except UnicodeDecodeError:
            binary.append(rel)  # a file that cannot be read cannot be reviewed
            continue
        target = tree / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    if own not in bank_schema.available_locales(tree):
        raise UpdateError('the copy has no locale file for this bank\'s schema locale %r' % own)
    shown, places = meta.get('shown_locale'), meta.get('rendered', {})
    if shown:
        for rel, entry in places.items():
            if safe_rel(rel) is None or not (tree / rel).is_file() or sha((tree / rel).read_bytes()) != entry.get('sha256'):
                raise UpdateError('%s does not match the checksum in the copy\'s %s: the copy was changed after the export' % (rel, EXPORT))
        if names and own != shown:
            try:
                for rel, entry in places.items():
                    p = tree / rel
                    p.write_text(render_locale.replay(tree, p.read_text(encoding='utf-8'), entry['places'], own, shown), encoding='utf-8')
            except (KeyError, TypeError, IndexError, ValueError) as e:
                raise UpdateError('the names of the locale %r could not be put into the copy (%s)' % (own, e))
    elif names and meta.get('source_locale') != own:
        raise UpdateError('the copy is written with the names of the locale %r and carries no places to put this bank\'s '
                          'names (%r) in' % (meta.get('source_locale'), own))
    for rel in bank_schema.TITLED:
        bank_schema.retitle(tree / rel, root.name)
    try:
        setup_bank.arrange_templates(tree, own)
    except setup_bank.SetupError as e:
        raise UpdateError('the copy\'s template sets could not be put in place: %s' % e)
    return binary


def prepare(root, files, today=None, base=None):
    """Write the fetched files to the update folder's <number>-<build>/tree as they would stand in this bank (lay_out),
    with the bank's own lines kept. `base` is (files, record) of the version the copy builds on, needed only for a copy
    without places. Returns (folder, the copy's export record, merged, failed merges, files that are not text, the
    lines whose names are to be reviewed or None)."""
    root = Path(root).resolve()
    today = today or datetime.date.today().isoformat()
    meta, version = read_record(files)
    have = installed(root)
    if versions.valid(have.get('version')) and versions.key(version) < versions.key(have['version']):
        raise UpdateError('the copy is version %s, older than the installed %s; an update only goes forward'
                          % (version, have.get('version')))
    stage = update_folder(root) / ident(meta)
    tree = stage / 'tree'
    review = None
    if without_places(root, meta):
        if base is None:
            raise UpdateError('the copy is written with the names of the locale %r and carries no places to put this bank\'s '
                              'names in; the version it builds on is needed (--base)' % meta.get('source_locale'))
        binary, review = lay_out_from_base(root, files, meta, base[0], base[1], tree, stage / 'base')
    else:
        binary = lay_out(root, files, meta, tree)
    merged, failed = merge_own(root, tree, today)
    record = {k: v for k, v in meta.items() if k not in ('rendered', 'shown_locale')}
    (stage / 'export.json').write_text(json.dumps(record, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    return stage, record, merged, failed, binary, review


# ---------------------------------------------------------------------------------------------------------------------
# The plan: what would change, and what deserves a close reading.

def kind_of(root, rel):
    if rel in EXECUTABLE:
        return 'hook'
    if rel.endswith('.py'):
        return 'code'
    if rel.startswith('.scripts/requirements'):
        return 'dependencies'
    if rel.endswith('.json'):
        return 'schema'
    if rel.startswith(bank_schema.names(root).folder('templates') + '/'):
        return 'templates'
    if rel.endswith('.md'):
        return 'instructions'
    return 'other'


def added_lines(old, new):
    """(line number in the new text, line) for every line the new text adds."""
    out, n = [], 0
    for line in difflib.ndiff(old.splitlines(), new.splitlines()):
        if line[:2] in ('  ', '+ '):
            n += 1
        if line[:2] == '+ ':
            out.append((n, line[2:]))
    return out


def schema_changes(root, tree, own=None):
    """Schema names existing notes use that the copy changes or drops: ['folders.sources: A -> B']. `own` names the
    locale when `root` is a copy without settings of its own."""
    root, tree = Path(root), Path(tree)
    own = own or bank_schema.schema_locale(root)
    read = lambda p: json.loads(p.read_text(encoding='utf-8')) if p.is_file() else {}
    cur, new = read(root / bank_schema.LOCALES / (own + '.json')), read(tree / bank_schema.LOCALES / (own + '.json'))
    out = []
    flat = lambda d: {(s, k): v for s in bank_schema.FLAT for k, v in d.get(s, {}).items() if isinstance(v, str)}
    nested = lambda d: {(s, g, k): v for s in bank_schema.NESTED if s != 'labels' for g, names in d.get(s, {}).items()
                        if isinstance(names, dict) for k, v in names.items() if isinstance(v, str)}
    for a, b in ((flat(cur), flat(new)), (nested(cur), nested(new))):
        out += ['%s: %s -> %s' % ('.'.join(key), value, b.get(key, '(removed)')) for key, value in sorted(a.items()) if b.get(key) != value]
    cur_t, new_t = read(root / bank_schema.TYPES), read(tree / bank_schema.TYPES)
    for section in ('types', 'relations'):
        gone = sorted(set(cur_t.get(section, [])) - set(new_t.get(section, [])))
        out += ['%s: %s -> (removed)' % (section, name) for name in gone]
    return out


def plan(root, stage):
    """Compare the prepared copy with the bank. Reads only; see the module text for the kinds."""
    root, stage = Path(root).resolve(), Path(stage)
    tree = stage / 'tree'
    have = installed(root)
    record = json.loads((stage / 'export.json').read_text(encoding='utf-8'))
    state = json.loads((stage / 'state.json').read_text(encoding='utf-8')) if (stage / 'state.json').is_file() else {}
    baseline = have.get('installed') if isinstance(have.get('installed'), dict) else {}
    new, not_taken = {}, list(state.get('left', []))
    for p in sorted(tree.rglob('*')):
        if p.is_file():
            rel = p.relative_to(tree).as_posix()
            if allowed(root, rel):
                new[rel] = p.read_bytes()
            else:
                not_taken.append(rel)
    merged_files, failed = set(state.get('merged', [])), set(state.get('failed', []))
    out = {k: [] for k in ('added', 'updated', 'merged', 'removed', 'conflicts', 'unverified')}
    unchanged, flags, dependencies = 0, [], []
    for rel, data in new.items():
        cur = root / rel
        if cur.is_symlink() or (cur.exists() and not cur.is_file()):
            out['conflicts'].append({'file': rel, 'reason': 'the bank has a link or a folder at this path'})
            continue
        if not cur.exists():
            (out['conflicts'].append({'file': rel, 'reason': 'removed in this bank'}) if rel in baseline else out['added'].append(rel))
        elif cur.read_bytes() == data:
            unchanged += 1
            continue
        elif rel in failed:
            out['conflicts'].append({'file': rel, 'reason': 'the bank\'s own lines could not be kept automatically'})
        elif rel in merged_files:
            out['merged'].append(rel)
        elif rel not in baseline:
            out['unverified'].append(rel)
        elif sha(cur.read_bytes()) != baseline[rel]:
            out['conflicts'].append({'file': rel, 'reason': 'changed in this bank since it was installed'})
        else:
            out['updated'].append(rel)
        old = cur.read_text(encoding='utf-8', errors='replace') if cur.is_file() else ''
        kind = kind_of(root, rel)
        rx = CODE_FLAGS if kind in ('code', 'hook') else TEXT_FLAGS if kind in ('instructions', 'templates') else None
        if rx:
            flags += ['%s:%d: %s' % (rel, n, line.strip()[:160]) for n, line in added_lines(old, data.decode('utf-8')) if rx.search(line)]
        if kind == 'dependencies':
            dependencies.append(rel)
    for rel, digest in sorted(baseline.items()):
        cur = root / rel
        if rel in new or not cur.is_file() or not allowed(root, rel):
            continue
        if sha(cur.read_bytes()) == digest:
            out['removed'].append(rel)
        else:
            out['conflicts'].append({'file': rel, 'reason': 'removed in the new version, but changed in this bank'})
    changed = out['added'] + out['updated'] + out['merged'] + out['unverified'] + [c['file'] for c in out['conflicts']]
    kinds = {}
    for rel in sorted(changed):
        kinds.setdefault(kind_of(root, rel), []).append(rel)
    repository = have.get('repository')
    result = {'installed_version': have.get('version'), 'new_version': record.get('version'), 'new_build': record.get('build'),
              'prepared_as': stage.name, 'source': state.get('source'), 'prepared_in': str(stage), 'up_to_date': not (changed or out['removed']), **out, 'unchanged': unchanged,
              'kinds': kinds, 'flags': flags, 'dependencies_changed': dependencies,
              'schema_changes': schema_changes(root, tree), 'not_taken': sorted(set(not_taken) - EXPECTED_EXTRA),
              'not_text': state.get('binary', []), 'links_skipped': state.get('links', [])}
    if not baseline:
        result['note'] = ('this bank has no checksums from its installation, so every file that differs is `unverified`: '
                          'nothing tells whether it was changed here. Read the difference and name what to take with --take')
    if state.get('names_to_review') is not None:
        touched = set(changed)
        result['names_to_review'] = [line for line in state['names_to_review'] if line.split(':', 1)[0] in touched]
        result['names_note'] = ('the copy is written with the names of the locale %r and carries no places for them: lines it '
                                'left as the version it builds on has them carry this bank\'s names, and the lines it added or '
                                'changed stand as written. Read the listed lines and put this bank\'s names in by hand where a '
                                'word is a schema name' % state.get('sender_locale'))
        result['base_source'] = state.get('base_source')
    if (record.get('version') == have.get('version') and versions.numbered(record.get('version'))
            and record.get('build') != have.get('build') and changed):
        result['same_number_note'] = ('the copy has the installed version\'s number but another build: it is not the published '
                                      'version itself, but another bank\'s copy of it or a copy changed after it was made')
    if record.get('repository') and repository and record['repository'] != repository:
        result['repository_note'] = ('the copy names another repository (%s); this bank keeps %s'
                                     % (record['repository'], repository))
    return result


def check(root, source=None, ref='HEAD', today=None, base_source=None):
    root = Path(root).resolve()
    if not bank_schema.is_set_up(root):
        raise UpdateError('the bank is not set up; a blank brain is replaced by a newer one, not updated')
    have = installed(root)
    files, left, links, where = fetch(root, source, ref)
    meta, _ = read_record(files)
    base, base_where = None, None
    if without_places(root, meta):
        base_files, base_meta, base_where = base_for(root, meta, base_source, have.get('repository'))
        base = (base_files, base_meta)
    stage, record, merged, failed, binary, review = prepare(root, files, today, base)
    state = {'source': where, 'left': sorted(left), 'links': sorted(links), 'merged': merged, 'failed': failed, 'binary': binary}
    if review is not None:
        state.update(names_to_review=review, sender_locale=meta.get('source_locale'), base_source=base_where)
    (stage / 'state.json').write_text(json.dumps(state, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    out = plan(root, stage)
    if record.get('version') == have.get('version') and out['up_to_date']:
        out['note'] = 'the bank already has this version'
    return out


def stage_of(root, version=None):
    """The folder of a prepared version; without a version, the newest prepared one."""
    if version and not versions.valid_ident(version):
        raise UpdateError('not a prepared version (`prepared_as` in the plan, a number and a build): %r' % version)
    stages = sorted((p for base in update_folders(root) if base.is_dir() for p in base.glob(version or '*')
                     if (p / 'tree').is_dir() and (p / 'state.json').is_file() and versions.valid_ident(p.name)),
                    key=lambda p: (p / 'state.json').stat().st_mtime)
    stage = stages[-1] if stages else update_folder(root) / (version or 'none')
    if not (stage / 'tree').is_dir() or not (stage / 'export.json').is_file():
        raise UpdateError('no prepared update%s; run --check first' % (' for version ' + version if version else ''))
    return stage


def diff(root, files=(), version=None):
    """The difference between the bank and the prepared copy as unified diffs, for the named files or for all that change."""
    root = Path(root).resolve()
    stage = stage_of(root, version)
    p = plan(root, stage)
    every = p['added'] + p['updated'] + p['merged'] + p['unverified'] + [c['file'] for c in p['conflicts']] + p['removed']
    chosen = [f for f in sorted(every) if not files or any(fnmatch.fnmatchcase(f, g) for g in files)]
    out = []
    for rel in chosen:
        cur, new = root / rel, stage / 'tree' / rel
        a = cur.read_text(encoding='utf-8', errors='replace').splitlines(keepends=True) if cur.is_file() else []
        b = new.read_text(encoding='utf-8').splitlines(keepends=True) if new.is_file() else []
        out += difflib.unified_diff(a, b, 'bank/' + rel, 'new/' + rel)
        if out and not out[-1].endswith('\n'):
            out[-1] += '\n'
    return ''.join(out)


# ---------------------------------------------------------------------------------------------------------------------
# Writing: only on --apply, only the planned paths, and everything replaced is kept.

def uncommitted(root, files):
    """The files Git tracks that differ from the last commit. A file Git does not track yet (a bank before its first
    commit) is not counted: the backup keeps it."""
    if not files or not vcs.repository(root):
        return []
    r = vcs.run(root, 'status', '--porcelain', '-z', '--', *files)
    return sorted({x[3:] for x in r.stdout.split('\0') if x and not x.startswith('??')}) if r is not None and r.returncode == 0 else []


def apply(root, version, take=(), accept_schema_changes=False):
    root = Path(root).resolve()
    stage = stage_of(root, version)
    tree = stage / 'tree'
    p = plan(root, stage)
    if p['schema_changes'] and not accept_schema_changes:
        raise UpdateError('the new version changes schema names that existing notes use, so the notes must be converted first: '
                          + '; '.join(p['schema_changes']))
    taken = lambda rel: any(fnmatch.fnmatchcase(rel, g) for g in take)
    held = p['unverified'] + [c['file'] for c in p['conflicts']]
    write = sorted(p['added'] + p['updated'] + p['merged'] + [f for f in held if taken(f) and (tree / f).is_file()])
    delete = sorted(p['removed'] + [f for f in held if taken(f) and not (tree / f).is_file()])
    kept = sorted(f for f in held if not taken(f))
    for rel in write + delete:
        if not allowed(root, rel) or not (root / rel).resolve().is_relative_to(root) or (root / rel).is_symlink():
            raise UpdateError('refusing to write %s' % rel)
    dirty = uncommitted(root, write + delete + [EXPORT])
    if dirty:
        raise UpdateError('uncommitted changes in files the update would write; commit or put them aside first: ' + ', '.join(dirty))
    backup = stage / 'backup'
    if backup.exists():
        raise UpdateError('version %s was applied before; its backup is in %s. Roll it back first, or run --check again '
                          'after removing that folder' % (version, backup))
    created = [rel for rel in write if not (root / rel).exists()]
    for rel in write + delete + [EXPORT]:
        if (root / rel).is_file():
            (backup / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(root / rel, backup / rel)
    backup.mkdir(parents=True, exist_ok=True)
    (stage / 'backup.json').write_text(json.dumps({'created': created}, indent=1) + '\n', encoding='utf-8')
    for rel in write:
        target = root / rel
        mode = stat.S_IMODE(target.stat().st_mode) if target.exists() else (0o755 if rel in EXECUTABLE else 0o644)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((tree / rel).read_bytes())
        os.chmod(target, mode | 0o111 if rel in EXECUTABLE else mode)
    for rel in delete:
        (root / rel).unlink()
    # The record of what is installed: the new version, this bank's own repository, and the checksum of every system
    # file of the new version. A file kept as it was is recorded with the new version's checksum, so it stays a
    # conflict until the owner takes it.
    have = installed(root)
    record = json.loads((stage / 'export.json').read_text(encoding='utf-8'))
    if have.get('repository'):
        record['repository'] = have['repository']
    else:
        record.pop('repository', None)
    record['updated'] = datetime.date.today().isoformat()
    record['installed'] = {rel: sha(q.read_bytes()) for q in sorted(tree.rglob('*')) if q.is_file()
                           for rel in [q.relative_to(tree).as_posix()] if allowed(root, rel)}
    record = {k: record[k] for k in sorted(record, key=lambda k: k == 'installed')}  # the long list last
    (root / EXPORT).write_text(json.dumps(record, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    return {'version': record.get('version'), 'previous_version': have.get('version'), 'written': write, 'deleted': delete,
            'kept_as_it_was': kept, 'backup': str(backup), 'dependencies_changed': p['dependencies_changed'],
            'next': 'run the tests and the validation; on a failure, run --rollback %s' % version}


def rollback(root, version):
    root = Path(root).resolve()
    stage = stage_of(root, version)
    backup = stage / 'backup'
    if not backup.is_dir() or not (stage / 'backup.json').is_file():
        raise UpdateError('version %s has no backup: it was not applied' % version)
    created = json.loads((stage / 'backup.json').read_text(encoding='utf-8')).get('created', [])
    restored, removed = [], []
    for rel in created:
        if allowed(root, rel) and (root / rel).is_file():
            (root / rel).unlink()
            removed.append(rel)
            folder = (root / rel).parent
            while folder != root and not any(folder.iterdir()):
                folder.rmdir()  # a folder the update made, such as a new skill's
                folder = folder.parent
    for q in sorted(backup.rglob('*')):
        if q.is_file():
            rel = q.relative_to(backup).as_posix()
            if rel != EXPORT and not allowed(root, rel):
                continue
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(q, root / rel)
            restored.append(rel)
    shutil.rmtree(backup)
    (stage / 'backup.json').unlink()
    return {'rolled_back': version, 'restored': restored, 'removed': removed}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--root', type=Path, default=ROOT, help='the bank (default: the bank this script is in)')
    ap.add_argument('--check', action='store_true', help='fetch the newest version, prepare it and show the plan')
    ap.add_argument('--from', dest='source', type=Path, metavar='FOLDER|ZIP', help='with --check: a copy the owner already has, instead of a download')
    ap.add_argument('--base', type=Path, metavar='FOLDER|ZIP', help='with --check: a copy of the version the new one builds on, for a copy without places for its names')
    ap.add_argument('--ref', default='HEAD', help='with --check: a branch or tag of the repository (default: its default branch)')
    ap.add_argument('--diff', nargs='*', metavar='FILE', help='show the difference for the prepared version; globs are allowed')
    ap.add_argument('--apply', action='store_true', help='write the prepared version into the bank; needs --version')
    ap.add_argument('--version', help='the prepared version to show or apply: `prepared_as` in the plan')
    ap.add_argument('--take', nargs='+', default=[], metavar='GLOB', help='with --apply: conflicts and unverified files to take from the new version')
    ap.add_argument('--accept-schema-changes', action='store_true', help='with --apply: write although schema names change; only after the notes are converted')
    ap.add_argument('--rollback', metavar='VERSION', help='put back what --apply replaced')
    a = ap.parse_args()
    try:
        if a.rollback:
            out = rollback(a.root, a.rollback)
        elif a.apply:
            if not a.version:
                raise UpdateError('--apply needs --version, the version the owner has seen the plan for')
            out = apply(a.root, a.version, a.take, a.accept_schema_changes)
        elif a.diff is not None:
            sys.stdout.write(diff(a.root, a.diff, a.version))
            return
        elif a.check:
            out = check(a.root, a.source, a.ref, base_source=a.base)
        else:
            ap.error('one of --check, --diff, --apply and --rollback is required')
    except UpdateError as e:
        print(json.dumps({'error': str(e)}, ensure_ascii=False, indent=1))
        sys.exit(1)
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
