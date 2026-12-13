#!/usr/bin/env python3
"""Scope checks to what a change can affect.

The changes are found with Git: everything changed, added, deleted or renamed in the working copy compared with HEAD,
or with a given commit (--since), plus files Git does not know yet. The program opens no notes to find them;
neighbour notes that link to a deleted or renamed file are found with `git grep`, which reads only the files that
contain the name.

If something that governs the whole check changes (the type registry, path registers, the deletion register or the
programs), full_required() returns true, and the full check runs. One governing file is read more closely: when
the register of shrunk attachments is the only governing change, and its change is nothing but new or changed entries
whose files and source notes are found, shrunk_entries() names those entries, and the check is scoped to them.
Only Python and Git.
"""
import json
import vcs
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)

ROOT = Path(__file__).resolve().parents[2]
# If one of these changes, any note can be affected; then the whole bank is checked.
GOVERNING = ('.system/types.json', term('00-Settings/curation') + '/', term('.history/deleted.json'), '.system/scripts/')
SHRUNK = term('00-Settings/curation/shrunk-attachments.json')  # the one governing file whose change can be scoped


def git(root, *args):
    r = vcs.run(root, *args)
    if r is None:
        raise RuntimeError('git ' + ' '.join(args) + ': Git is not installed')
    if r.returncode not in (0, 1):  # git grep returns 1 when nothing is found
        raise RuntimeError('git ' + ' '.join(args) + ': ' + r.stderr.strip())
    return r.stdout


def is_hidden(rel):
    return any(x.startswith('.') for x in Path(rel).parts)


def _notes_text(root):
    """(relative path, text) for every visible note: what git grep searches, for a bank without Git."""
    root = Path(root)
    for p in sorted(root.rglob('*.md')):
        rel = p.relative_to(root).as_posix()
        if is_hidden(rel):
            continue
        try:
            yield rel, p.read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue


def modifications(root=ROOT, since_value=None):
    """{'changed': {path}, 'deleted': {path}}: paths relative to the root. A rename counts as deleted + changed."""
    root = Path(root)
    ref = since_value or 'HEAD'
    if not since_value and not vcs.has_commit(root):
        ref = '4b825dc642cb6eb9a060e54bf8d69288fbee4904'  # Git's empty tree: before the first commit, everything staged is a change
    changed_paths, deleted_paths = set(), set()
    field_map = git(root, 'diff', '--name-status', '-z', '-M', ref).split('\0')
    i = 0
    while i < len(field_map) and field_map[i]:
        status = field_map[i]
        if status.startswith(('R', 'C')):
            old_text, new_item = field_map[i + 1], field_map[i + 2]
            if status.startswith('R'):
                deleted_paths.add(old_text)
            changed_paths.add(new_item)
            i += 3
        else:
            (deleted_paths if status == 'D' else changed_paths).add(field_map[i + 1])
            i += 2
    changed_paths |= {x for x in git(root, 'ls-files', '-z', '--others', '--exclude-standard').split('\0') if x}
    return dict(changed=changed_paths, deleted=deleted_paths)


def full_required(ae):
    return any(x == s or x.startswith(s) for x in ae['changed'] | ae['deleted'] for s in GOVERNING)


def _governing(ae):
    return {x for x in ae['changed'] | ae['deleted'] for s in GOVERNING if x == s or x.startswith(s)}


def _register(text):
    """The register as (other top-level fields, {path: entry}), or None when it does not have the known form."""
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get('files'), list):
        return None
    entries = {}
    for e in data['files']:
        if not isinstance(e, dict) or not isinstance(e.get('path'), str) or not e['path'] or e['path'] in entries:
            return None  # an entry without a path, or two entries for one file
        entries[e['path']] = e
    return {k: v for k, v in data.items() if k != 'files'}, entries


