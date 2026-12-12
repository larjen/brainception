#!/usr/bin/env python3
"""Set up a new bank from a blank one: settings, folders, templates, the owner's note and the bank's own pages.

A blank brain is the system layer alone (scripts, skills, rules, locale files and template sets), as an export
delivers it. Setup turns it into one owner's bank in one content language:

1. writes 03-Bank/bank.json (owner, content language, schema locale, optional Git remote); the schema follows the
   content language when a locale file exists for it, else English;
2. creates every folder in the schema locale, with .gitkeep so Git keeps the empty ones;
3. renders the system text (skills, rules, AGENTS.md) from the export's source locale to the schema locale; an export
   shown in English holds the places of the names in 00-System/export.json, and setup puts the names in the schema
   locale back at those places, puts the bank folder's name
   in the title of AGENTS.md and CLAUDE.md, and puts the template set in the schema locale at the root of the templates folder and every other set in a
   subfolder named after its locale, so the bank can export again in any language; export.json then gets the checksum
   of every system file as installed (`installed`), which update_bank.py uses to tell the owner's own changes apart;
4. creates the owner's person note and the bank's own pages (front page, purpose, voice, improvement register,
   recurring needs, journal, domains, system decisions) in the content language; the pages go in 03-Bank/ beside
   bank.json, and nothing of the owner's is written into 00-System/, which holds the program; a new bank starts without domains,
   and purpose and voice are written later with the owner;
5. creates the link .agents/skills -> ../.claude/skills (skipped with a note where the system allows no links, as
   Windows outside developer mode); when Git is installed, it runs git init when there is no repository, sets
   core.hooksPath to 00-System/hooks, renames origin to upstream when it is the public repository named in export.json (a
   bank cloned from it), and adds the remote as origin when one is given. Git is an option: without it the
   bank is set up all the same, without history, and `git` in the result is false;
6. writes the generated overviews and the navigation; an overview whose script the export left out is skipped.

It never overwrites a note or a page that exists, and it refuses a bank that is already set up. The one exception is the
README.md an export writes as the guide for the first start (its first line marks it): the bank's front page takes its place. A rendered file
(skills, rules, scripts, AGENTS.md and CLAUDE.md) that was changed after the export no longer matches its places, and
setup stops before the first write and names it; restore the file from the export, or set the bank up in the language the
export is shown in.
Everything that can be checked is checked before the first write: PyYAML and the modules setup uses, the template sets and the
paths in export.json. If setup still fails after bank.json is written, bank.json is removed again, so setup can run again.
It does not commit, push, create a GitHub repository or build the local environments; the skill set-up-bank does that
with the owner.
Why: setup must be safe to run in the wrong folder, and only the owner decides what leaves the machine.

  python3 00-System/scripts/setup_bank.py --owner "Name" --language en [--remote URL] [--root PATH] [--date YYYY-MM-DD]
  python3 00-System/scripts/setup_bank.py --folder-name "Name" [--root PATH]    # the folder name to propose; writes nothing

The proposed folder name is the owner's first name and the brain's title, e.g. `<first name>-brainception`: lower case, only
a-z, 0-9 and hyphens (æ, ø and å become ae, oe and aa; other accents are dropped), so it is safe on every operating
system and file system, also one that ignores case. The title is `title` in export.json or the export list, else `brain`.
Why: the folder's name becomes the bank's title, and the owner should recognise the bank as theirs.
"""
import explain_errors  # an error is explained in plain words above the traceback
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

import bank_schema
import vcs

SYSTEM_ROOT = Path(__file__).resolve().parents[2]
REQUIRED = ('00-System/scripts', '.claude/skills', bank_schema.TYPES, bank_schema.LOCALES, 'AGENTS.md')
# The bank's own pages: text key -> file key in the locale (None: the name is the same in every locale).
PAGES = {'improvements': 'improvements', 'recurring_needs': 'recurring_needs', 'journal': 'journal', 'domains': 'domains',
         'system_decisions': 'system_decisions', 'purpose': None, 'voice': None}
