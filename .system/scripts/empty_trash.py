#!/usr/bin/env python3
"""Empty the trash: find clutter in the bank, and delete what the owner has said yes to.

Clutter is logs, completed plans and proposals, archived project folders (99-Archive/Projects/, see Project folders),
old archive folders and registers that are no longer used.
The script does not decide what is clutter; it finds candidates and their protection. The agent reads
the candidates, and the owner says yes to a concrete list before anything is deleted.

  python3 .system/scripts/empty_trash.py candidates [--days 30] [--details]   # changes nothing
  python3 .system/scripts/empty_trash.py delete --list <list.json> --yes "<owner's words>" --log "[[<log>]]" --date <YYYY-MM-DD>
  python3 .system/scripts/empty_trash.py delete ... --apply                     # deletes
  python3 .system/scripts/empty_trash.py acknowledge --yes "<owner's words>" --log "[[<log>]]" --date <YYYY-MM-DD>
                                                                       # clean-up done without deletion (the owner said no to everything)
  python3 .system/scripts/empty_trash.py status                               # when was the last clean-up?

`candidates` also reports `should_archive`: projects in 36-Projects/ with status completed or abandoned whose folder
has not yet been moved to 99-Archive/Projects/. They are not candidates until they are archived.

Protected and never deleted:
  core    current system notes (purpose, agent instructions, ontology, overviews, registers, status pages), and
           every note in .system/ or 00-Settings/ without a status line: only a note that states its own status is a
           plan. Plans are the bank's own and lie in 00-Settings/; nothing in .system/, the program, is a candidate
  script   the path or its folder is named in .system/scripts/ or in a skill, so something still reads it
  owned_by_owner  the file is referenced from the owner's own or endorsed notes, own words or approvals
  relation subject notes point to the file or a note in the folder in their metadata (topics, related, sources …);
           so do archived notes outside the folder itself, which the validator still checks
The text of the source checks is not history: it lies in .evidence/, which this script never lists and never deletes.
Subject notes, sources and source material are not included; maintain and merge-duplicates curate those.

A deleted file is written to the register .history/deleted.json with path, SHA-256, the commit before deletion and
the owner's yes. It can always be restored with `git show <commit_before>:<path>`. A bank without Git has no history
to restore from: there `delete` moves the files to .trash/<date>/ with the same relative path, and
the register gives `moved_to` instead of `commit_before`, so the files can be moved back. Links and ai_history references
to a deleted file count as resolved in validate.py, so notes need not be rewritten. Python and PyYAML only.
"""
import argparse, datetime, hashlib, json, os, re, shutil, sys, unicodedata
from pathlib import Path
import bank_schema
import vcs
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
FOLDER_VALUE = NAMES.folder

sys.path.insert(0, str(Path(__file__).resolve().parent))
from note_io import load

ROOT = Path(__file__).resolve().parents[2]
REGISTER = Path(term('.history/deleted.json'))
INTERVAL = 30  # days between clean-ups before bank_status reports one as due
CORE = {'Agent instructions', 'Workflows', 'Purpose', 'Ontology', 'Voice', 'Theme structure', 'Source folders',
         'Project folders', 'PDF source text', 'Navigation in body text', 'Career text', 'Relation proposals'} | {NAMES.file(k) for k in (
         'domains', 'improvements', 'recurring_needs', 'overview_opinions', 'overview_sources', 'overview_topics', 'overview_people', 'overview_tensions',
         'overview_career', 'overview_projects', 'curation_status', 'journal', 'system_decisions')}
OWNER_FOLDERS = [FOLDER_VALUE('claims'), FOLDER_VALUE('opinions'), FOLDER_VALUE('first_principles'), FOLDER_VALUE('own_words')]
LOG_FOLDERS = [FOLDER_VALUE('conversations'), term('.history/conversations')]
ARCHIVE_FOLDERS = [FOLDER_VALUE('archive')]
BANK = bank_schema.BANK  # the bank's own pages, plans and registers; .system/ is the program and never a candidate
SYSTEM_FOLDERS = ('.system', BANK)
REGISTER_FOLDERS = [term('00-Settings/curation'), term('.history/checks'), term('.history/curation')]


def nfc(s):
    return unicodedata.normalize('NFC', s).casefold()


def git(root, *args):
    return vcs.output(root, *args)


def setup_date(root):
    """The created date on the owner's person note: when a bank without Git was set up, or None."""
    owner_id = bank_schema.owner(root)
    folder = root / FOLDER_VALUE('people')
    for p in sorted(folder.glob('*.md')) if owner_id and folder.is_dir() else []:
        d = front(p)[0]
        if d.get('id') == owner_id:
            try:
                return datetime.date.fromisoformat(str(d.get('created'))[:10])
            except ValueError:
                return None
    return None


