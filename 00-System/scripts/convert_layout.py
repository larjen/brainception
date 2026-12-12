#!/usr/bin/env python3
"""Convert a bank from the layout before version 0.12 to the layout where 00-System/ holds the program and nothing else.

Before 0.12 the program lay in four places (`.scripts/`, `.githooks/`, a templates folder named by the locale, such as
`90-Templates/`, and the rule notes in `00-System/`), and the bank's own settings, pages and registers lay beside the
rule notes in `00-System/`. From 0.12 the program is `00-System/` (scripts, hooks, schema, templates, the type registry
and the rule notes) with the skills, and everything that is the bank's own outside the notes is in `03-Bank/`.

This script moves the files of a bank that is set up, and nothing else. It is run from a copy of the new version, on the
old bank, before the update:

  python3 <new copy>/00-System/scripts/convert_layout.py --root <bank>            # the plan as JSON; changes nothing
  python3 <new copy>/00-System/scripts/convert_layout.py --root <bank> --apply    # carry it out

What it does:

- moves `.scripts/` to `00-System/scripts/`, `.githooks/` to `00-System/hooks/` and the old templates folder to
  `00-System/templates/`, with everything in them;
- moves out of `00-System/` into `03-Bank/` everything that is not program. Program is decided by a fixed rule, not by a
  list of the owner's files: `scripts/`, `hooks/`, `schema/`, `templates/`, `types.json`, `export.json` and the rule
  notes the bank's own export list names under `include`. Every other file and folder at the top of `00-System/` is
  the bank's own and moves, also one this script has never heard of;
- rewrites the paths that are keys in `00-System/export.json` (the checksums recorded at installation), so the update
  still tells a file the owner changed from one that is as it came;
- with Git: moves with `git mv`, so history follows the files, and sets `core.hooksPath` to `00-System/hooks` when it
  was `.githooks`; any other value is reported and left;
- in the bank's front page `README.md`, the owner's `Purpose.md` and `Voice.md` and the generated pages in the
  overviews folder: writes `00-System/scripts/` where a command names `.scripts/`. The generated pages need it because
  each generator finds its own block by that line and would otherwise add a second one;
- in `README.md` and in the pages it moved: points a Markdown link by path at the same file where it lies now, when
  the link's target or the page itself was moved. Wikilinks by name need no change;
- changes no other text. Other files that still name an old path are counted per folder and left as they are: they are
  the owner's notes and the bank's history. Hidden folders are not counted.

It refuses, and changes nothing, when the bank is not set up, when a destination already holds another file, and, with
Git, when a file it would move has uncommitted changes (`--allow-dirty` moves them all the same). A bank that is already
converted is reported as such. It deletes nothing; a file that already lies at its destination with the same content is
left where it was and named.

It does not bring the new program: after the conversion the bank still holds the old scripts, now in a folder they do
not work from. Run none of them. The next step is the update, run from the new copy:

  python3 <new copy>/00-System/scripts/update_bank.py --root <bank> --check --from <new copy>

Why: the old scripts find the bank from their own place, so they cannot move themselves, and a bank must not be left
with half of each layout.

Python 3.9 and the standard library only, and no module of the bank: it runs before the bank's own scripts work.
"""
import argparse
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

SYSTEM = '00-System'
BANK = '03-Bank'
SCRIPTS, HOOKS, TEMPLATES = SYSTEM + '/scripts', SYSTEM + '/hooks', SYSTEM + '/templates'
OLD_SCRIPTS, OLD_HOOKS = '.scripts', '.githooks'
SETTINGS = 'bank.json'
EXPORT = SYSTEM + '/export.json'
# The program at the top of 00-System/, besides the rule notes the export list names.
PROGRAM = {'scripts', 'hooks', 'schema', 'templates', 'types.json', 'export.json'}
# The owner's pages whose commands are brought up to date, by name, wherever they lie after the moves.
COMMAND_PAGES = ('Purpose.md', 'Voice.md')
OLD_COMMAND = re.compile(r'(?<![\w/.-])\.scripts/')
TEXT_SUFFIXES = {'.md', '.txt', '.json', '.yaml', '.yml'}
MAX_TEXT = 5 * 2 ** 20


class ConvertError(Exception):
    pass


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        raise ConvertError('%s cannot be read: %s' % (path, e))


def read_text(path):
    """A file's text with its line endings as they are: the bank's hashes promise unchanged bytes."""
    with open(path, encoding='utf-8', newline='') as f:
        return f.read()


def write_text(path, text):
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write(text)


