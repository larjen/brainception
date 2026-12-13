#!/usr/bin/env python3
"""Shared building block for traces: conversation logs, actor description and note history are written in the right place from the start.

Logs:
  python3 .system/scripts/traces.py new --category conversation|batch --title "<title>" --date <YYYY-MM-DD> \\
      --agent "<agent>" --model "<model>" --model-id <id> --evidence "<how the model is known>" \\
      [--model-version <v>] [--domain <domain> ...] [--owner-words "<owner's words>"] [--actor-out .local/work/actor.json]
  python3 .system/scripts/traces.py add --log <path-to-log.md> --heading "<section>" --text-file <file.md>
  python3 .system/scripts/traces.py domain --log <path-to-log.md> --domain <domain> [--domain <domain>] --date <YYYY-MM-DD>

`domain` gives a log its domains afterwards, e.g. the setup log once the bank has its first domain. It only writes the
`domains` field and `updated`; the domains must exist in the type registry, and other notes are refused.

  conversation  → 34-Conversations/<title>.md            (conversations with the owner: the owner's words, decisions, answers)
  conversation --project <Title> [--kind dialogue]  → 36-Projects/<Title>/<title>.md with part_of to the project
           (conversations about a project live in the project folder; see Project folders)
  batch  → .history/conversations/<title>.md   (mechanical batches: checks, maintenance, clean-up)

`new` writes the log's header and an actor file whose log field is the wikilink `ai_history` should point to.

Note history:
  python3 .system/scripts/traces.py history --note <note.md> --text-file <file.md> --date <YYYY-MM-DD> --actor-file <actor.json>

Text that a new check, correction or merge replaces is put unchanged in
`.history/notes/<note-id>.md`. The note gets `history:` the first time.
Own and endorsed notes are refused. Python and PyYAML only.
"""
import argparse, hashlib, json, re, sys
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
UNKNOWN = NAMES.field('marker', 'unknown')  # the marker for unknown in the bank's language
FOLDER_VALUE = NAMES.folder
import yaml
from note_io import slug

ROOT = Path(__file__).resolve().parents[2]
PLACES = {term('conversation'): Path(FOLDER_VALUE('conversations')), term('batch'): Path(term('.history/conversations'))}
PROJECTS = Path(FOLDER_VALUE('projects'))  # project folders: 36-Projects/<Title>/<Title>.md (Project folders)
NAVIGATION = re.compile(r'(?m)^## ' + re.escape(NAMES.heading('navigation')) + r'\n')  # nothing is written after the navigation section
HIST = Path(term('.history/notes'))
EVID = Path(term('.evidence'))
LINK_HEADING = '## ' + NAMES.heading('history_documentation')


def digest(b):
    return hashlib.sha256(b).hexdigest()


def project_folder(project_title, root=None):
    """The project folder 36-Projects/<Title>/ for a title or a path; it must exist with its project note <Title>.md."""
    root = Path(root or ROOT)
    rel = Path(str(project_title).strip().strip('/'))
    if rel.parts[:1] != (PROJECTS.name,):
        rel = PROJECTS / rel
    if len(rel.parts) != 2 or not (root / rel / (rel.name + '.md')).is_file():
        raise ValueError('project folder does not exist or lacks the project note ' + rel.name + '.md: ' + rel.as_posix())
    return rel


def log_path(category_name, title, project_title=None, root=None):
    if category_name not in PLACES:
        raise ValueError('the category must be a conversation or a batch')
    if '/' in title or '\\' in title or title.startswith('.'):
        raise ValueError('invalid title')
    if project_title:
        if category_name != term('conversation'):
            raise ValueError('only conversations live in the project folder; batches live in the archive')
        return project_folder(project_title, root) / (title + '.md')
    return PLACES[category_name] / (title + '.md')


def log_link(rel):
    """Wikilink that ai_history can use. Batch logs are hidden and linked by full path."""
    rel = Path(rel)
    return '[[' + (rel.stem if rel.parts[0] in (FOLDER_VALUE('conversations'), PROJECTS.name) else rel.with_suffix('').as_posix()) + ']]'