def front(p):
    try:
        return load(p.read_text(encoding='utf-8'))
    except Exception:
        return {}, ''


def date_text(p, d):
    """The file's date: updated or created in metadata, a date in the name, otherwise the modification time."""
    for k in ('updated', 'created'):
        v = d.get(k)
        if v:
            try:
                return datetime.date.fromisoformat(str(v)[:10])
            except ValueError:
                pass
    m = re.search(r'(\d{4}-\d{2}-\d{2})', p.name)
    if m:
        return datetime.date.fromisoformat(m[1])
    return datetime.date.fromtimestamp(p.stat().st_mtime)


def goal_value(text):
    """Base names (without .md) of all wikilinks and Markdown links in a text."""
    result_out = set()
    for t in re.findall(r'\[\[([^\]|#]+)', text) + re.findall(r'(?<!!)\[[^\]]*\]\(<?([^)>#]+)', text):
        result_out.add(nfc(os.path.basename(t.strip()).removesuffix('.md').replace('%20', ' ')))
    return result_out


def owner_references(root):
    """What the owner's own and endorsed notes, approvals and the register with the owner's yes point to."""
    result_out = set()
    file_list = [root / BANK / (NAMES.file('improvements') + '.md')]
    for folder_value in OWNER_FOLDERS:
        file_list += sorted((root / folder_value).glob('*.md'))
    for p in file_list:
        if not p.is_file():
            continue
        text = p.read_text(encoding='utf-8')
        d, _ = load(text) if text.startswith('---\n') else ({}, '')
        if p.name == NAMES.file('improvements') + '.md' or d.get('origin') == NAMES.field('origin', 'own') or d.get('endorsement') \
                or d.get('type') == 'own_words' or d.get('approval_reference'):
            result_out |= goal_value(text)
    return result_out


SUBJECT_FOLDERS = [FOLDER_VALUE('sources'), FOLDER_VALUE('claims'), FOLDER_VALUE('tensions'), FOLDER_VALUE('people'), FOLDER_VALUE('organizations'), FOLDER_VALUE('opinions'),
           FOLDER_VALUE('first_principles'), FOLDER_VALUE('topics'), FOLDER_VALUE('own_words'), FOLDER_VALUE('pieces'), FOLDER_VALUE('projects')]


def relation_targets(root):
    """What subject notes point to in metadata (topics, related, sources, by …): a folder they point into is not clutter."""
    result_out = set()
    for folder_value in SUBJECT_FOLDERS:
        for p in (root / folder_value).rglob('*.md') if (root / folder_value).is_dir() else []:
            d, _ = front(p)  # ai_history logs are traces, not relations; the register of deleted files covers them
            result_out |= goal_value(json.dumps({k: v for k, v in d.items() if k not in ('ai_history', 'history')}, ensure_ascii=False, default=str))
    return result_out


def archive_relations(root):
    """What each archived note points to in metadata, by the note's path.
    Why: the validator checks archived notes too, so a folder they point into cannot be deleted without errors.
    The path is kept, because a folder's own notes pointing to each other do not keep it."""
    result_out = {}
    for folder_value in ARCHIVE_FOLDERS:
        for p in sorted((root / folder_value).rglob('*.md')) if (root / folder_value).is_dir() else []:
            d, _ = front(p)
            targets = goal_value(json.dumps({k: v for k, v in d.items() if k not in ('ai_history', 'history')}, ensure_ascii=False, default=str))
            if targets:
                result_out[p.relative_to(root).as_posix()] = targets
    return result_out


STATUS_LINE = r'^\*\*Status:?\*\*:?\s*(.+)$|^\*\*Status: (.+?)\*\*'


def status_line(body):
    """The status a plan states about itself in its text, or None."""
    m = re.search(STATUS_LINE, body, re.M)
    return (m[1] or m[2]).strip()[:200] if m else None


def script_text(root):
    """What scripts and skills name. A script also names the paths and file names it looks up with term().
    Why: protection depends on this text, so a path that is only in the locale file must count as used,
    in quotes like a path written in the code, because a folder counts only when its whole path is named."""
    part_list = [p.read_text(encoding='utf-8') for p in sorted((root / '.system/scripts').glob('*.py')) if p.name != 'empty_trash.py']
    part_list += [p.read_text(encoding='utf-8') for p in sorted((root / '.claude/skills').glob('*/SKILL.md')) if p.parent.name != 'empty-trash']
    looked_up = {"'%s'" % term(k) for k in re.findall(r"""\bterm\(['"]([^'"]+)['"]\)""", '\n'.join(part_list)) if k in bank_schema.locale(bank_schema.SYSTEM_ROOT)['terms']}
    return '\n'.join(part_list + sorted(looked_up))