def git(root, *args):
    """A Git command in the bank, or None when Git is not installed."""
    try:
        return subprocess.run(['git', '-C', str(root), *args], capture_output=True, text=True, encoding='utf-8')
    except OSError:
        return None


def work_tree(root):
    """True when the bank is a Git work tree with the bank's folder as its top."""
    r = git(root, 'rev-parse', '--show-toplevel')
    if r is None or r.returncode:
        return False
    try:
        return Path(r.stdout.strip()).resolve() == Path(root).resolve()
    except OSError:
        return False


def settings(root):
    """The bank's settings, from the old place or the new one; None when the bank is not set up."""
    for rel in (SYSTEM + '/' + SETTINGS, BANK + '/' + SETTINGS):
        if (root / rel).is_file():
            data = read_json(root / rel)
            if not isinstance(data, dict):
                raise ConvertError('%s is not a settings file' % rel)
            return data
    return None


def old_folders(root, own):
    """(the templates folder, the overviews folder) the bank's locale file names; None for one it does not name (the
    new layout names no templates folder)."""
    locales = root / SYSTEM / 'schema'
    lang = own.get('schema_locale') or own.get('content_language') or 'en'
    path = locales / (lang + '.json')
    if not path.is_file():
        path = locales / 'en.json'
    if not path.is_file():
        return None, None
    folders = read_json(path).get('folders') or {}
    out = []
    for key in ('templates', 'overviews'):
        name = folders.get(key)
        if name is not None and (not isinstance(name, str) or not name or '/' in name or '\\' in name
                                 or name in ('.', '..', SYSTEM, BANK) or name.startswith('.')):
            raise ConvertError('the locale file names a %s folder that cannot be used: %r' % (key, name))
        out.append(name)
    return tuple(out)


LINK = re.compile(r'\]\((<[^<>\n]+>|[^()\s<>]+)\)')


def relinked(root, text, old, new, moves):
    """(text, changed links) with the Markdown links by path of a page pointed at where their targets lie after the
    moves. `old` and `new` are the page's own path before and after. Only a link to a file that exists is touched."""
    from urllib.parse import unquote
    changed = []

    def fix(m):
        raw = m[1]
        bare = raw[1:-1] if raw.startswith('<') else raw
        path, sep, anchor = bare.partition('#')
        if not path or re.match(r'[A-Za-z][A-Za-z0-9+.-]*:', path) or path.startswith('/'):
            return m[0]
        plain = path if raw.startswith('<') else unquote(path)
        target = os.path.normpath(os.path.join(os.path.dirname(old), plain)).replace(os.sep, '/')
        if target.startswith('..') or not (root / target).exists():
            return m[0]
        there = os.path.relpath(after(target, moves), os.path.dirname(new) or '.').replace(os.sep, '/')
        if there == os.path.normpath(plain).replace(os.sep, '/'):
            return m[0]
        shown = there if raw.startswith('<') else there.replace(' ', '%20')  # written as the page writes its other links
        changed.append('%s -> %s' % (path, shown))
        return '](%s)' % (('<%s%s%s>' if raw.startswith('<') else '%s%s%s') % (shown, sep, anchor))

    return LINK.sub(fix, text), changed


def rule_notes(root):
    """The patterns for the rule notes at the top of 00-System/, from `include` in the bank's own export list."""
    for rel in (OLD_SCRIPTS + '/export_list.json', SCRIPTS + '/export_list.json'):
        if (root / rel).is_file():
            include = read_json(root / rel).get('include')
            if not isinstance(include, list):
                raise ConvertError('%s has no `include` list' % rel)
            return rel, [g[len(SYSTEM) + 1:] for g in include
                         if isinstance(g, str) and g.startswith(SYSTEM + '/') and '/' not in g[len(SYSTEM) + 1:]]
    raise ConvertError('the bank has no export list (%s/export_list.json), which names its rule notes; without it the '
                       'program cannot be told from the bank\'s own files' % OLD_SCRIPTS)


def files_in(path):
    return sorted(p for p in path.rglob('*') if p.is_file() or p.is_symlink())


def same(a, b):
    return a.is_file() and b.is_file() and not a.is_symlink() and not b.is_symlink() and a.read_bytes() == b.read_bytes()