FIXED = {'purpose': 'Purpose', 'voice': 'Voice'}
GUIDE_MARK = '<!-- blank-brain-guide'  # the first line of the README an export writes (export_bank.py)
SENDERS_NOTE = 'CONTRIBUTION.md'  # export_bank.py --notes
GENERATORS = (['topic_overview.py'], ['browse_overviews.py'], ['opinion_overview.py'], ['project_overview.py'], ['career_overview.py'],
              ['navigation.py', '--all', '--apply', 'README.md'])
FILE_CHARS = '<>:"/\\|?*'


class SetupError(Exception):
    pass


def slug(s):
    s = bank_schema.letters(s.lower())
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode()
    return re.sub('[^a-z0-9]+', '-', s).strip('-')[:80]


def folder_name(owner_name, root=SYSTEM_ROOT):
    """The folder name to propose for the owner's bank: '<first name>-<title>', safe on every system (see the docstring)."""
    title = ''
    for rel, key in (('00-System/export.json', 'title'), ('00-System/scripts/export_list.json', 'title')):
        try:
            title = json.loads((Path(root) / rel).read_text(encoding='utf-8')).get(key) or ''
        except (OSError, ValueError, AttributeError):
            continue
        if title:
            break
    suffix = slug(title) or 'brain'
    first = slug((owner_name.split() or [''])[0])
    return (first + '-' + suffix if first and first != suffix else suffix)[:80]


def schema_for(root, language):
    """The schema locale for a content language: its own locale when one exists, else English."""
    return language if language in bank_schema.available_locales(root) else bank_schema.DEFAULT_LOCALE


def template_sets(root):
    """Where each locale's template set lies now: {locale: folder}. A set is found at the root of any locale's
    templates folder or in a subfolder named after its locale."""
    locs = {lang: bank_schema.locale(root, lang) for lang in bank_schema.available_locales(root)}
    home = root / bank_schema.TEMPLATES
    found = {}
    for lang, d in locs.items():
        prefix = d['files']['template'] + ' – '
        for place in (home / lang, home):
            if place.is_dir() and any(place.glob(prefix + '*.md')):
                found.setdefault(lang, place)
    return found


def template_moves(root, own):
    """The moves that put the schema locale's set at the templates folder's root and the others in <locale>/:
    [(locale, place, destination, files)]. Raises SetupError if a set is missing or a destination file exists."""
    sets = template_sets(root)
    if own not in sets:
        raise SetupError(f'no template set for the schema locale {own!r}')
    target = root / bank_schema.TEMPLATES
    moves = []
    for lang, place in sets.items():
        dest = target if lang == own else target / lang
        prefix = bank_schema.locale(root, lang)['files']['template'] + ' – '
        if place.resolve() == dest.resolve():
            continue
        files = sorted(place.glob(prefix + '*.md'))
        for f in files:
            if (dest / f.name).exists():
                raise SetupError(f'{(dest / f.name).relative_to(root)} exists already')
        moves.append((lang, place, dest, files))
    return moves


def arrange_templates(root, own):
    """Move the sets so the schema locale's set is at the templates folder's root and the others in <locale>/."""
    sets = template_sets(root)
    target = root / bank_schema.TEMPLATES
    moved = {}
    for lang, place, dest, files in template_moves(root, own):
        dest.mkdir(parents=True, exist_ok=True)
        for f in files:
            shutil.move(str(f), str(dest / f.name))
        moved[lang] = (place.relative_to(root).as_posix(), dest.relative_to(root).as_posix())
    # Remove folders the move left empty.
    for place in sorted({p for p in sets.values()}, key=lambda p: len(p.parts), reverse=True):
        while place != root and place.is_dir() and not any(place.iterdir()):
            place.rmdir()
            place = place.parent
    return {lang: (target if lang == own else target / lang).relative_to(root).as_posix() for lang in sets}, moved