def protection(root, rel, owner_ref, scripts, relation_rows=frozenset(), archive_rows=None):
    p = Path(rel)
    reasons = []
    if p.parent.as_posix() in SYSTEM_FOLDERS + (FOLDER_VALUE('overviews'),) and p.stem in CORE:
        reasons.append(term('core'))
    elif p.parent.as_posix() in SYSTEM_FOLDERS and p.suffix == '.md' and (root / rel).is_file() and status_line(front(root / rel)[1]) is None:
        reasons.append(term('core'))  # a rule note or own page without a status line is a current note, not a plan
    # A script reads the path directly, names the file name, or (for registers) reads the whole folder.
    in_register = any(rel.startswith(m + '/') for m in REGISTER_FOLDERS)
    # The import originals are only looked up when they are there (source_paths.material_files), so the scripts naming
    # the folder do not keep it.
    if rel == term('.history/import-originals'):
        pass
    elif rel in scripts or (p.suffix and p.name in scripts) \
            or (in_register and any(re.search('[\'"]' + re.escape(q.as_posix()) + '/?[\'"]', scripts)
                                 for q in p.parents if q.as_posix() not in ('.', BANK, '.history'))):
        reasons.append('script')
    # A link names a note by its stem and any other file by its whole name. A folder is protected by every file in it:
    # an archive folder with one original that the owner's note links to is not clutter.
    link_name = lambda f: nfc(f.stem if f.suffix == '.md' else f.name)
    inside = [f for f in (root / rel).rglob('*') if f.is_file()] if (root / rel).is_dir() else []
    if link_name(p) in owner_ref or any(link_name(f) in owner_ref for f in inside):
        reasons.append('owned_by_owner')
    name_list = [link_name(f) for f in inside] if (root / rel).is_dir() else [link_name(p)]
    outside = set().union(*[v for k, v in (archive_rows or {}).items() if k != rel and not k.startswith(rel + '/')])
    if (relation_rows and any(n in relation_rows for n in name_list)) or any(n in outside for n in name_list):
        reasons.append('relation')
    return reasons


def size(p):
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob('*') if f.is_file())


def queue_candidates(root=ROOT, days_value=INTERVAL, today_date=None):
    """Candidates per category. Changes nothing."""
    today_date = today_date or datetime.date.today()
    owner_ref, scripts, rel_, archive_rows = owner_references(root), script_text(root), relation_targets(root), archive_relations(root)
    result_out = {k: [] for k in (term('conversation-log'), term('plan-and-proposal'), term('note-history'), term('archive-folder'), term('unused-register'))}
    protected_items = []

    def add(category_name, p, extra=None):
        rel = p.relative_to(root).as_posix()
        reasons = protection(root, rel, owner_ref, scripts, rel_, archive_rows)
        post = dict(path=rel, bytes=size(p), **(extra or {}))
        if reasons:
            protected_items.append(dict(post, category=category_name, protected_because=reasons))
        else:
            result_out[category_name].append(post)

    for folder_value in LOG_FOLDERS:
        for p in sorted((root / folder_value).glob('*.md')):
            d, _ = front(p)
            age = (today_date - date_text(p, d)).days
            if age >= days_value:
                add(term('conversation-log'), p, dict(age_days=age))
    # Completed plans in 00-Settings/ and archived project folders (the whole folder is the candidate; Project folders).
    archived = sorted(q for q in (root / (FOLDER_VALUE('archive') + '/' + NAMES.sub('archived_projects'))).glob('*') if q.is_dir() or q.suffix == '.md')
    for p in sorted((root / BANK).glob('*.md')) + archived:
        d, body = front(p / (p.name + '.md')) if p.is_dir() else front(p)
        status = status_line(body) or (d.get('status') if p.is_dir() else None)
        add(term('plan-and-proposal'), p, dict(age_days=(today_date - date_text(p, d)).days, status=status))
    should_be = []
    for p in sorted((root / FOLDER_VALUE('projects')).rglob('*.md')) if (root / FOLDER_VALUE('projects')).is_dir() else []:
        d, _ = front(p)
        if d.get('type') == 'project' and d.get('status') in (NAMES.field('status', 'completed', 'project'), NAMES.field('status', 'abandoned', 'project')):
            should_be.append(dict(path=p.relative_to(root).as_posix(), status=d['status'], note='close per Project folders and move the folder to ' + FOLDER_VALUE('archive') + '/' + NAMES.sub('archived_projects') + '/'))
    for p in sorted((root / term('.history/notes')).glob('*.md')):
        d, _ = front(p)
        age = (today_date - date_text(p, d)).days
        if age >= days_value:
            add(term('note-history'), p, dict(age_days=age, note=d.get('note_path')))
    originals = root / term('.history/import-originals')  # copies of the notes an import brought in: one candidate
    if originals.is_dir():
        add(term('archive-folder'), originals, dict(files=sum(1 for f in originals.rglob('*') if f.is_file())))
    for folder_value in ARCHIVE_FOLDERS:
        for p in sorted((root / folder_value).iterdir()) if (root / folder_value).is_dir() else []:
            if p.is_dir() and p.name != NAMES.sub('archived_projects'):  # projects are assessed one by one above
                add(term('archive-folder'), p, dict(files=sum(1 for f in p.rglob('*') if f.is_file())))
    for folder_value in REGISTER_FOLDERS:
        for p in sorted((root / folder_value).iterdir()) if (root / folder_value).is_dir() else []:
            add(term('unused-register'), p)
    return dict(days_value=days_value, categories=result_out, protected_items=protected_items, should_archive=should_be,
                totals={k: dict(count=len(v), bytes=sum(x['bytes'] for x in v)) for k, v in result_out.items()})


