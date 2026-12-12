#!/usr/bin/env python3
"""Create a person, organisation or product note for a sender, author, publisher or maker (skill create-actor).

  python3 00-System/scripts/create_actor.py --type person --name "<Name>" --role "<the role as the source states it>" \\
      --basis "<which source the name was read in, and where>" --actor-file <actor.json> [--apply]
  python3 00-System/scripts/create_actor.py --type organization --kind <kind> --name "<Name>" --role "…" --basis "…" --actor-file <actor.json> [--apply]
  python3 00-System/scripts/create_actor.py --type product --maker "<Organisation>" --name "<Name>" --role "…" --basis "…" --actor-file <actor.json> [--apply]

  optional: --alias "<other spelling>" (repeatable), --affiliated-with "<Organisation>" (repeatable, person and organisation),
            --identity-incomplete (the name does not identify them unambiguously), --date <YYYY-MM-DD>

An existing note gets a documented alias or its full name:

  python3 00-System/scripts/create_actor.py --existing "<Name as the note is called>" --alias "<other spelling>" --basis "…" --actor-file <actor.json> [--apply]
  python3 00-System/scripts/create_actor.py --existing "<A. Name>" --rename "<Full Name>" --basis "…" --actor-file <actor.json> [--apply] [--owner-present]

--alias adds the spelling to the note's aliases. --rename gives the note the new name as file name and title, keeps the
old name as an alias and points every link to the old name at the new one, as merge_notes.py does; the id is stable and
does not change. Like a merge it relinks the numbered folders only: text in the hidden archive keeps the old name,
which stays findable through the alias, and nothing is written in `renamed` in the type registry. Both write one ai_history entry with --basis. The same names are refused as for a new note. The dry
run lists the files whose links would change; if the note or one of them is closed without the owner (the owner's own
notes, 00-System, 03-Bank, templates, the career branch), --apply needs --owner-present.

Without --apply nothing is written; the result shows the note and every existing note with a similar name, so the
duplicate search is done before the note exists. The script refuses a name or alias that an existing person,
organisation or product already carries as its name or alias, and a file name any note in the bank already has.
Organisations named in --affiliated-with and --maker must exist; create them first.

The note gets a stable id (`<type>-<slug>`), origin agent, method extracted, the role sentence followed by the fixed
text that the role is as the sources state it, and one ai_history entry for the creation with the actor from write-log
and --basis as its scope. The type line and the navigation are generated with navigation.py. The script decides
nothing about who gets a note; that rule is in the skill. Python and PyYAML only.
"""
from pathlib import Path
import argparse, datetime, json, re, sys, unicodedata
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bank_schema
from bank_schema import term  # values and keys in the bank's language
from note_io import dump, load, slug

ROOT = Path(__file__).resolve().parents[2]
TYPES = {'person': 'people', 'organization': 'organizations', 'product': 'products'}


def norm(s):
    return unicodedata.normalize('NFC', str(s)).casefold().strip()


def existing_actors(root, names):
    """(path, type, name and aliases) for every person, organisation and product note."""
    out = []
    for key in TYPES.values():
        folder = root / names.folder(key)
        for p in sorted(folder.glob('*.md')) if folder.is_dir() else []:
            d, _ = load(p.read_text(encoding='utf-8'))
            out.append((p, d.get('type'), [p.stem] + [str(a) for a in (d.get('aliases') or [])]))
    return out


def similar(wanted, known):
    """Notes whose name or alias contains one of the wanted names or the other way round (at least four characters),
    or shares two words of at least three letters with it, e.g. a name with and without a middle name."""
    words = lambda s: {w for w in re.findall(r'\w{3,}', norm(s))}
    out = []
    for p, kind, labels in known:
        for a in wanted:
            for b in labels:
                x, y = norm(a), norm(b)
                if (min(len(x), len(y)) >= 4 and (x in y or y in x)) or len(words(a) & words(b)) >= 2:
                    out.append(dict(path=p.as_posix(), type=kind, name=b))
                    break
            else:
                continue
            break
    return out