def frontmatter(fields):
    lines = ['---']
    for k, v in fields.items():
        lines.append(f"{k}: '{v}'" if re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(v)) else f'{k}: {v}')
    return '\n'.join(lines + ['---', ''])


def write_new(path, text, written, skipped, root):
    rel = path.relative_to(root).as_posix()
    if path.exists():
        skipped.append(rel)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
    written.append(rel)


def git(root, *args):
    r = vcs.run(root, *args)
    if r is None:
        raise SetupError('git %s: Git is not installed' % ' '.join(args))
    return r


def setup(root, owner_name, language, remote=None, date=None, generators=True):
    root = Path(root).resolve()
    date = date or datetime.date.today().isoformat()
    owner_name = owner_name.strip()
    if bank_schema.is_set_up(root):
        raise SetupError(f'{bank_schema.SETTINGS} exists: the bank is already set up')
    missing = [p for p in REQUIRED if not (root / p).exists()]
    if missing:
        raise SetupError('not a blank brain; missing ' + ', '.join(missing))
    if not re.fullmatch(r'[a-z]{2,3}', language or ''):
        raise SetupError('the language must be a two- or three-letter code such as da or en')
    if not owner_name or any(c in FILE_CHARS for c in owner_name):
        raise SetupError('the owner\'s name must be non-empty and usable as a file name')
    if remote and not vcs.installed():
        raise SetupError('a remote needs Git, and Git is not installed; set the bank up without --remote, or install Git first')
    own = schema_for(root, language)
    export = root / '00-System/export.json'
    meta = json.loads(export.read_text(encoding='utf-8')) if export.exists() else {}
    schema_note = None
    if meta.get('source_locale') == bank_schema.DEFAULT_LOCALE and own != bank_schema.DEFAULT_LOCALE and 'rendered' not in meta:
        # An export from an English bank carries no places of names, and names cannot be rendered safely from English
        # (English names such as `text` or `topic` are also ordinary words). The schema then stays English.
        schema_note = ('this brain was exported from an English bank, so folders, field values and templates stay in English; '
                       'the content language is %s' % language)
        own = bank_schema.DEFAULT_LOCALE
    # Everything below is checked before bank.json is written, so a failed setup can run again.
    template_moves(root, own)
    try:
        import yaml  # noqa: F401
        import render_locale
    except ImportError as e:
        raise SetupError('a Python module is missing (%s): %s; then run setup again' % (e, explain_errors.YAML_MISSING))
    changed = []
    for rel, entry in meta.get('rendered', {}).items():
        if Path(rel).is_absolute() or '..' in Path(rel).parts or not (root / rel).resolve().is_relative_to(root):
            raise SetupError(f'export.json names a path outside the bank: {rel}')
        if not (root / rel).is_file() or hashlib.sha256((root / rel).read_bytes()).hexdigest() != entry.get('sha256'):
            changed.append(rel)
    if changed and own != meta.get('shown_locale'):
        raise SetupError('these files were changed after the export, so their names cannot be put back in %s: %s; restore '
                         'them from the export, or set the bank up in %s' % (own, ', '.join(changed), meta.get('shown_locale')))
    owner_id = 'person-' + slug(owner_name)
    if owner_id == 'person-':
        raise SetupError('the owner\'s name gives no id; write it with at least one Latin letter or digit')
    bank_schema.write_settings(root, owner_id, language, own, remote)
    try:
        out = _write(root, owner_name, owner_id, own, remote, date, generators, export, meta, render_locale)
        if schema_note:
            out['schema_note'] = schema_note
        return out
    except BaseException:
        (root / bank_schema.SETTINGS).unlink(missing_ok=True)  # the bank is not set up: let setup run again
        raise