def register(root=ROOT):
    try:
        return json.loads((root / REGISTER).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return dict(clean_ups=[], deleted=[])


def deleted(root=ROOT):
    """Names (NFC, casefold, without .md) and paths of deleted files, so links to them count as resolved."""
    reg = register(root)
    name_list, path_list = set(), set()
    for x in reg.get('deleted', []):
        path_list.add(x['path'])
        name_list.add(nfc(Path(x['path']).name.removesuffix('.md')))
    return name_list, path_list


def status(root=ROOT, today_date=None):
    today_date = today_date or datetime.date.today()
    op = register(root).get('clean_ups', [])
    if not op:
        # a bank that has never been cleaned counts from its first commit, so a new bank is not overdue on day one.
        in_git = vcs.repository(root)
        r = vcs.run(root, 'log', '--max-parents=0', '--format=%cs') if in_git else None
        starts = sorted(x for x in r.stdout.split() if re.fullmatch(r'\d{4}-\d{2}-\d{2}', x)) if r is not None and r.returncode == 0 else []
        if not starts and not in_git and setup_date(root):
            starts = [setup_date(root).isoformat()]  # a bank without Git counts from its setup
        age = (today_date - datetime.date.fromisoformat(starts[0])).days if starts else (0 if in_git else INTERVAL)  # the age is unknown
        if age < INTERVAL:
            return dict(last=None, days_since=None, overdue=False, bank_age_days=age, note='The trash has never been emptied; the first clean-up is due when the bank is %d days old.' % INTERVAL)
        return dict(last=None, days_since=None, overdue=True, bank_age_days=age, note='The trash has never been emptied; run the skill empty-trash.')
    last = max(x['date'] for x in op)
    days_value = (today_date - datetime.date.fromisoformat(last)).days
    return dict(last=last, days_since=days_value, overdue=days_value >= INTERVAL)


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def delete_value(root, path_list, yes_text, log, date_, apply=False):
    """Delete the approved paths. Refuses protected paths and paths outside the candidates' areas."""
    if not yes_text.strip():
        raise SystemExit("The owner's yes must be quoted verbatim with --yes.")
    if not re.fullmatch(r'\[\[[^\[\]\n]+\]\]', log or ''):
        raise SystemExit('--log must be a wikilink to the log from write-log.')
    owner_ref, scripts, rel_, archive_rows = owner_references(root), script_text(root), relation_targets(root), archive_relations(root)
    in_git = vcs.repository(root)
    trash = term('.trash') + '/' + date_
    areas = LOG_FOLDERS + [BANK, FOLDER_VALUE('archive'), term('.history/notes'), term('.history/import-originals')] + REGISTER_FOLDERS
    problems_found, file_list, history_lines = [], [], []
    for rel in path_list:
        p = root / rel
        if not p.exists():
            problems_found.append(f'does not exist: {rel}')
            continue
        if not any(rel == o or rel.startswith(o + '/') for o in areas) or rel in areas:
            problems_found.append(f'outside the clean-up areas: {rel}')
            continue
        reasons = protection(root, rel, owner_ref, scripts, rel_, archive_rows)
        if reasons:
            problems_found.append(f'protected ({", ".join(reasons)}): {rel}')
            continue
        # The register promises that a deleted file can be fetched from commit_before; that holds only for a file
        # that is tracked and unchanged at HEAD. Without Git the file is moved to the trash folder instead.
        dirty = git(root, 'status', '--porcelain', '--', rel) if in_git else None
        if dirty:
            problems_found.append(f'has untracked or uncommitted files, which Git could not give back; commit first: {rel}')
            continue
        file_list += [f for f in sorted(p.rglob('*')) if f.is_file()] if p.is_dir() else [p]
        if rel.startswith(term('.history/notes/')):
            note = front(p)[0].get('note_path')
            if note and (root / note).is_file():
                history_lines.append((root / note, rel))
    if problems_found:
        raise SystemExit('Nothing deleted:\n' + '\n'.join(problems_found))
    commit = git(root, 'rev-parse', 'HEAD')
    entries = [dict(path=f.relative_to(root).as_posix(), sha256=sha(f), bytes=f.stat().st_size) for f in file_list]
    plan = dict(files=len(entries), bytes=sum(x['bytes'] for x in entries),
                notes_without_history_line=[n.relative_to(root).as_posix() for n, _ in history_lines], apply=apply)
    if not in_git:
        plan['moved_to'] = trash
        plan['note'] = ('the bank is not under Git, so nothing can be fetched back from history: the files are moved to '
                        '%s, not deleted, and take up the same space until the owner decides otherwise' % trash)
        clash = [rel for rel in path_list if (root / trash / rel).exists()]
        if clash:
            raise SystemExit('Nothing deleted: already in the trash folder: ' + ', '.join(clash))
    if not apply:
        return plan
    for note, rel in history_lines:
        text = note.read_text(encoding='utf-8')
        new_item = re.sub(r'^history: ' + re.escape(rel) + r'\n', '', text, count=1, flags=re.M)
        if new_item != text:
            note.write_text(new_item, encoding='utf-8')
    for rel in path_list:
        p = root / rel
        if in_git:
            shutil.rmtree(p) if p.is_dir() else p.unlink()
        else:
            target = root / trash / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(target))
    reg = register(root)
    where = dict(commit_before=commit) if in_git else dict(moved_to=trash)
    for x in entries:
        reg['deleted'].append(dict(x, deleted=date_, **where))
    reg['clean_ups'].append(dict(date=date_, files=len(entries), bytes=plan['bytes'], owners_yes=yes_text, log=log, **where))
    (root / REGISTER).parent.mkdir(parents=True, exist_ok=True)
    (root / REGISTER).write_text(json.dumps(reg, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    return plan


def acknowledge(root, yes_text, log, date_):
    """Record a clean-up where the owner saw the candidates and wanted nothing deleted."""
    reg = register(root)
    reg['clean_ups'].append(dict(date=date_, files=0, bytes=0, owners_yes=yes_text, log=log, commit_before=git(root, 'rev-parse', 'HEAD')))
    (root / REGISTER).parent.mkdir(parents=True, exist_ok=True)
    (root / REGISTER).write_text(json.dumps(reg, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    k = sub.add_parser('candidates')
    k.add_argument('--days', type=int, default=INTERVAL, help='logs and history must be at least this old')
    k.add_argument('--details', action='store_true', help='also show every note history file')
    s = sub.add_parser('delete')
    s.add_argument('--list', required=True, help='JSON list of the paths the owner said yes to')
    for n in ('--yes', '--log', '--date'):
        s.add_argument(n, required=True)
    s.add_argument('--apply', action='store_true')
    q = sub.add_parser('acknowledge', help='clean-up done without deletion (the owner said no to everything)')
    for n in ('--yes', '--log', '--date'):
        q.add_argument(n, required=True)
    sub.add_parser('status')
    a = ap.parse_args()
    if a.cmd == 'candidates':
        result_out = queue_candidates(ROOT, a.days)
        if not a.details:
            result_out['categories'][term('note-history')] = result_out['categories'][term('note-history')][:10]
        print(json.dumps(result_out, ensure_ascii=False, indent=1))
    elif a.cmd == 'delete':
        path_list = json.loads(Path(a.list).read_text(encoding='utf-8'))
        print(json.dumps(delete_value(ROOT, path_list, a.yes, a.log, a.date, a.apply), ensure_ascii=False, indent=1))
    elif a.cmd == 'acknowledge':
        acknowledge(ROOT, a.yes, a.log, a.date)
        print(json.dumps(status(ROOT), ensure_ascii=False, indent=1))
    else:
        print(json.dumps(status(ROOT), ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
