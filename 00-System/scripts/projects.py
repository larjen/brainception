#!/usr/bin/env python3
"""Projects: create, update and close a project in its own folder (Project folders).

  python3 00-System/scripts/projects.py find --words <word> [--words <synonym>]     # existing projects that hold one of the words, archived ones too
  python3 00-System/scripts/projects.py create --title "<Title>" --kind text|dialogue|bank|experiment --domain <key> ... \\
      --goal "<goal>" [--goal-by-owner] --next-step "<next_step>" [--where "<paused_at>"] [--owner-words "<the owner's words, verbatim>"] [--date <YYYY-MM-DD>]
  python3 00-System/scripts/projects.py status --title "<Title>" [--next-step "…"] [--where "…"] [--status active|paused] [--date …]
  python3 00-System/scripts/projects.py close --title "<Title>" --status completed|abandoned         # the plan
  python3 00-System/scripts/projects.py close --title "<Title>" --status completed|abandoned --yes "<the owner's words>" --log "[[<log>]]" \\
      --brief-settled [--date …] --apply
  python3 00-System/scripts/projects.py rename --title "<Title>" --new-title "<New title>"         # the plan
  python3 00-System/scripts/projects.py rename --title "<Title>" --new-title "<New title>" --yes "<the owner's words>" [--owner-present] [--date …] --apply

The skills create-project and close-project use the script; it decides nothing itself. `create` writes 36-Projects/<Title>/<Title>.md
from the template with a stable id and the owner's brief verbatim, and rebuilds the navigation. `status` sets next_step, paused_at,
status and updated, so the project note is where the work picks up again. `close` carries out the three safeguards from Project folders:
finished pieces (ready, published) move to 33-Writing/ without part_of, notes outside the folder that point to the project with
part_of get related instead, and the owner's brief must be settled (--brief-settled says the agent has asked the owner about
positions in the brief); then status, a dated closing section with the owner's words and the log, and the folder is moved to
99-Archive/Projects/<Title>/, where relative Markdown links get one more ../ because the archive is one level deeper. Without
--apply the plan is shown, and --yes, --log and --brief-settled are required only with --apply. Everything is checked
before the first file moves, so a refused closing leaves the project as it was. Markdown files under Material/ are
working files, not notes, and follow the folder. A project note that is the owner's own or endorsed is not closed by the
script; pieces and notes that point to the project get part_of removed or changed to related, nothing else.

`rename` gives an active project a new title on the owner's word: the folder and the project note get the new name, the
id is unchanged, the old title is kept in aliases, a dated section says what the project was called and quotes the owner, links
and part_of to the project are redirected in the numbered folders (merge_notes.relink, as in a merge), links written with a path
to the folder's other notes follow the folder, and the old name and the old path are written in `renamed` in the type registry,
so links the redirection does not reach (the hidden archive) still resolve. Nothing else in a note is rewritten: goal, next step
and the owner's brief are changed by the agent afterwards if the rename comes with a new aim. Without --apply the plan is shown,
with the files whose links would change; `owners_notes_with_changed_link` names the owner's own and endorsed notes among them, and
`closed_without_owner` every note outside the folder that is closed without the owner (the owner's notes, 00-System, 03-Bank, templates, the
career branch). When that list is not empty, --apply also needs --owner-present: the owner has seen the list, so the yes covers
the changed links knowingly. Every step is checked before the first file changes, and if a step still fails, e.g. the
folder cannot be moved, everything written is put back and the folder is moved back, so the bank is as before. Only the
rebuilt navigation is outside this: if it fails, the rename stands and `navigation_error` says to run refresh.py.
Changing the type registry makes the next `validate.py --changed` a full run.
Every command that changes a project rebuilds the project overview. Python and PyYAML only.
"""
import argparse, datetime, json, re, sys
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
T = NAMES.text  # sentences written into project notes, in the content language
UNKNOWN = NAMES.field('marker', 'unknown')  # the unknown marker in the bank's language
FOLDER_VALUE = NAMES.folder
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import note_io
from note_io import Front, front_matter, load, slug
from source_paths import bank_files, invalid_filename_chars