def _write(root, owner_name, owner_id, own, remote, date, generators, export, meta, render_locale):
    N = bank_schema.names(root)
    written, skipped, folders = [], [], []

    for key, name in N.data['folders'].items():
        d = root / name
        if not d.exists():
            d.mkdir(parents=True)
            folders.append(name)
    # An exported bank names folders, files and values in its source locale; render the system text first.
    source = meta.get('source_locale')
    # An export shown in English carries the places of its names; they are put back in the bank's locale, never
    # rendered back from English by words.
    rendered = []
    shown = meta.pop('shown_locale', None)
    places = meta.pop('rendered', {})
    if shown:
        if own != shown:
            for rel, entry in places.items():
                p = root / rel
                p.write_text(render_locale.replay(root, p.read_text(encoding='utf-8'), entry['places'], own, shown), encoding='utf-8')
                rendered.append(rel)
    elif source and source != own and source in bank_schema.available_locales(root):
        rendered = [p.relative_to(root).as_posix() for p in render_locale.render_bank(root, source, own)]
    for rel in bank_schema.TITLED:
        bank_schema.retitle(root / rel, root.name)
    templates, moved = arrange_templates(root, own)
    if export.exists():
        # The checksum of every system file as installed, so a later update can tell a file the owner changed from one
        # that is as it came, and never overwrites the first kind (update_bank.py).
        import update_bank
        meta['installed'] = update_bank.installed_checksums(root)
        export.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    for name in folders:
        d = root / name
        if d.is_dir() and not any(d.iterdir()):
            (d / '.gitkeep').write_text('', encoding='utf-8')

    agent = N.value('values', 'agent', 'origin')
    generated = N.value('values', 'generated', 'method')
    person = frontmatter({'id': owner_id, 'type': 'person', 'kind': N.value('optional_kinds', 'owner', 'person'),
                          'origin': agent, 'method': generated, 'created': date, 'updated': date})
    write_new(root / N.folder('people') / f'{owner_name}.md',
              person + f'# {owner_name}\n\n' + N.text('setup_owner_body') + '\n', written, skipped, root)
    for key, fkey in PAGES.items():
        rel = '%s/%s.md' % (bank_schema.BANK, N.file(fkey) if fkey else FIXED[key])
        head = frontmatter({'id': bank_schema.page_id(N.text('setup_' + key + '_title')), 'type': 'system', 'origin': agent, 'method': generated,
                            'created': date, 'updated': date})
        body = N.text('setup_' + key, folder=N.folder('conversations') + '/' + N.sub('journal'))
        write_new(root / rel, head + f"# {N.text('setup_' + key + '_title')}\n\n" + body + '\n', written, skipped, root)
    readme = root / 'README.md'
    from_export = readme.is_file() and readme.read_text(encoding='utf-8').startswith(GUIDE_MARK)
    if from_export:
        readme.unlink()  # the export's guide for the first start; the bank's own front page takes its place
    write_new(root / 'README.md', N.text('setup_readme', title=root.name, owner=owner_name) + '\n', written, skipped, root)

    notes = []
    sent = root / SENDERS_NOTE
    if from_export and sent.is_file() and not sent.is_symlink():
        # A copy packed to hand improvements on carries the sender's note on them. It is about the sender's changes, not
        # a page of this bank, so it goes with the guide it came with; the ZIP file the copy came from still has it.
        sent.unlink()
        notes.append('%s, the sender\'s note on what was improved in this copy, was removed with the guide it came with; '
                     'the copy the bank was set up from still holds it' % SENDERS_NOTE)
    link = root / '.agents/skills'
    if not link.is_symlink() and not link.exists():
        link.parent.mkdir(exist_ok=True)
        try:
            os.symlink('../.claude/skills', link)
            written.append('.agents/skills')
        except OSError as e:
            # Windows allows links only in developer mode or as administrator; the bank works without it, and only
            # agents that look for skills in .agents/ miss them.
            notes.append('the link .agents/skills -> ../.claude/skills was not made (%s); agents that read .agents/ '
                         'find the skills in .claude/skills/' % e.strerror)
    with_git = vcs.installed()
    if not with_git:
        notes.append('Git is not installed, so the bank has no history: it works all the same, but a deleted file cannot '
                     'be fetched back from Git, checks cover the whole bank, and nightly maintenance and export need Git; '
                     'the bank can be put under Git later')
    if with_git and not (root / '.git').exists():
        r = git(root, 'init', '-q', '-b', 'main')
        if r.returncode:
            raise SetupError('git init failed: ' + r.stderr.strip())
    if with_git and (root / '00-System/hooks').is_dir():
        r = git(root, 'config', 'core.hooksPath', '00-System/hooks')
        if r.returncode:
            raise SetupError('git config core.hooksPath failed: ' + r.stderr.strip())
        # A bank unpacked from a ZIP file can have lost the hooks' executable bit, and Git then skips them with only a hint.
        for hook in sorted((root / '00-System/hooks').iterdir()):
            if hook.is_file() and not hook.is_symlink():
                hook.chmod(hook.stat().st_mode | 0o111)
    # A bank cloned from the brain's public repository: that repository is where updates come from, never where the
    # owner's notes go, so it is kept as upstream and origin is left for the owner's own remote.
    origin = git(root, 'remote', 'get-url', 'origin') if with_git else None
    if origin is not None and meta.get('repository') and not origin.returncode and same_repository(origin.stdout.strip(), meta['repository']):
        r = git(root, 'remote', 'rename', 'origin', 'upstream')
        if r.returncode:
            raise SetupError('git remote rename failed: ' + r.stderr.strip())
        notes.append('origin pointed to the public brain %s; it is now upstream, and nothing is pushed there'
                     % meta['repository'])
    if with_git and remote and git(root, 'remote', 'get-url', 'origin').returncode:
        r = git(root, 'remote', 'add', 'origin', remote)
        if r.returncode:
            raise SetupError('git remote add failed: ' + r.stderr.strip())

    ran = []
    if generators:
        for cmd in GENERATORS:
            if not (root / '00-System/scripts' / cmd[0]).is_file():
                continue  # a module the export left out; its overview is not made
            r = subprocess.run([sys.executable, str(root / '00-System/scripts' / cmd[0]), *cmd[1:]], cwd=root,
                               capture_output=True, text=True, encoding='utf-8')
            if r.returncode:
                raise SetupError(f'{cmd[0]} failed: ' + (r.stderr or r.stdout).strip()[-500:])
            ran.append(' '.join(cmd))
    return {'root': str(root), 'settings': bank_schema.settings(root), 'folders_created': folders,
            'templates': templates, 'templates_moved': moved, 'rendered': rendered, 'written': written, 'skipped': skipped,
            'generated': ran, 'git': with_git, 'notes': notes}