def new_log(category_name, title, date, agent, model, model_id, evidence, model_version=UNKNOWN, domains=None, owner_words=None, root=None,
            project_title=None, kind=None):
    root = Path(root or ROOT)
    type_list = root / '.system/types.json'
    type_list = json.loads(type_list.read_text(encoding='utf-8')) if type_list.exists() else {}
    valid = set(type_list['domains'] if 'domains' in type_list else json.loads((ROOT / '.system/types.json').read_text(encoding='utf-8'))['domains'])
    domains = list(domains or [])  # a log without --domain has no domain
    invalid = [d for d in domains if d not in valid]
    if invalid:  # an invalid domain is caught before the log is written
        raise ValueError('invalid domain %s; valid: %s' % (', '.join(invalid), ', '.join(sorted(valid))))
    from source_paths import invalid_filename_chars
    bad = invalid_filename_chars(title)
    if bad:  # the title becomes the file name; caught before the log is written, as for statements and sources
        raise ValueError('the title must not contain %s (file names)' % ' '.join(bad))
    rel = log_path(category_name, title, project_title, root)
    path = root / rel
    if path.exists():
        raise FileExistsError(rel.as_posix())
    meta = dict(id='conversation-' + slug(title)[:80], type='conversation', origin='agent', method=NAMES.field('method', 'generated'),
                created=date, updated=date, domains=list(domains))
    if category_name == term('batch'):
        meta['log_kind'] = term('batch')
    if kind:
        meta['kind'] = kind  # dialogue (optional_kinds.conversation in types.json)
    if project_title:
        meta['part_of'] = ['[[' + rel.parent.name + ']]']
    body = '# ' + title + '\n\n' + NAMES.text('trace_log_header', agent=agent, model=model, model_id=model_id, model_version=model_version) + '\n'
    if owner_words:
        body += '\n## ' + NAMES.heading('owner_words') + '\n\n' + owner_words.strip() + '\n'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('---\n' + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, width=110) + '---\n' + body, encoding='utf-8')
    actor = dict(agent=agent, model=model, model_version=model_version, model_id=model_id, evidence=evidence, log=log_link(rel))
    return rel, actor


def valid_domains(root):
    type_list = Path(root) / '.system/types.json'
    type_list = json.loads(type_list.read_text(encoding='utf-8')) if type_list.exists() else {}
    return set(type_list['domains'] if 'domains' in type_list else json.loads((ROOT / '.system/types.json').read_text(encoding='utf-8'))['domains'])


def set_domains(log, domains, date, root=None):
    """Give a conversation log its domains. Nothing else in the note changes but `updated`."""
    from note_io import Note
    root = Path(root or ROOT)
    path = (root / log) if not Path(log).is_absolute() else Path(log)
    domains = list(dict.fromkeys(domains or []))
    valid = valid_domains(root)
    invalid = [d for d in domains if d not in valid]
    if not domains or invalid:
        raise ValueError('invalid domain %s; valid: %s' % (', '.join(invalid) or '(none given)', ', '.join(sorted(valid))))
    note = Note(path, date)
    if note.meta.get('type') != 'conversation':
        raise ValueError('only a conversation log gets its domains here; other notes follow assign-topics')
    note.set_items('domains', ['- ' + d for d in domains])
    note.write()
    return path


def append(log, heading, text, root=None):
    root = Path(root or ROOT)
    path = (root / log) if not Path(log).is_absolute() else Path(log)
    old = path.read_text(encoding='utf-8')
    if not old.startswith('---\n'):
        raise ValueError('not a log')
    new_body = '\n\n## ' + heading.strip() + '\n\n' + text.strip() + '\n'
    m = NAVIGATION.search(old)
    if m:  # a log in a project folder has navigation at the bottom; the section goes in above it
        path.write_text(old[:m.start()].rstrip('\n') + new_body + '\n' + old[m.start():], encoding='utf-8')
    else:
        path.write_text(old.rstrip('\n') + new_body, encoding='utf-8')
    return path


def split_note(text):
    if not text.startswith('---\n'):
        raise ValueError('missing frontmatter')
    end = text.index('\n---\n', 4)
    return text[:end + 5], text[end + 5:]


