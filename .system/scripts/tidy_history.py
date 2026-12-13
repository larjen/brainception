#!/usr/bin/env python3
"""Move history out of statement notes to .history/ without deleting anything.

The note keeps its content, its latest source check and its subject sections. Older
check sections, earlier AI wordings, merge traces and other
technical history sections are moved unchanged to `.history/notes/<id>.md`.
The note gets the field `history:`; the body gets no link, because the archive is hidden in Obsidian. Metadata is not rewritten;
the field is inserted as one line, so the rest of the frontmatter is byte for byte unchanged.

  python3 .system/scripts/tidy_history.py statements 11-Claims/<note>.md ...        # dry run
  python3 .system/scripts/tidy_history.py statements --folder 11-Claims --limit 20     # dry run on a batch
  python3 .system/scripts/tidy_history.py statements --folder 11-Claims --limit 20 --apply --actor <actor.json> --date <YYYY-MM-DD>
  python3 .system/scripts/tidy_history.py body <note.md> ... | --all [--apply --actor <actor.json> --date <YYYY-MM-DD>]
                                                       # history sections and replaced link lists out of the body in all notes
  python3 .system/scripts/tidy_history.py checks <note.md> ... | --all [--apply --actor <actor.json> --date <YYYY-MM-DD>]
                                                       # source checks out of the body; in tensions the latest triage becomes the body

Own and endorsed notes (`origin: own`, `endorsement`, own_words) are skipped.
Python and PyYAML only; works the same on macOS, Linux and Windows.
"""
import argparse, json, re, sys
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
FOLDER_VALUE = NAMES.folder
import yaml

ROOT = Path(__file__).resolve().parents[2]
HIST = Path(term('.history/notes'))
FOLDERS = (FOLDER_VALUE('claims'), FOLDER_VALUE('opinions'), FOLDER_VALUE('first_principles'), FOLDER_VALUE('tensions'))
# Sections that are always history and are moved whole: the headings scripts write.
MOVE = (NAMES.text('merge_heading'), NAMES.heading('source_search'))
# Sections where only the latest (highest date) stays in the note.
LATEST = (NAMES.heading('source_check'), NAMES.heading('triage'))
SOURCE_CHECK, TRIAGE = LATEST
LINK_HEADING = '## ' + NAMES.heading('history_documentation')


def split_note(raw):
    text = raw.decode('utf-8')
    if not text.startswith('---\n'):
        raise ValueError('missing frontmatter')
    end = text.index('\n---\n', 4)
    return text[:end + 5], text[end + 5:]


def sections(body):
    """Split the body into intro and level-2 sections; joined again they give exactly body."""
    starts = [m.start() for m in re.finditer(r'(?m)^## ', body)]
    if not starts:
        return body, []
    return body[:starts[0]], [body[a:b] for a, b in zip(starts, starts[1:] + [len(body)])]


def family(heading):
    name = re.sub(r'^## ', '', heading).strip()
    for prefix in MOVE:
        if name.startswith(prefix):
            return 'move', None
    for prefix in LATEST:
        if name == prefix or re.match(re.escape(prefix) + r'(\s|$|\s*[–-])', name):
            date = re.search(r'\d{4}-\d\d-\d\d', name)
            return prefix, date.group(0) if date else ''
    return 'keep', None


def plan(raw):
    front, body = split_note(raw)
    meta = yaml.safe_load(front[4:-5]) or {}
    if meta.get('origin') == NAMES.field('origin', 'own') or meta.get('endorsement') or meta.get('type') == 'own_words':
        return meta, None
    intro, parts = sections(body)
    kinds = [family(p.split('\n', 1)[0]) for p in parts]
    keep = [True] * len(parts)
    for i, (kind, _) in enumerate(kinds):
        if kind == 'move':
            keep[i] = False
    for fam in LATEST:
        idx = [i for i, (k, _) in enumerate(kinds) if k == fam]
        if len(idx) > 1:
            dated = [kinds[i][1] for i in idx]
            best = max(dated)
            chosen = [i for i in idx if kinds[i][1] == best] if best else [idx[-1]]
            for i in idx:
                keep[i] = i in chosen
    moved = [p for p, k in zip(parts, keep) if not k]
    if not moved:
        return meta, None
    kept = [p for p, k in zip(parts, keep) if k]
    return meta, dict(front=front, intro=intro, kept=kept, moved=moved, parts=parts, keep=keep)