def plan(root, a):
    """Return (errors, path, text, similar). Nothing is written."""
    names = bank_schema.names(root)
    types = bank_schema.types(root)  # values in the bank's language
    from note_io import actor_event
    from source_paths import bank_files, invalid_filename_chars
    errors = []
    name = ' '.join((a.name or '').split())
    aliases = [' '.join(x.split()) for x in (a.alias or [])]
    role = ' '.join((a.role or '').split())
    basis = ' '.join((a.basis or '').split())
    if not name:
        errors.append('--name is empty')
    if invalid_filename_chars(name):
        errors.append('--name must not contain %s (file names)' % ' '.join(invalid_filename_chars(name)))
    if not role:
        errors.append('--role is empty: write the role as the source states it')
    if not basis:
        errors.append('--basis is empty: say which source the name was read in, and where')
    kinds = types['kinds'].get('organization', [])
    if a.type == 'organization' and a.kind not in kinds:
        errors.append('--kind must be one of: ' + ', '.join(kinds))
    if a.type != 'organization' and a.kind:
        errors.append('--kind is only for an organisation')
    if a.type == 'product' and not a.maker:
        errors.append('a product needs --maker, the organisation behind it')
    if a.type != 'product' and a.maker:
        errors.append('--maker is only for a product')
    if a.type == 'product' and a.affiliated_with:
        errors.append('--affiliated-with is only for a person or an organisation')
    known = existing_actors(root, names)
    by_label = {}
    for p, kind, labels in known:
        for b in labels:
            by_label.setdefault(norm(b), (p, kind))
    for label in [name] + aliases:
        if norm(label) in by_label:
            errors.append('»%s« is already the name or an alias of %s; link to that note' % (label, by_label[norm(label)][0].relative_to(root).as_posix()))
    folder = root / names.folder(TYPES[a.type])
    path = folder / (name + '.md')
    taken = {norm(p.name): p for p in bank_files(root, '*.md')} if name else {}
    if norm(path.name) in taken and not any('»%s«' % name in e for e in errors):
        errors.append('another note already has this file name: %s' % taken[norm(path.name)].relative_to(root).as_posix())
    orgs = {norm(b): p for p, kind, labels in known if kind == 'organization' for b in [labels[0]]}
    links = {}
    for flag, values in (('affiliated_with', a.affiliated_with or []), ('maker', [a.maker] if a.maker else [])):
        for v in values:
            if norm(v) not in orgs:
                errors.append('--%s: no organisation note named »%s«; create it first' % (flag.replace('_', '-'), v))
            else:
                links.setdefault(flag, []).append('[[%s]]' % orgs[norm(v)].stem)
    try:
        actor = json.loads(Path(a.actor_file).read_text(encoding='utf-8'))
        note_id = '%s-%s' % (a.type, slug(name))
        event = actor_event(actor, note_id, a.date, [basis], action=term('extraction'))
    except (OSError, ValueError) as e:
        errors.append('--actor-file: %s' % e)
        note_id, event = None, None
    if note_id and any(load(p.read_text(encoding='utf-8'))[0].get('id') == note_id for p, _, _ in known):
        errors.append('the id %s is already in use' % note_id)
    meta = dict(id=note_id, type=a.type, origin=names.field('origin', 'agent'), method=names.field('method', 'extracted'),
                created=a.date, updated=a.date)
    if a.type == 'organization':
        meta['kind'] = a.kind
    if a.identity_incomplete:
        meta['identity'] = names.field('identity', 'incomplete')
    meta['aliases'] = list(dict.fromkeys([name] + aliases))
    meta.update(links)
    meta['ai_history'] = [event]
    body = '# %s\n\n%s %s\n' % (name, role if role.endswith(('.', '!', '?')) else role + '.', names.value('phrases', 'role_as_stated'))
    return errors, path, dump(meta, body), similar([name] + aliases, [(p.relative_to(root), k, l) for p, k, l in known])