def same_repository(a, b):
    """Whether two Git URLs name the same repository: https and ssh forms, with or without .git, in any case."""
    norm = lambda u: re.sub(r'^(?:[a-z+]+://)?(?:[^@/]+@)?', '', u.strip()).replace(':', '/').removesuffix('/').removesuffix('.git').lower()
    return norm(a) == norm(b)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--owner', help="the owner's name, as it should stand on the person note")
    ap.add_argument('--language', help='content language as a code, e.g. da or en')
    ap.add_argument('--folder-name', metavar='NAME', help="print the folder name to propose for this owner's bank, and write nothing")
    ap.add_argument('--remote', help='Git remote the bank may push to (added as origin; setup never pushes)')
    ap.add_argument('--root', type=Path, default=SYSTEM_ROOT, help='the blank brain (default: the bank this script is in)')
    ap.add_argument('--date', help='date for the new notes (default: today)')
    a = ap.parse_args()
    if a.folder_name is not None:
        print(json.dumps({'folder': folder_name(a.folder_name, a.root)}, ensure_ascii=False, indent=1))
        return
    if not a.owner or not a.language:
        ap.error('--owner and --language are required')
    try:
        out = setup(a.root, a.owner, a.language, a.remote, a.date)
    except SetupError as e:
        print(json.dumps({'error': str(e)}, ensure_ascii=False, indent=1))
        sys.exit(1)
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