def moves_for(root, src, dst, kind, moves, left, problems):
    """Plan the move of one file or folder. A folder whose destination exists is moved file by file."""
    a, b = root / src, root / dst
    if not a.exists() and not a.is_symlink():
        return
    if not b.exists() and not b.is_symlink():
        moves.append({'from': src, 'to': dst, 'kind': kind, 'what': 'folder' if a.is_dir() and not a.is_symlink() else 'file'})
        return
    if a.is_dir() and not a.is_symlink() and b.is_dir() and not b.is_symlink():
        for f in files_in(a):
            rel = f.relative_to(a).as_posix()
            moves_for(root, src + '/' + rel, dst + '/' + rel, kind, moves, left, problems)
        return
    if same(a, b):
        left.append({'file': src, 'reason': 'the same file already lies at %s; this copy is left where it is' % dst})
    else:
        problems.append('%s cannot move to %s: something else is there already' % (src, dst))


def renamed_keys(record, prefixes):
    """The path-keyed parts of the export record with their keys at the new paths: {part: {old key: new key}}."""
    out = {}
    for part in ('installed', 'rendered'):
        table = record.get(part)
        if not isinstance(table, dict):
            continue
        change = {}
        for key in table:
            for old, new in prefixes:
                if isinstance(key, str) and key.startswith(old + '/'):
                    change[key] = new + key[len(old):]
                    break
        taken = set(table) - set(change)
        clash = sorted(k for k, v in change.items() if v in taken or list(change.values()).count(v) > 1)
        if clash:
            raise ConvertError('%s names both the old and the new path of: %s' % (EXPORT, ', '.join(clash)))
        if change:
            out[part] = change
    return out


def after(rel, moves):
    """Where a path lies once the moves are done."""
    for m in moves:
        if rel == m['from'] or rel.startswith(m['from'] + '/'):
            return m['to'] + rel[len(m['from']):]
    return rel


def still_named(root, moved_names, skip, moves, commands):
    """How many files outside the program still name an old path once the conversion is done, per top folder. `commands`
    holds the new text of the files the conversion changes. Reads only."""
    words = [OLD_SCRIPTS + '/', OLD_HOOKS + '/'] + [SYSTEM + '/' + n for n in moved_names] \
        + [SYSTEM + '/' + n.replace(' ', '%20') for n in moved_names if ' ' in n]
    rx = re.compile('|'.join(r'(?<![\w/.-])' + re.escape(w) if w.startswith('.') else re.escape(w) for w in words)) if words else None
    counts = {}
    if rx is None:
        return counts
    for base, dirs, names in os.walk(root):
        here = Path(base).relative_to(root).as_posix()
        dirs[:] = sorted(d for d in dirs if d != '.git' and (d if here == '.' else here + '/' + d) not in skip)
        for n in sorted(names):
            p = Path(base) / n
            rel = n if here == '.' else here + '/' + n
            if p.suffix.lower() not in TEXT_SUFFIXES or p.is_symlink() or rel in skip:
                continue
            try:
                if p.stat().st_size > MAX_TEXT:
                    continue
                if not rx.search(commands.get(after(rel, moves)) or p.read_text(encoding='utf-8')):
                    continue
            except (OSError, UnicodeDecodeError):
                continue
            rel = after(rel, moves)
            top = rel.split('/')[0] if '/' in rel else '(the bank folder itself)'
            counts[top] = counts.get(top, 0) + 1
    return dict(sorted(counts.items()))