def build(path, raw, meta, p, date):
    nid = meta['id']
    hist_rel = (HIST / (nid + '.md')).as_posix()
    front = p['front']
    if not re.search(r'(?m)^history:', front):
        anchor = re.search(r'(?m)^ai_history:', front)
        line = 'history: ' + hist_rel + '\n'
        front = front[:anchor.start()] + line + front[anchor.start():] if anchor else front[:-4] + line + '---\n'
    body = p['intro'] + ''.join(p['kept'])
    moved_text = ''.join(x if x.endswith('\n') else x + '\n' for x in p['moved'])
    return front + body, hist_rel, moved_text


def run(paths, apply=False, date=None, actor=None):
    out = []
    for path in paths:
        path = path.resolve()
        raw = path.read_bytes()
        meta, p = plan(raw)
        if p is None:
            out.append(dict(note=path.relative_to(ROOT).as_posix(), status=term('unchanged'))); continue
        new_text, hist_rel, moved_text = build(path, raw, meta, p, date or 'YYYY-MM-DD')
        # Check: the kept and moved sections give exactly the original body.
        merged = p['intro'] + ''.join(p['parts'])
        assert merged == split_note(raw)[1], 'split is not lossless'
        assert all(x in split_note(raw)[1] for x in p['moved'])
        newmeta = yaml.safe_load(new_text.split('\n---\n', 1)[0][4:])
        old = yaml.safe_load(split_note(raw)[0][4:-5])
        assert {k: v for k, v in newmeta.items() if k != 'history'} == old, 'metadata changed'
        row = dict(note=path.relative_to(ROOT).as_posix(), history=hist_rel, moved=len(p['moved']), kept=len(p['kept']),
                   bytes_before=len(raw), bytes_after=len(new_text.encode('utf-8')),
                   moved_headings=[m.split('\n', 1)[0][3:] for m in p['moved']])
        if apply:
            import traces
            traces.ROOT = ROOT
            path.write_text(p['front'] + p['intro'] + ''.join(p['kept']), encoding='utf-8')
            final, _ = traces.add_history(path, moved_text, date, actor, before=raw, root=ROOT)
            assert final == new_text, 'shared history function gave a different result'
            assert moved_text in (ROOT / hist_rel).read_text(encoding='utf-8')
            row['status'] = 'moved'
        else:
            row['status'] = 'dry_run'
        out.append(row)
    return out


# --- Body without traces and duplicate lists (»Navigation in body text«) ---
BODY_FOLDERS = (FOLDER_VALUE('sources'), FOLDER_VALUE('claims'), FOLDER_VALUE('tensions'), FOLDER_VALUE('people'), FOLDER_VALUE('organizations'), FOLDER_VALUE('opinions'),
                FOLDER_VALUE('first_principles'), FOLDER_VALUE('products'), FOLDER_VALUE('topics'))
BODY_MOVE = MOVE + (NAMES.heading('extracted_claims'),)
BODY_MOVE_EXACT = {FOLDER_VALUE('people'): (NAMES.heading('sources'),), FOLDER_VALUE('organizations'): (NAMES.heading('sources'),),
                   FOLDER_VALUE('products'): (NAMES.heading('sources'),)}
ARCHIVE_LINK = re.compile(r'\]\(<?([^)>]+)>?\)|\[\[([^\]|]+)')


def only_archive_links(part):
    """A history and documentation section whose links all point into the hidden archive."""
    links = [(a or b).strip() for a, b in ARCHIVE_LINK.findall(part)]
    return bool(links) and all('.history/' in x for x in links)


def body_note_paths(root=None):
    root = Path(root or ROOT)
    for folder in BODY_FOLDERS:
        for p in sorted((root / folder).glob('*/*.md' if folder == FOLDER_VALUE('sources') else '*.md')):
            if folder == FOLDER_VALUE('sources') and (p.name.startswith(NAMES.file('reading_edition')) or p.stem != p.parent.name.split(' — ')[0]):
                continue
            yield folder, p