def add_history(note, moved_text, date, actor, before=None, root=None, write_note=True, check_removed=False, action='triage'):
    """Put replaced text in the note's history file and make sure the note has history:.

    `before` is the note's bytes before the change (for the before-hash); otherwise the current note is used.
    Returns (new note text, path of the history file). With write_note=False only the history file is written,
    and the caller writes the returned note text itself. `action` is the ai_history action of a new history file:
    the task that moved the text (default `triage`, what tidy_history.py writes for a move).
    """
    root = Path(root or ROOT)
    note = Path(note).resolve()
    text = note.read_text(encoding='utf-8')
    front, body = split_note(text)
    meta = yaml.safe_load(front[4:-5]) or {}
    if meta.get('origin') == NAMES.field('origin', 'own') or meta.get('endorsement') or meta.get('type') == 'own_words':
        raise ValueError('own and endorsed notes are protected')
    if check_removed and moved_text.strip() in body:
        raise ValueError('the text is still in the note; remove or replace it in the note first')
    nid = meta['id']
    rel = (HIST / (nid + '.md')).as_posix()
    hp = root / rel
    before = before if before is not None else text.encode('utf-8')
    moved_text = moved_text if moved_text.endswith('\n') else moved_text + '\n'
    block = ('# ' + NAMES.text('trace_history_moved_heading', date_text=date) + '\n\n'
             + NAMES.text('trace_history_hashes', before=digest(before), moved=digest(moved_text.encode('utf-8'))) + '\n\n' + moved_text)
    if hp.exists():
        hp.write_text(hp.read_text(encoding='utf-8').rstrip('\n') + '\n\n' + block, encoding='utf-8')
    else:
        hd = dict(id=nid + term('-history'), type='system', origin='agent', method=NAMES.field('method', 'extracted'), created=date, updated=date,
                  snapshot_of=nid, note_path=note.relative_to(root).as_posix())
        if actor:
            hd['ai_history'] = [dict(date=date, action=action, note_id=nid, agent=actor['agent'], model=actor['model'],
                                     model_version=actor.get('model_version', UNKNOWN), model_id=actor.get('model_id', UNKNOWN),
                                     evidence=actor.get('evidence', UNKNOWN), log=actor['log'],
                                     scope=[NAMES.text('trace_history_scope')])]
        title = re.search(r'(?m)^# (.+)$', body)
        intro = '> ' + NAMES.text('trace_history_intro', title_text=title.group(1) if title else nid, note_path_value=note.relative_to(root).as_posix()) + '\n\n'
        hp.parent.mkdir(parents=True, exist_ok=True)
        hp.write_text('---\n' + yaml.safe_dump(hd, allow_unicode=True, sort_keys=False, width=110) + '---\n' + intro + block, encoding='utf-8')
    if not re.search(r'(?m)^history:', front):
        anchor = re.search(r'(?m)^ai_history:', front)
        line = 'history: ' + rel + '\n'
        front = front[:anchor.start()] + line + front[anchor.start():] if anchor else front[:-4] + line + '---\n'
    # No link in the body: the archive is hidden and cannot be opened in Obsidian; `history:` is the trace.
    new = front + body
    if write_note:
        note.write_text(new, encoding='utf-8')
    return new, rel