def shrunk_entries(root, ae, since_value=None):
    """The changed entries of the register of shrunk attachments, as (entries, reason), when the check can be scoped to
    them; (None, reason) when the whole bank must be checked.

    The full check is the rule for a governing file, so every doubt gives it: another governing file changed too, the
    register is new, deleted or unreadable, a field outside the entries changed, an entry was removed or renamed, an
    entry lacks the original's hash or size, its file is missing, or no note names the file."""
    root = Path(root)
    governing = _governing(ae)
    if governing != {SHRUNK}:
        return None, 'a governing file changed: ' + ', '.join(sorted(governing))
    if SHRUNK in ae['deleted'] or not (root / SHRUNK).is_file():
        return None, SHRUNK + ' was deleted'
    old = vcs.run(root, 'show', (since_value or 'HEAD') + ':' + SHRUNK, text=False)
    if old is None or old.returncode:
        return None, SHRUNK + ' is new'
    try:
        before, after = _register(old.stdout.decode('utf-8')), _register((root / SHRUNK).read_text(encoding='utf-8'))
    except (UnicodeDecodeError, OSError):
        before = after = None
    if before is None or after is None:
        return None, SHRUNK + ' cannot be read as a register of entries'
    if before[0] != after[0]:
        return None, SHRUNK + ': a field outside the entries changed'
    removed = sorted(set(before[1]) - set(after[1]))
    if removed:
        return None, SHRUNK + ': an entry was removed or renamed: ' + removed[0]
    changed = [e for path, e in after[1].items() if before[1].get(path) != e]
    for e in changed:
        if not isinstance(e.get('original_sha256'), str) or not e['original_sha256'] or type(e.get('original_bytes')) is not int:
            return None, SHRUNK + ': an entry lacks the original hash or size: ' + e['path']
        if is_hidden(e['path']) or not (root / e['path']).is_file():
            return None, SHRUNK + ': the file of an entry is not found: ' + e['path']
        if not referrers(root, [e['path']]):
            return None, SHRUNK + ': no note names the file of an entry: ' + e['path']
    return changed, '%d new or changed entries in %s; only they and the notes that name their files are checked' % (len(changed), SHRUNK)


def referrers(root, deleted):
    """Notes that name a deleted or renamed file by name or path, so broken links are found without reading the whole bank."""
    root = Path(root)
    patterns = []
    for rel in deleted:
        p = Path(rel)
        name_text = p.stem if p.suffix == '.md' else p.name
        patterns += ['[[' + name_text + ']]', '[[' + name_text + '|', '[[' + name_text + '#', '/' + name_text + ']]', '/' + name_text + '|', '/' + name_text + '#']
        if p.suffix != '.md':
            patterns.append(rel)
    if not patterns:
        return set()
    if not vcs.repository(root):
        return {rel for rel, text in _notes_text(root) if any(m in text for m in patterns)}
    args = ['grep', '-l', '-F', '-z', '--untracked']
    for m in patterns:
        args += ['-e', m]
    return {x for x in git(root, *args, '--', '*.md').split('\0') if x and not is_hidden(x)}


def ids_with(root, ids):
    """Paths of notes whose front matter line »id: <id>« matches one of ids (for the duplicate id check)."""
    if not ids:
        return {}
    if not vcs.repository(root):
        wanted = {'id: ' + str(i): i for i in ids}
        wanted.update({"id: '%s'" % i: i for i in ids})
        wanted.update({'id: "%s"' % i: i for i in ids})
        result_out = {}
        for rel, text in _notes_text(root):
            for line_text in text.split('\n'):
                i = wanted.get(line_text.rstrip())
                if i is not None:
                    result_out.setdefault(i, set()).add(rel)
        return result_out
    args = ['grep', '-n', '-F', '-z', '--untracked']
    for i in ids:
        args += ['-e', 'id: ' + str(i)]
    result_out = {}
    for line_text in git(Path(root), *args, '--', '*.md').split('\n'):
        part_list = line_text.split('\0')
        if len(part_list) < 3:
            continue
        note_path_value, nr, text_value = part_list[0], part_list[1], part_list[2]
        if is_hidden(note_path_value):
            continue
        for i in ids:
            if text_value.rstrip() in ('id: ' + str(i), "id: '" + str(i) + "'", 'id: "' + str(i) + '"'):  # top level only, not an id nested under another field
                result_out.setdefault(i, set()).add(note_path_value)
    return result_out