def plan_body(raw, folder):
    """What is moved to the history, and which dead history links are removed. Intro and subject sections stay."""
    front, body = split_note(raw)
    meta = yaml.safe_load(front[4:-5]) or {}
    if meta.get('origin') == NAMES.field('origin', 'own') or meta.get('endorsement') or meta.get('type') == 'own_words':
        return meta, None
    intro, parts = sections(body)
    keep, drop = [True] * len(parts), [False] * len(parts)
    kinds = []
    for i, part in enumerate(parts):
        name = part.split('\n', 1)[0][3:].strip()
        kind = family('## ' + name)
        if name == LINK_HEADING[3:] and only_archive_links(part):
            drop[i] = True; keep[i] = False
        elif any(name.startswith(x) for x in BODY_MOVE) or name in BODY_MOVE_EXACT.get(folder, ()):
            keep[i] = False
        kinds.append(kind)
    for fam in LATEST:
        idx = [i for i, (k, _) in enumerate(kinds) if k == fam and keep[i]]
        if len(idx) > 1:
            best = max(kinds[i][1] for i in idx)
            chosen = [i for i in idx if kinds[i][1] == best] if best else [idx[-1]]
            for i in idx:
                keep[i] = i in chosen
    moved = [p for p, k, d in zip(parts, keep, drop) if not k and not d]
    dropped = [p for p, d in zip(parts, drop) if d]
    if not moved and not dropped:
        return meta, None
    kept = [p for p, k in zip(parts, keep) if k]
    new_body = (intro + ''.join(kept)).rstrip('\n') + '\n'
    return meta, dict(front=front, body=new_body, moved=moved, dropped=dropped, parts=parts, intro=intro)


def run_body(paths, apply=False, date=None, actor=None):
    out = []
    for folder, path in paths:
        raw = path.read_bytes()
        meta, p = plan_body(raw, folder)
        if p is None:
            out.append(dict(note=path.relative_to(ROOT).as_posix(), status=term('unchanged'))); continue
        assert p['intro'] + ''.join(p['parts']) == split_note(raw)[1], 'split is not lossless'
        if p['dropped'] and not re.search(r'(?m)^history:', p['front']):
            raise ValueError('%s: history link without a history field' % path)
        row = dict(note=path.relative_to(ROOT).as_posix(), moved=[m.split('\n', 1)[0][3:] for m in p['moved']],
                   history_link_removed=bool(p['dropped']))
        if apply:
            import traces
            traces.ROOT = ROOT
            path.write_text(p['front'] + p['body'], encoding='utf-8')
            if p['moved']:
                moved_text = ''.join(x if x.endswith('\n') else x + '\n' for x in p['moved'])
                traces.add_history(path, moved_text, date, actor, before=raw, root=ROOT)
            row['status'] = term('cleared')
        else:
            row['status'] = 'dry_run'
        out.append(row)
    return out


# --- Check text out of the body; it stays findable for the agent in the history file ---
CHECK_FOLDERS = (FOLDER_VALUE('sources'), FOLDER_VALUE('claims'), FOLDER_VALUE('opinions'), FOLDER_VALUE('first_principles'), FOLDER_VALUE('tensions'))


def plan_check(raw, folder):
    """Source checks in sources and statements move to the evidence file; in tensions the triage reasoning becomes the body,
    and the earlier body is moved to the history file. The result is in the fields and shown in the type line."""
    front, body = split_note(raw)
    meta = yaml.safe_load(front[4:-5]) or {}
    if meta.get('origin') == NAMES.field('origin', 'own') or meta.get('endorsement') or meta.get('type') == 'own_words':
        return meta, None
    intro, parts = sections(body)
    names = [x.split('\n', 1)[0][3:].strip() for x in parts]
    if folder == FOLDER_VALUE('tensions'):
        tri = [i for i, n in enumerate(names) if n.startswith(TRIAGE)]
        if not tri:
            return meta, None
        i = tri[-1]
        text_value = parts[i].split('\n', 1)[1].strip()
        m = re.match(r'(# [^\n]*\n)', intro)
        title_text = m.group(1) if m else ''
        old_text = intro[len(title_text):]
        import navigation
        old_clean = navigation.TYPE_LINE.sub(lambda x: x.group(1), title_text + old_text, count=1)[len(title_text):].strip()
        date_text = re.search(r'\d{4}-\d\d-\d\d', names[i])
        moved = ('## ' + NAMES.text('tidy_history_earlier_body') + '\n\n' + old_clean + '\n\n' if old_clean else '') + \
                '## ' + NAMES.text('tidy_history_triage_moved', heading_value=TRIAGE, date_text=' ' + date_text.group(0) if date_text else '') + '\n'
        kept = [x for j, x in enumerate(parts) if j not in tri]
        older = [parts[j] for j in tri[:-1]]
        new_body = title_text + '\n' + text_value + '\n\n' + ''.join(kept)
        return meta, dict(front=front, body=new_body.rstrip('\n') + '\n', moved=moved + ''.join(older), place='history')
    move = [i for i, n in enumerate(names) if n.startswith(SOURCE_CHECK)]
    if not move:
        return meta, None
    moved = ''.join(parts[i] if parts[i].endswith('\n') else parts[i] + '\n' for i in move)
    new_body = (intro + ''.join(x for j, x in enumerate(parts) if j not in move)).rstrip('\n') + '\n'
    return meta, dict(front=front, body=new_body, moved=moved, place='evidence')