def plan(root, allow_dirty=False):
    """Everything the conversion would do, and why it cannot when it cannot. Reads only."""
    root = Path(root).resolve()
    if not root.is_dir():
        raise ConvertError('%s is not a folder' % root)
    own = settings(root)
    if own is None:
        raise ConvertError('the bank is not set up (no %s in %s/ or %s/): a blank brain is not converted; '
                           'use the new copy instead of it' % (SETTINGS, SYSTEM, BANK))
    templates, overviews = old_folders(root, own)
    list_file, notes = rule_notes(root)
    moves, left, problems = [], [], []
    moves_for(root, OLD_SCRIPTS, SCRIPTS, 'program', moves, left, problems)
    moves_for(root, OLD_HOOKS, HOOKS, 'program', moves, left, problems)
    if templates:
        moves_for(root, templates, TEMPLATES, 'program', moves, left, problems)
    own_names = []
    system = root / SYSTEM
    for p in sorted(system.iterdir()) if system.is_dir() else []:
        if p.name in PROGRAM or any(fnmatch.fnmatchcase(p.name, g) for g in notes):
            continue
        own_names.append(p.name)
        moves_for(root, SYSTEM + '/' + p.name, BANK + '/' + p.name, 'own', moves, left, problems)
    prefixes = [(OLD_SCRIPTS, SCRIPTS), (OLD_HOOKS, HOOKS)] + ([(templates, TEMPLATES)] if templates else [])
    keys = renamed_keys(read_json(root / EXPORT), prefixes) if (root / EXPORT).is_file() else {}
    with_git = work_tree(root)
    config = None
    if with_git:
        r = git(root, 'config', '--get', 'core.hooksPath')
        value = r.stdout.strip() if r.returncode == 0 else None
        if value == OLD_HOOKS:
            config = {'core.hooksPath': {'from': value, 'to': HOOKS}}
        elif value != HOOKS:
            config = {'core.hooksPath': {'left_as': value, 'note': 'not %s, so it is left; the test gate before commits is on when it is %s'
                                                                 % (OLD_HOOKS, HOOKS)}}
        sources = [m['from'] for m in moves]
        if sources:
            r = git(root, 'status', '--porcelain', '-z', '--', *sources)
            if r.returncode:
                raise ConvertError('git status failed: ' + r.stderr.strip())
            dirty = sorted({x[3:] for x in r.stdout.split('\0') if x and not x.startswith('??')})
            if dirty and not allow_dirty:
                problems.append('uncommitted changes in files that would move; commit them first, or pass --allow-dirty: '
                                + ', '.join(dirty))
    # Text: commands in the front page, the owner's purpose and voice and the generated overviews; links by path in the
    # front page and the moved pages. Everything is worked out before the first move.
    command_pages = ['README.md'] + [d + '/' + n for d in (SYSTEM, BANK) for n in COMMAND_PAGES]
    if overviews and (root / overviews).is_dir():
        command_pages += [p.relative_to(root).as_posix() for p in sorted((root / overviews).rglob('*.md'))]
    link_pages = ['README.md']
    for m in moves:
        if m['kind'] == 'own':
            p = root / m['from']
            link_pages += [q.relative_to(root).as_posix() for q in ([p] if p.is_file() else sorted(p.rglob('*.md'))) if q.suffix == '.md']
    texts, new_texts = [], {}
    for rel in dict.fromkeys(command_pages + link_pages):
        p = root / rel
        if not p.is_file() or p.is_symlink():
            continue
        try:
            text = read_text(p)
        except UnicodeDecodeError:
            continue
        new, entry = text, {'file': after(rel, moves)}
        if rel in command_pages and OLD_COMMAND.search(new):
            entry['commands'] = '%d x %s/ -> %s/' % (len(OLD_COMMAND.findall(new)), OLD_SCRIPTS, SCRIPTS)
            new = OLD_COMMAND.sub(SCRIPTS + '/', new)
        if rel in link_pages:
            new, links = relinked(root, new, rel, entry['file'], moves)
            if links:
                entry['links'] = links
        if new != text:
            texts.append(entry)
            new_texts[entry['file']] = new
    program = {SCRIPTS, HOOKS, TEMPLATES, OLD_SCRIPTS, OLD_HOOKS, '.claude', '.agents', 'AGENTS.md', 'CLAUDE.md', SYSTEM + '/schema', EXPORT,
               SYSTEM + '/types.json'} | ({templates} if templates else set()) | {m['from'] for m in moves if m['kind'] == 'program'}
    program |= {SYSTEM + '/' + p.name for p in (sorted(system.iterdir()) if system.is_dir() else []) if p.name not in own_names}
    hidden = [p.name for p in root.iterdir() if p.is_dir() and p.name.startswith('.')]  # local work, the agent's settings, the hidden archive
    to_do = bool(moves or keys or texts or (config and 'to' in config.get('core.hooksPath', {})))
    out = {'bank': str(root), 'git': with_git, 'rule_notes_from': list_file, 'old_templates_folder': templates,
           'moves': moves, 'left_in_place': left,
           'export_record': {part: len(change) for part, change in keys.items()},
           'text_changes': texts, 'git_config': config, 'problems': problems,
           'still_naming_old_paths': still_named(root, own_names, program | set(hidden), moves, new_texts) if to_do else {},
           'own_names': own_names,
           'converted': not to_do}
    if not to_do:
        out['note'] = 'the bank already has the new layout; there is nothing to convert'
    return out, keys, new_texts


def move(root, m, with_git):
    a, b = root / m['from'], root / m['to']
    b.parent.mkdir(parents=True, exist_ok=True)
    if with_git:
        r = git(root, 'ls-files', '-z', '--', m['from'])
        if r.returncode:
            raise ConvertError('git ls-files failed: ' + r.stderr.strip())
        if r.stdout:
            # git mv renames the folder itself, so files in it that Git does not track move with it.
            r = git(root, 'mv', '--', m['from'], m['to'])
            if r.returncode:
                raise ConvertError('git mv %s %s failed: %s' % (m['from'], m['to'], r.stderr.strip()))
            return 'git mv'
    shutil.move(str(a), str(b))
    return 'moved'