ROOT = Path(__file__).resolve().parents[2]
PROJECTS = Path(FOLDER_VALUE('projects'))
ARCHIVE = Path(FOLDER_VALUE('archive')) / NAMES.sub('archived_projects')
KINDS = tuple(NAMES.field('kind', k, 'project') for k in ('text', 'dialogue', 'bank', 'experiment'))
TEXT_FOLDERS = {'medium': FOLDER_VALUE('pieces') + '/Medium', 'linkedin': FOLDER_VALUE('pieces') + '/LinkedIn'}
READY = (NAMES.field('status', 'ready', 'piece'), NAMES.field('status', 'published', 'piece'))
ACTIVE, PAUSED, FINISHED, ABANDONED = (NAMES.field('status', k, 'project') for k in ('active', 'paused', 'completed', 'abandoned'))


def today_date():
    return datetime.date.today().isoformat()


def split(text):
    if not text.startswith('---\n'):
        raise ValueError('missing front matter')
    end = text.index('\n---\n', 4)
    return text[:end + 5], text[end + 5:]


def set_fields(path, field_map, section_text=None, date_text=None):
    """Change fields, set updated and insert a section above ## Navigation. The front matter is written through
    note_io: a changed field is rewritten where it stands, a new field comes last, a field set to None is
    removed, and every other line stays byte for byte as it was."""
    front, body = split(path.read_text(encoding='utf-8'))
    meta = Front.of(yaml.safe_load(front[4:-4]) or {}, front[4:-4])
    for k, v in dict(field_map, updated=date_text or today_date()).items():
        if v is None:
            meta.pop(k, None)
        else:
            meta[k] = v
    front = '---\n' + front_matter(meta) + '---\n'
    if section_text:
        m = re.search(r'(?m)^' + re.escape('## ' + NAMES.heading('navigation')) + r'\n', body)
        body = (body[:m.start()].rstrip('\n') + '\n\n' + section_text.strip() + '\n\n' + body[m.start():]) if m else body.rstrip('\n') + '\n\n' + section_text.strip() + '\n'
    path.write_text(front + body, encoding='utf-8')


def git(root, *args):
    import vcs
    r = vcs.run(root, *args)
    return r is not None and r.returncode == 0