def change_existing(root, a):
    """Give an existing actor note an alias (--alias) or its full name (--rename), with basis and ai_history."""
    import yaml
    from note_io import Note, actor_event
    from source_paths import bank_files, invalid_filename_chars
    names = bank_schema.names(root)
    errors = []
    clean = lambda x: unicodedata.normalize('NFC', ' '.join((x or '').split()))
    old, new, basis = clean(a.existing), clean(a.rename), clean(a.basis)
    aliases = [clean(x) for x in (a.alias or []) if clean(x)]
    known = existing_actors(root, names)
    hit = [(p, kind, labels) for p, kind, labels in known if norm(p.stem) == norm(old)]
    if not hit:
        return dict(errors=['no person, organisation or product note is called »%s«; --existing takes the note\'s file name' % old], apply=False)
    path, kind, labels = hit[0]
    old = unicodedata.normalize('NFC', path.stem)
    if a.type and a.type != kind:
        errors.append('%s is a %s, not a %s' % (path.relative_to(root).as_posix(), kind, a.type))
    for flag in ('name', 'role', 'kind', 'maker', 'affiliated_with', 'identity_incomplete'):
        if getattr(a, flag, None):
            errors.append('--%s is only for a new note' % flag.replace('_', '-'))
    if not new and not aliases:
        errors.append('give --alias or --rename')
    if not basis:
        errors.append('--basis is empty: say which source documents the name, and where')
    if new and invalid_filename_chars(new):
        errors.append('--rename must not contain %s (file names)' % ' '.join(invalid_filename_chars(new)))
    if new and norm(new) == norm(old):
        errors.append('the note is already called »%s«' % old)
    by_label = {}
    for p, _, ls in known:
        for b in ls:
            by_label.setdefault(norm(b), p)
    own = {norm(b) for b in labels}
    for label in ([new] if new else []) + aliases:
        other = by_label.get(norm(label))
        if other is not None and other != path:
            errors.append('»%s« is already the name or an alias of %s; if they are the same, use merge-duplicates'
                          % (label, other.relative_to(root).as_posix()))
    aliases = [x for x in aliases if norm(x) not in own and norm(x) != norm(new)]
    if not new and not aliases and not errors:
        errors.append('the note already carries the alias')
    new_path = path.with_name(new + '.md') if new else path
    if new:
        taken = {norm(p.name): p for p in bank_files(root, '*.md')}
        if norm(new_path.name) in taken and taken[norm(new_path.name)] != path:
            errors.append('another note already has this file name: %s' % taken[norm(new_path.name)].relative_to(root).as_posix())
    note = Note(path, a.date)
    try:
        actor = json.loads(Path(a.actor_file).read_text(encoding='utf-8'))
        scope = ([names.text('actor_scope_renamed', old=old, new=new, basis=basis)] if new else []) + \
                ([names.text('actor_scope_alias', aliases=', '.join('»%s«' % x for x in aliases), basis=basis)] if aliases else [])
        event = actor_event(actor, note.meta.get('id'), a.date, scope or [basis], action=term('extraction'))
    except (OSError, ValueError, TypeError) as e:
        errors.append('--actor-file: %s' % e)
        event = None
    result = dict(path=new_path.relative_to(root).as_posix(), apply=False)
    if new:
        import merge_notes
        merge_notes.R = root
        rel = lambda q: merge_notes.rel_path(q)
        files = merge_notes.candidates([path])
        relinked = sorted(set(merge_notes.relink(old, new, False, rel(path), rel(new_path), files, write=False)) - {path.relative_to(root).as_posix()})
        closed = {}
        for q in [path] + [root / x for x in relinked]:
            why = merge_notes.closed_without_owner(q)
            if why:
                closed[q.relative_to(root).as_posix()] = why
        result.update(renamed_from=path.relative_to(root).as_posix(), relinked=relinked, closed_without_owner=closed)
        if closed and a.apply and not a.owner_present:
            errors.append('closed without the owner; rename with the owner and --owner-present: '
                          + ', '.join('%s (%s)' % kv for kv in sorted(closed.items())))
    elif merge_notes_closed(root, path) and a.apply and not a.owner_present:
        errors.append('the note is closed without the owner (%s); add the alias with the owner and --owner-present' % merge_notes_closed(root, path))
    if errors:
        result['errors'] = errors
        return result
    current = [str(x) for x in (note.meta.get('aliases') or [])]
    wanted = list(dict.fromkeys(([new, old] if new else []) + current + aliases))
    result['aliases'] = wanted
    if not a.apply:
        return result
    note.set_items('aliases', [yaml.safe_dump([x], allow_unicode=True, width=1000).rstrip('\n') for x in wanted])
    note.events.append(event)
    if new:
        note.rest = re.sub(r'(?m)^# %s[ \t]*$' % re.escape(old), lambda m: '# ' + new, note.rest, count=1)
        note.path = new_path
    note.write()
    if new:
        path.unlink()
        merge_notes.relink(old, new, False, rel(path), rel(new_path), files)
    if (root / '00-System/types.json').exists():
        import navigation as nav
        new_text = nav.own_text(nav.Bank(root), new_path)
        if new_text is not None and new_text != new_path.read_text(encoding='utf-8'):
            new_path.write_text(new_text, encoding='utf-8')
    result['apply'] = True
    return result