def prune(root, folder):
    """Remove a folder the moves left empty; a folder that still holds anything is left."""
    p = root / folder
    if p.is_dir() and not p.is_symlink():
        for base, dirs, names in os.walk(p, topdown=False):
            if not names and not os.listdir(base):
                os.rmdir(base)


def apply(root, allow_dirty=False):
    root = Path(root).resolve()
    out, keys, new_texts = plan(root, allow_dirty)
    if out['problems']:
        raise ConvertError('; '.join(out['problems']))
    if out['converted']:
        return out
    with_git = out['git']
    done = []
    try:
        for m in out['moves']:
            m['how'] = move(root, m, with_git)
            done.append(m)
        # Folders that were moved file by file are empty now; nothing in them was deleted.
        for folder in [OLD_SCRIPTS, OLD_HOOKS, out['old_templates_folder']] + [SYSTEM + '/' + n for n in out['own_names']]:
            if folder:
                prune(root, folder)
        if keys:
            record = read_json(root / EXPORT)
            for part, change in keys.items():
                record[part] = {change.get(k, k): v for k, v in record[part].items()}
            write_text(root / EXPORT, json.dumps(record, ensure_ascii=False, indent=1) + '\n')
        for rel, text in new_texts.items():
            write_text(root / rel, text)
        change = (out['git_config'] or {}).get('core.hooksPath', {})
        if 'to' in change:
            r = git(root, 'config', 'core.hooksPath', change['to'])
            if r.returncode:
                raise ConvertError('git config core.hooksPath failed: ' + r.stderr.strip())
    except (ConvertError, OSError, shutil.Error) as e:
        raise ConvertError('%s. The conversion stopped part way: %d of %d moves were made (%s). Nothing was deleted; run '
                           'the script again to see what is left, or move those back'
                           % (e, len(done), len(out['moves']), ', '.join(m['from'] for m in done) or 'none'))
    out['applied'] = True
    to_add = ([EXPORT] if keys else []) + [t['file'] for t in out['text_changes']]
    hook_note = ''
    if with_git:
        r = git(root, 'diff', '--cached', '--name-only', '--diff-filter=ACMRD')
        if r.returncode == 0 and any(line.startswith(OLD_SCRIPTS + '/') for line in r.stdout.splitlines()):
            # Git is set not to show moves as moves, so the old hook would see deleted scripts and try to run a test
            # suite that is no longer where it looks.
            hook_note = 'Make that commit with `git -c diff.renames=true commit`, so the old hook sees the scripts as moved. '
    out['next'] = ('the bank now has the new layout and still the old program, which does not work from its new place: run '
                   'none of the bank\'s own scripts yet. %sThen take the new version, from the new copy: python3 <new copy>/%s/'
                   'update_bank.py --root <bank> --check --from <new copy>. Its plan names the schema names the new layout '
                   'drops (the templates folder and the curation paths under 00-System/); they are this conversion, so the '
                   'update is applied with --accept-schema-changes when it names nothing else'
                   % (('Commit the conversion on its own first: the moves are staged%s. %s'
                       % ((', and these changed files are added by name: ' + ', '.join(to_add)) if to_add else '', hook_note))
                      if with_git else '', SCRIPTS))
    return out


def main():
    ap = argparse.ArgumentParser(description='Convert a bank from the layout before 0.12 to the new one. Without --apply it only shows the plan.')
    ap.add_argument('--root', type=Path, required=True, help='the bank to convert')
    ap.add_argument('--apply', action='store_true', help='carry the plan out')
    ap.add_argument('--allow-dirty', action='store_true', help='with Git: move files although they have uncommitted changes')
    a = ap.parse_args()
    try:
        out = apply(a.root, a.allow_dirty) if a.apply else plan(a.root, a.allow_dirty)[0]
    except ConvertError as e:
        print(json.dumps({'error': str(e)}, ensure_ascii=False, indent=1))
        sys.exit(1)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    sys.exit(1 if out['problems'] else 0)


if __name__ == '__main__':
    if sys.stdout.encoding and sys.stdout.encoding.lower().replace('-', '') != 'utf8':
        sys.stdout.reconfigure(encoding='utf-8')
    main()