def move(root, src, dst):
    """git mv when the file is tracked; otherwise, also without Git, a plain move."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not git(root, 'mv', str(src.relative_to(root)), str(dst.relative_to(root))):
        src.rename(dst)


def navigation(root, path_list):
    """Rebuild type line and navigation on the given notes (navigation.py) and the project overview; skipped without a type registry (tests)."""
    if not (root / '00-System/types.json').exists():
        return
    import navigation as nav
    bank = nav.Bank(root)
    for p in path_list:
        p = Path(p)
        new_item = nav.own_text(bank, p) if p.exists() else None  # only the file the bank knows under this name
        if new_item is not None:
            if new_item != p.read_text(encoding='utf-8'):
                p.write_text(new_item, encoding='utf-8')
    # the project overview shows goal, next step and status, so it follows every change here.
    import browse_overviews, project_overview
    page = root / project_overview.SIDE
    text = browse_overviews.writings(root, nav.Bank(root))[page]
    if not page.exists() or page.read_text(encoding='utf-8') != text:
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(text, encoding='utf-8')


def project_note(root, title_text):
    for base in (PROJECTS, ARCHIVE):
        p = root / base / title_text / (title_text + '.md')
        if p.is_file():
            return p
    raise SystemExit('Project does not exist: ' + title_text)


def all_projects(root):
    for base in (PROJECTS, ARCHIVE):
        b = root / base
        for p in sorted(b.glob('*/*.md')) if b.is_dir() else []:
            d, body = load(p.read_text(encoding='utf-8'))
            if d.get('type') == 'project' and p.stem == p.parent.name:
                yield p, d, body


def find(root, word_list):
    """Projects whose title, goal, next step or brief contain at least one of the words (no inflection; use the stem).

    the words are alternatives, so a synonym widens the search instead of emptying it; `matched` says which words hit."""
    word_list = [o.casefold() for o in word_list]
    result_out = []
    for p, d, body in all_projects(root):
        text_value = ' '.join([p.stem, str(d.get('goal') or ''), str(d.get('next_step') or ''), body]).casefold()
        matched = [o for o in word_list if o in text_value]
        if matched:
            result_out.append(dict(title=p.stem, matched=matched, path=p.relative_to(root).as_posix(), kind=d.get('kind'), status=d.get('status'),
                           goal=d.get('goal'), next_step=d.get('next_step'), is_archived=p.is_relative_to(root / ARCHIVE)))
    return result_out


def create_value(root, title_text, kind, domain_groups, goal_value, next_step_value, location_value=UNKNOWN, owner_ref=None, date_text=None, goal_by_owner=False):
    date_text = date_text or today_date()
    if kind not in KINDS:
        raise SystemExit('kind must be one of ' + ', '.join(KINDS))
    if not title_text.strip() or '/' in title_text or title_text.startswith('.') or title_text.strip() != title_text:
        raise SystemExit('invalid title')
    if not domain_groups:
        raise SystemExit('at least one domain is required')
    folder_value = root / PROJECTS / title_text
    if folder_value.exists() or (root / ARCHIVE / title_text).exists():
        raise SystemExit('Project folder already exists: ' + title_text)
    name_text = (title_text + '.md').casefold()
    if any(p.name.casefold() == name_text for p in bank_files(root, '*.md')):
        raise SystemExit('The title is already used by another note: ' + title_text)
    nid = 'project-' + slug(title_text)
    if any(d.get('id') == nid for _, d, _ in all_projects(root)):
        raise SystemExit('Id already exists: ' + nid)
    meta = dict(id=nid, type='project', origin='agent', method=NAMES.field('method', 'generated'), created=date_text, updated=date_text, domains=list(domain_groups),
                status=ACTIVE, kind=kind, goal=goal_value, next_step=next_step_value, paused_at=location_value or UNKNOWN)
    body = '# ' + title_text + '\n'
    if owner_ref:
        body += '\n## ' + NAMES.heading('owner_words') + ' – ' + date_text + '\n\n' + '\n'.join('> ' + l if l.strip() else '>' for l in owner_ref.strip().splitlines()) + '\n'
    body += ('\n## ' + NAMES.heading('goal') + '\n\n' + T('project_goal_owner' if goal_by_owner else 'project_agent_text') + ' ' + goal_value.strip() + '\n\n## ' + NAMES.heading('next_step') + '\n\n'
             + T('project_next_step_note') + '\n')
    folder_value.mkdir(parents=True)
    p = folder_value / (title_text + '.md')
    p.write_text('---\n' + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, width=110) + '---\n' + body, encoding='utf-8')
    navigation(root, [p])
    return p


def status(root, title_text, next_step_value=None, location_value=None, st=None, date_text=None):
    p = project_note(root, title_text)
    if p.is_relative_to(root / ARCHIVE):
        raise SystemExit('The project is archived; reopen it by moving the folder back first')
    field_map = {}
    if next_step_value:
        field_map['next_step'] = next_step_value
    if location_value:
        field_map['paused_at'] = location_value
    if st:
        if st not in (ACTIVE, PAUSED):
            raise SystemExit('status must be %s or %s; close with the command close' % (ACTIVE, PAUSED))
        field_map['status'] = st
    if not field_map:
        raise SystemExit('nothing to change')
    set_fields(p, field_map, date_text=date_text)
    navigation(root, [p])
    return p


def points_at(root, title_text, folder_value):
    """Notes outside the project folder with part_of to the project; they get related at closing."""
    goal_value = '[[' + title_text + ']]'
    result_out = []
    for p in bank_files(root, '*.md'):
        if p.is_relative_to(folder_value) or bank_schema.is_template(p):
            continue
        text = p.read_text(encoding='utf-8')
        if goal_value not in text or not text.startswith('---\n'):
            continue
        d, _ = load(text)
        if any(isinstance(x, str) and x.split('|')[0].strip('[]') == title_text for x in (d.get('part_of') or [])):
            result_out.append(p)
    return result_out


def deeper_links(text):
    """The archive is one level deeper than 36-Projects/<Title>/, so relative Markdown links (to skills and scripts) get one more ../."""
    return re.sub(r'\]\((<?)\.\./', r'](\1../../', text)


def close_project(root, title_text, st, yes=None, log=None, pitch_settled=False, date_text=None, apply=False):
    date_text = date_text or today_date()
    if st not in (FINISHED, ABANDONED):
        raise SystemExit('status must be %s or %s' % (FINISHED, ABANDONED))
    p = project_note(root, title_text)
    folder_value = p.parent
    if folder_value.is_relative_to(root / ARCHIVE):
        raise SystemExit('The project is already archived')
    d, _ = load(p.read_text(encoding='utf-8'))
    if d.get('origin') == NAMES.field('origin', 'own') or d.get('endorsement'):
        raise SystemExit('Own and endorsed notes are protected')
    writings, drafts, foreign = [], [], []
    material = folder_value / NAMES.sub('project_material')
    for q in sorted(folder_value.rglob('*.md')):
        if q == p or q.is_relative_to(material):  # working files in Material/ are not notes (Project folders)
            continue
        qd, _ = load(q.read_text(encoding='utf-8'))
        if qd.get('type') == 'piece':
            if qd.get('status') in READY:
                output_folder = TEXT_FOLDERS.get(qd.get('kind'), FOLDER_VALUE('pieces'))
                writings.append((q, root / output_folder / q.name))
            else:
                drafts.append(q)
        elif qd.get('type') != 'conversation':
            foreign.append(q)
    if foreign:
        raise SystemExit('The folder holds other note types that cannot be archived with it: ' + ', '.join(f.name for f in foreign))
    links = points_at(root, title_text, folder_value)
    archive_folder = root / ARCHIVE / title_text
    plan = dict(project=title_text, status=st, finished_pieces_to_writing=[t[1].relative_to(root).as_posix() for t in writings],
                drafts_follow_folder=[u.relative_to(root).as_posix() for u in drafts],
                part_of_becomes_related=[l.relative_to(root).as_posix() for l in links],
                archive_folder=archive_folder.relative_to(root).as_posix(), apply=apply)
    if not apply:
        plan['required_with_apply'] = ["--yes with the owner's words", '--log', '--brief-settled (safeguard 2)']
        return plan
    # the plan is shown before the safeguards and the owner's yes; only the move requires them.
    if not (yes or '').strip():
        raise SystemExit("The owner's yes must be quoted verbatim with --yes.")
    if not re.fullmatch(r'\[\[[^\[\]\n]+\]\]', log or ''):
        raise SystemExit('--log must be a wikilink to the log from write-log.')
    if not pitch_settled:
        raise SystemExit('Safeguard 2: ask the owner whether positions in the brief should become own words or opinions (opinions), and set --brief-settled.')
    if archive_folder.exists():
        raise SystemExit('Archive folder already exists: ' + archive_folder.relative_to(root).as_posix())
    # every refusal comes before the first move, so a refused closing changes nothing.
    taken = [dst.name for q, dst in writings if dst.exists()]
    if taken:
        raise SystemExit('Already exists in ' + FOLDER_VALUE('pieces') + ': ' + ', '.join(taken))
    twice = sorted({dst.name for q, dst in writings if sum(1 for _, other in writings if other == dst) > 1})
    if twice:
        raise SystemExit('Two finished pieces have the same file name: ' + ', '.join(twice))
    for q, dst in writings:
        move(root, q, dst)
        set_fields(dst, {'part_of': None}, date_text=date_text)
    for q in links:
        qd, _ = load(q.read_text(encoding='utf-8'))
        rel = [x for x in (qd.get('related') or []) if x.split('|')[0].strip('[]') != title_text] + ['[[' + title_text + ']]']
        set_fields(q, {'part_of': None, 'related': rel}, date_text=date_text)
    section_text = ('## ' + T('project_closed') + ' – ' + date_text + '\n\n' + T('project_agent_text') + ' ' + T('project_closed_on_word', status=st, words=yes.strip()) + ' '
              + (T('project_closed_pieces', folder=FOLDER_VALUE('pieces'), links=', '.join('[[' + t[1].stem + ']]' for t in writings)) + ' ' if writings else '')
              + (T('project_closed_drafts', links=', '.join('[[' + u.stem + ']]' for u in drafts)) + ' ' if drafts else '')
              + (T('project_closed_related', links=', '.join('[[' + l.stem + ']]' for l in links)) + ' ' if links else '')
              + T('project_closed_archive', folder=ARCHIVE.as_posix(), log=log))
    set_fields(p, {'status': st}, section_text, date_text=date_text)
    move(root, folder_value, archive_folder)
    if folder_value.exists() and not any(folder_value.iterdir()):
        folder_value.rmdir()
    for q in archive_folder.rglob('*.md'):
        q.write_text(deeper_links(q.read_text(encoding='utf-8')), encoding='utf-8')
    archived_material = archive_folder / NAMES.sub('project_material')
    navigation(root, [q for q in archive_folder.rglob('*.md') if not q.is_relative_to(archived_material)] + [t[1] for t in writings] + links)
    return plan


def check_title(root, title_text, own_folder=None):
    """Refuse a title that cannot be a folder and a note name, or that the bank already uses."""
    if not title_text.strip() or '/' in title_text or title_text.startswith('.') or title_text.strip() != title_text:
        raise SystemExit('invalid title')
    bad = invalid_filename_chars(title_text)
    if bad:
        raise SystemExit('the title must not contain %s (file names)' % ' '.join(bad))
    for base in (PROJECTS, ARCHIVE):
        if (root / base / title_text).exists():
            raise SystemExit('Project folder already exists: ' + title_text)
    name_text = (title_text + '.md').casefold()
    taken = [p for p in bank_files(root, '*.md') if p.name.casefold() == name_text and not (own_folder and p.is_relative_to(own_folder))]
    if taken:
        raise SystemExit('The title is already used by another note: ' + taken[0].relative_to(root).as_posix())


def write_renamed(root, entries, old_prefix, new_prefix, write=True):
    """Add entries to `renamed` in the type registry and let earlier entries that point into the old folder follow it.

    Only the `renamed` block is rewritten, in the file's own indentation; the new entries come first, as the existing ones were written.
    With write=False the new text is built and parsed but not written, so the step is checked before anything changes."""
    path = root / '00-System/types.json'
    if not path.is_file():
        return False
    text = path.read_text(encoding='utf-8')
    data = json.loads(text)
    earlier = data.get('renamed') or {}
    merged = dict(entries)
    for k, v in earlier.items():
        if k in merged:
            continue
        merged[k] = new_prefix + v[len(old_prefix):] if isinstance(v, str) and v.startswith(old_prefix) else v
    merged = {k: v for k, v in merged.items() if k != v}
    m = re.search(r'(?m)^([ \t]*)"renamed"[ \t]*:[ \t]*\{[^{}]*\}', text)
    if m:
        pad = m.group(1)
        step = pad or '  '
        rows = (',\n').join(pad + step + json.dumps(k, ensure_ascii=False) + ': ' + json.dumps(v, ensure_ascii=False) for k, v in merged.items())
        text = text[:m.start()] + pad + '"renamed": {\n' + rows + '\n' + pad + '}' + text[m.end():]
    else:
        data['renamed'] = merged
        text = json.dumps(data, ensure_ascii=False, indent=2) + '\n'
    json.loads(text)  # the registry must still parse before it is written
    if write:
        path.write_text(text, encoding='utf-8')
    return True


def rename_project(root, title_text, new_title, yes=None, date_text=None, apply=False, owner_present=False):
    """Give an active project a new title on the owner's word; see the module text."""
    import unicodedata
    import merge_notes
    date_text = date_text or today_date()
    nfc = lambda s: unicodedata.normalize('NFC', s)
    title_text, new_title = nfc(title_text), nfc(new_title)
    p = project_note(root, title_text)
    folder_value = p.parent
    if folder_value.is_relative_to(root / ARCHIVE):
        raise SystemExit('The project is archived; an archived project is not renamed')
    d, body_now = load(p.read_text(encoding='utf-8'))
    if d.get('origin') == NAMES.field('origin', 'own') or d.get('endorsement'):
        raise SystemExit('Own and endorsed notes are protected')
    if new_title.casefold() == title_text.casefold():
        raise SystemExit('The project is already called ' + title_text)
    check_title(root, new_title, own_folder=folder_value)
    new_folder = root / PROJECTS / new_title
    inside = sorted(q for q in folder_value.rglob('*.md') if q != p)
    clash = [q.name for q in inside if q.parent == folder_value and q.name.casefold() == (new_title + '.md').casefold()]
    if clash:
        raise SystemExit('A note in the folder already has the new name: ' + clash[0])
    merge_notes.R = root
    rel = merge_notes.rel_path
    new_rel = lambda q: nfc((new_folder / (new_title + '.md' if q == p else q.relative_to(folder_value))).relative_to(root).with_suffix('').as_posix())
    files = merge_notes.candidates([p] + inside)
    relinked = set(merge_notes.relink(title_text, new_title, False, rel(p), new_rel(p), files, write=False))
    for q in inside:  # links written with a path to the folder's other notes follow the folder; links by name are unchanged
        relinked |= set(merge_notes.relink(nfc(q.stem), nfc(q.stem), False, rel(q), new_rel(q), files, write=False))
    outside = sorted(x for x in relinked if not (root / x).is_relative_to(folder_value))
    closed = {x: why for x in outside for why in [merge_notes.closed_without_owner(root / x)] if why}
    old_prefix, new_prefix = (PROJECTS / title_text).as_posix() + '/', (PROJECTS / new_title).as_posix() + '/'
    entries = {title_text: new_rel(p), rel(p): new_rel(p)}
    def owners(x):  # the owner's own or endorsed note, or own words: named apart in the plan, so the yes covers it knowingly
        try:
            meta = load((root / x).read_text(encoding='utf-8'))[0]
        except Exception:
            return False
        return meta.get('origin') == NAMES.field('origin', 'own') or bool(meta.get('endorsement')) or meta.get('type') == 'own_words'
    own = [x for x in outside if owners(x)]
    plan = dict(project=title_text, new_title=new_title, id=d.get('id'), folder=new_folder.relative_to(root).as_posix(),
                notes_in_folder=[q.relative_to(root).as_posix() for q in inside], relinked_outside_folder=outside,
                closed_without_owner=closed, owners_notes_with_changed_link=own, renamed_entries=entries, apply=apply)
    needs = ["--yes with the owner's words"]
    if closed:
        needs.append('--owner-present: the owner has seen closed_without_owner, the notes outside the folder that get a link changed')
    if not apply:
        plan['required_with_apply'] = needs
        return plan
    if not (yes or '').strip():
        raise SystemExit("A project is renamed only on the owner's word; quote it verbatim with --yes.")
    if closed and not owner_present:
        raise SystemExit('The rename changes a link in notes that are closed without the owner (%s). Show the owner the list, '
                         'and give --owner-present when the yes covers it.' % ', '.join(sorted(closed)))
    # every step is checked before anything is written: the heading that gets the new title must stand in the
    # note, the type registry must take the new entries, and every file that will change must be readable now.
    front, body = split(p.read_text(encoding='utf-8'))
    heading = re.compile(r'(?m)\A(\s*)# ' + re.escape(title_text) + r'[ \t]*$')
    if not heading.search(body):
        raise SystemExit('The project note has no heading »# %s«; nothing is changed' % title_text)
    write_renamed(root, entries, old_prefix, new_prefix, write=False)
    registry = root / '00-System/types.json'
    touched = sorted({root / x for x in relinked} | {p} | ({registry} if registry.is_file() else set()))
    saved = {q: q.read_bytes() for q in touched}
    moved = []  # (from, to) in the order they were moved
    try:
        # Links first, while the files still lie where they were read; then the note, the folder and the registry.
        merge_notes.relink(title_text, new_title, False, rel(p), new_rel(p), files)
        for q in inside:
            merge_notes.relink(nfc(q.stem), nfc(q.stem), False, rel(q), new_rel(q), files)
        front, body = split(p.read_text(encoding='utf-8'))
        body = heading.sub(lambda m: m.group(1) + '# ' + new_title, body, count=1)
        p.write_text(front + body, encoding='utf-8')
        d, _ = load(p.read_text(encoding='utf-8'))
        aliases = [x for x in (d.get('aliases') or []) if x != new_title]
        section_text = ('## ' + T('project_renamed') + ' – ' + date_text + '\n\n' + T('project_agent_text') + ' '
                        + T('project_renamed_on_word', old=title_text, new=new_title, words=yes.strip()))
        set_fields(p, {'aliases': aliases + ([title_text] if title_text not in aliases else [])}, section_text, date_text=date_text)
        move(root, folder_value, new_folder)
        moved.append((folder_value, new_folder))
        if folder_value.exists() and not any(folder_value.iterdir()):
            folder_value.rmdir()
        move(root, new_folder / (title_text + '.md'), new_folder / (new_title + '.md'))
        moved.append((new_folder / (title_text + '.md'), new_folder / (new_title + '.md')))
        plan['renamed_written'] = write_renamed(root, entries, old_prefix, new_prefix)
    except BaseException as e:
        # A step failed: put the bank back as it was read, so no link points at a folder that was never moved.
        for src, dst in reversed(moved):
            if dst.exists() and not src.exists():
                move(root, dst, src)
        for q, data in saved.items():
            q.parent.mkdir(parents=True, exist_ok=True)
            if not q.exists() or q.read_bytes() != data:
                q.write_bytes(data)
        if isinstance(e, KeyboardInterrupt):
            raise
        raise SystemExit('The rename failed and was undone; the bank is as before: %s' % (e,))
    material = new_folder / NAMES.sub('project_material')
    try:
        navigation(root, [q for q in new_folder.rglob('*.md') if not q.is_relative_to(material)] + [root / x for x in outside])
    except Exception as e:  # the rename itself is complete; the generated navigation can be rebuilt
        plan['navigation_error'] = '%s; run refresh.py to rebuild the navigation and the project overview' % (e,)
    return plan


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--root', type=Path, default=ROOT)
    sub = ap.add_subparsers(dest='cmd', required=True)
    f = sub.add_parser('find')
    f.add_argument('--words', action='append', required=True)
    o = sub.add_parser('create')
    o.add_argument('--title', required=True)
    o.add_argument('--kind', required=True, choices=KINDS)
    o.add_argument('--domain', action='append', required=True)
    o.add_argument('--goal', required=True)
    o.add_argument('--goal-by-owner', action='store_true', help="the goal is the owner's own words; without it the goal is marked as the agent's text")
    o.add_argument('--next-step', required=True)
    o.add_argument('--where', default=UNKNOWN)
    o.add_argument('--owner-words', help="the owner's words, verbatim")
    o.add_argument('--date')
    s = sub.add_parser('status')
    s.add_argument('--title', required=True)
    s.add_argument('--next-step')
    s.add_argument('--where')
    s.add_argument('--status', dest='st')
    s.add_argument('--date')
    l = sub.add_parser('close')
    l.add_argument('--title', required=True)
    l.add_argument('--status', dest='st', required=True)
    l.add_argument('--yes', help="the owner's words verbatim; required with --apply")
    l.add_argument('--log', help='wikilink to the log; required with --apply')
    l.add_argument('--brief-settled', action='store_true')
    l.add_argument('--date')
    l.add_argument('--apply', action='store_true')
    r = sub.add_parser('rename')
    r.add_argument('--title', required=True)
    r.add_argument('--new-title', required=True)
    r.add_argument('--yes', help="the owner's words verbatim; required with --apply")
    r.add_argument('--date')
    r.add_argument('--apply', action='store_true')
    r.add_argument('--owner-present', action='store_true', help='the owner has seen the notes outside the folder that get a link changed (closed_without_owner in the plan)')
    a = ap.parse_args()
    root = a.root.resolve()
    if a.cmd == 'find':
        result, indent = find(root, a.words), 1
    elif a.cmd == 'create':
        p = create_value(root, a.title, a.kind, a.domain, a.goal, a.next_step, a.where, a.owner_words, a.date, goal_by_owner=a.goal_by_owner)
        result, indent = dict(project=p.relative_to(root).as_posix(), id=load(p.read_text(encoding='utf-8'))[0]['id']), None
    elif a.cmd == 'status':
        p = status(root, a.title, a.next_step, a.where, a.st, a.date)
        result, indent = dict(project=p.relative_to(root).as_posix()), None
    elif a.cmd == 'rename':
        result, indent = rename_project(root, a.title, a.new_title, a.yes, a.date, a.apply, a.owner_present), 1
    else:
        result, indent = close_project(root, a.title, a.st, a.yes, a.log, a.brief_settled, a.date, a.apply), 1
    full = note_io.take_fallbacks()
    if full and isinstance(result, dict):
        result['written_in_full'] = full  # a front matter that could not be written field by field
    print(json.dumps(result, ensure_ascii=False, indent=indent))


if __name__ == '__main__':
    main()