def add_evidence(note, check_text, date, actor, root=None, write_note=True):
    """Put the text of a source check in the note's evidence file and make sure the note has evidence_file:.

    The evidence file holds what backs the note's check_depth: every check of the statement against the original, with
    its source location or verbatim quote. It is not history: the validator and the agent read it, and it is never
    deleted. Returns (new note text, path of the evidence file); with write_note=False the caller writes the note.
    """
    root = Path(root or ROOT)
    note = Path(note).resolve()
    text = note.read_text(encoding='utf-8')
    front, body = split_note(text)
    meta = yaml.safe_load(front[4:-5]) or {}
    if meta.get('origin') == NAMES.field('origin', 'own') or meta.get('endorsement') or meta.get('type') == 'own_words':
        raise ValueError('own and endorsed notes are protected')
    nid = meta['id']
    rel = (EVID / (nid + '.md')).as_posix()
    ep = root / rel
    check_text = check_text if check_text.endswith('\n') else check_text + '\n'
    if ep.exists():
        ep.write_text(ep.read_text(encoding='utf-8').rstrip('\n') + '\n\n' + check_text, encoding='utf-8')
    else:
        ed = dict(id=nid + term('-evidence'), type='system', origin='agent', method=NAMES.field('method', 'extracted'), created=date, updated=date,
                  evidence_of=nid, note_path=note.relative_to(root).as_posix())
        if actor:
            ed['ai_history'] = [dict(date=date, action='triage', note_id=nid, agent=actor['agent'], model=actor['model'],
                                     model_version=actor.get('model_version', UNKNOWN), model_id=actor.get('model_id', UNKNOWN),
                                     evidence=actor.get('evidence', UNKNOWN), log=actor['log'],
                                     scope=[NAMES.text('trace_evidence_scope')])]
        title = re.search(r'(?m)^# (.+)$', body)
        intro = '> ' + NAMES.text('trace_evidence_intro', title_text=title.group(1) if title else nid, note_path_value=note.relative_to(root).as_posix()) + '\n\n'
        ep.parent.mkdir(parents=True, exist_ok=True)
        ep.write_text('---\n' + yaml.safe_dump(ed, allow_unicode=True, sort_keys=False, width=110) + '---\n' + intro + check_text, encoding='utf-8')
    if not re.search(r'(?m)^evidence_file:', front):
        anchor = re.search(r'(?m)^(?:history|ai_history):', front)
        line = 'evidence_file: ' + rel + '\n'
        front = front[:anchor.start()] + line + front[anchor.start():] if anchor else front[:-4] + line + '---\n'
    new = front + body
    if write_note:
        note.write_text(new, encoding='utf-8')
    return new, rel


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    n = sub.add_parser('new')
    n.add_argument('--category', required=True, choices=sorted(PLACES))
    n.add_argument('--title', required=True)
    n.add_argument('--date', required=True)
    n.add_argument('--agent', required=True)
    n.add_argument('--model', required=True)
    n.add_argument('--model-id', required=True)
    n.add_argument('--model-version', default=UNKNOWN)
    n.add_argument('--evidence', required=True)
    n.add_argument('--domain', action='append')
    n.add_argument('--owner-words', help="the owner's words, verbatim")
    n.add_argument('--actor-out', type=Path)
    n.add_argument('--project', help='project title or folder: the log is written in %s/<Title>/ with part_of' % NAMES.folder('projects'))
    n.add_argument('--kind', choices=[NAMES.field('kind', 'dialogue', 'conversation')], help='dialogue log (kind: %s)' % NAMES.field('kind', 'dialogue', 'conversation'))
    t = sub.add_parser('add')
    t.add_argument('--log', required=True)
    t.add_argument('--heading', required=True)
    g = t.add_mutually_exclusive_group(required=True)
    g.add_argument('--text')
    g.add_argument('--text-file', type=Path)
    dm = sub.add_parser('domain')
    dm.add_argument('--log', required=True)
    dm.add_argument('--domain', action='append', required=True)
    dm.add_argument('--date', required=True)
    h = sub.add_parser('history')
    h.add_argument('--note', required=True, type=Path)
    h.add_argument('--text-file', required=True, type=Path)
    h.add_argument('--date', required=True)
    h.add_argument('--actor-file', required=True, type=Path)
    a = ap.parse_args()
    if a.cmd == 'new':
        rel, actor = new_log(a.category, a.title, a.date, a.agent, a.model, a.model_id, a.evidence, a.model_version, a.domain, a.owner_words,
                             project_title=a.project, kind=a.kind)
        if a.actor_out:
            a.actor_out.parent.mkdir(parents=True, exist_ok=True)
            a.actor_out.write_text(json.dumps(actor, ensure_ascii=False), encoding='utf-8')
        print(json.dumps(dict(log=rel.as_posix(), actor=actor), ensure_ascii=False, indent=1))
    elif a.cmd == 'add':
        text = a.text if a.text is not None else a.text_file.read_text(encoding='utf-8')
        print(append(a.log, a.heading, text))
    elif a.cmd == 'domain':
        try:
            print(set_domains(a.log, a.domain, a.date))
        except ValueError as e:
            sys.exit(str(e))
    else:
        actor = json.loads(a.actor_file.read_text(encoding='utf-8'))
        _, rel = add_history(a.note, a.text_file.read_text(encoding='utf-8'), a.date, actor, check_removed=True)
        print(rel)


if __name__ == '__main__':
    main()