def merge_notes_closed(root, path):
    """Why the note is closed to a change without the owner, or None (the rule of merge_notes.py)."""
    import merge_notes
    merge_notes.R = root
    return merge_notes.closed_without_owner(path)


def run(root, a):
    if getattr(a, 'existing', None):
        return change_existing(root, a)
    for flag in ('type', 'name', 'role'):
        if not getattr(a, flag, None):
            return dict(errors=['--%s is required for a new note' % flag], apply=False)
    if getattr(a, 'rename', None):
        return dict(errors=['--rename is only used with --existing'], apply=False)
    errors, path, data, near = plan(root, a)
    result = dict(path=path.relative_to(root).as_posix(), similar=near, apply=bool(a.apply and not errors))
    if errors:
        result['errors'] = errors
        return result
    if not a.apply:
        result['note'] = data.decode('utf-8')
        return result
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    if (root / '00-System/types.json').exists():
        import navigation as nav
        new_text = nav.own_text(nav.Bank(root), path)
        if new_text is not None and new_text != path.read_text(encoding='utf-8'):
            path.write_text(new_text, encoding='utf-8')
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--root', type=Path, default=ROOT)
    ap.add_argument('--type', choices=sorted(TYPES))
    ap.add_argument('--name')
    ap.add_argument('--existing', help="the file name of an existing actor note that gets --alias or --rename")
    ap.add_argument('--rename', help='with --existing: the full name; the old name is kept as an alias and the links follow')
    ap.add_argument('--owner-present', action='store_true', help="with --existing: the owner is in the session; needed when the change touches notes closed without the owner")
    ap.add_argument('--kind', help='organisation only: its kind by main activity')
    ap.add_argument('--alias', action='append')
    ap.add_argument('--affiliated-with', action='append')
    ap.add_argument('--maker')
    ap.add_argument('--role', help='the role as the source states it, one or two sentences')
    ap.add_argument('--basis', required=True, help='which source the name was read in, and where; becomes the scope of the ai_history entry')
    ap.add_argument('--identity-incomplete', action='store_true')
    ap.add_argument('--actor-file', required=True, type=Path)
    ap.add_argument('--date', default=datetime.date.today().isoformat())
    ap.add_argument('--apply', action='store_true')
    a = ap.parse_args()
    result = run(a.root.resolve(), a)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result.get('errors'):
        sys.exit(1)


if __name__ == '__main__':
    main()