def move_check(path, date, actor, apply=True):
    """Move the check text of one note. Used by `checks` and by statements.py after a new check."""
    path = Path(path).resolve()
    folder = path.relative_to(ROOT).parts[0]
    if folder not in CHECK_FOLDERS:
        return term('unchanged')
    raw = path.read_bytes()
    meta, p = plan_check(raw, folder)
    if p is None:
        return term('unchanged')
    if apply:
        import traces
        traces.ROOT = ROOT
        path.write_text(p['front'] + p['body'], encoding='utf-8')
        if p['place'] == 'evidence':  # a source check is what backs check_depth, not history
            traces.add_evidence(path, p['moved'], date, actor, root=ROOT)
        else:
            traces.add_history(path, p['moved'], date, actor, before=raw, root=ROOT, check_removed=False)
    return 'moved'


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    u = sub.add_parser('statements')
    u.add_argument('note_list', metavar='note', nargs='*', type=Path)
    u.add_argument('--folder', choices=FOLDERS)
    u.add_argument('--limit', type=int)
    u.add_argument('--apply', action='store_true')
    u.add_argument('--date')
    u.add_argument('--actor', type=Path)
    b = sub.add_parser('body', help='move traces and duplicate lists out of the body in all notes; remove dead history links')
    b.add_argument('note_list', metavar='note', nargs='*', type=Path)
    b.add_argument('--all', action='store_true')
    b.add_argument('--apply', action='store_true')
    b.add_argument('--date')
    b.add_argument('--actor', type=Path)
    k = sub.add_parser('checks', help='source checks out of the body; the triage becomes the body in tensions')
    k.add_argument('note_list', metavar='note', nargs='*', type=Path)
    k.add_argument('--all', action='store_true')
    k.add_argument('--apply', action='store_true')
    k.add_argument('--date')
    k.add_argument('--actor', type=Path)
    a = ap.parse_args()
    if a.cmd == 'checks':
        if a.apply and not (a.date and a.actor):
            ap.error('--apply requires --date and --actor')
        actor = json.loads(a.actor.read_text(encoding='utf-8')) if a.actor else None
        paths = [p for f, p in body_note_paths() if f in CHECK_FOLDERS] if a.all else [Path(x).resolve() for x in a.note_list]
        tally = {}
        for p in paths:
            r = move_check(p, a.date, actor, a.apply)
            f = p.relative_to(ROOT).parts[0]
            tally.setdefault(f, {}).setdefault(r, 0); tally[f][r] += 1
        print(json.dumps({'notes': len(paths), 'apply': a.apply, 'per_folder': tally}, ensure_ascii=False, indent=1))
        return
    if a.cmd == 'body':
        if a.apply and not (a.date and a.actor):
            ap.error('--apply requires --date and --actor')
        actor = json.loads(a.actor.read_text(encoding='utf-8')) if a.actor else None
        paths = list(body_note_paths()) if a.all else [(Path(x).resolve().relative_to(ROOT).parts[0], Path(x).resolve()) for x in a.note_list]
        rows = run_body(paths, a.apply, a.date, actor)
        changed_paths = [x for x in rows if x['status'] != term('unchanged')]
        tally = {}
        for x in changed_paths:
            for h in x['moved']:
                k = re.sub(r' – \d{4}.*| \(.*\)$', '', h)
                tally[k] = tally.get(k, 0) + 1
        print(json.dumps(dict(notes=len(rows), changed=len(changed_paths), history_links_removed=sum(x['history_link_removed'] for x in changed_paths),
                              moved_sections=dict(sorted(tally.items(), key=lambda x: -x[1])),
                              results=rows if len(rows) <= 20 else None), ensure_ascii=False, indent=1))
        return
    paths = list(a.note_list)
    if a.folder:
        paths += sorted((ROOT / a.folder).glob('*.md'))
    if a.apply and not (a.date and a.actor):
        ap.error('--apply requires --date and --actor')
    actor = json.loads(a.actor.read_text(encoding='utf-8')) if a.actor else None
    if a.limit:
        chosen = []
        for p in paths:
            if len(chosen) >= a.limit:
                break
            if plan(p.resolve().read_bytes())[1] is not None:
                chosen.append(p)
        paths = chosen
    rows = run(paths, a.apply, a.date, actor)
    moved = [r for r in rows if r['status'] != term('unchanged')]
    print(json.dumps(dict(notes=len(rows), with_history=len(moved),
                          total_bytes_before=sum(r['bytes_before'] for r in moved), total_bytes_after=sum(r['bytes_after'] for r in moved),
                          results=rows), ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
