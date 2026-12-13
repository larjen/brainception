"""Publish the approved source form without rewriting the source's words or subject status."""
import copy
import os
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
import re
from source_paths import find_source, reading_path, resolve_link, rebase_wikilinks, active_block_links
from text_check import digest
from pdf_contract import load_note, inside, FORMATS, inspect_reading
from pdf_publish import note_bytes, actor_event, commit_files


def short_source(root, source, before, body, actor, date):
    """The short source text is supplied by the agent after reading; the tool invents no summary."""
    data, old = load_note(source)
    if data.get('origin') == NAMES.field('origin', 'own') or data.get('endorsement'):
        raise ValueError('Own or endorsed notes are protected')
    title = re.search(r'^# .+$', old, re.M)
    new_title = re.search(r'^# .+$', body, re.M)
    if not title or not new_title or title[0] != new_title[0] or body.startswith('---'):
        raise ValueError("The source note's title must be kept; supply only Markdown without metadata")
    for section in (NAMES.heading('citation'), NAMES.heading('read_source'), NAMES.heading('assessment')):
        if '## ' + section not in body:
            raise ValueError('Short source note is missing the section ' + section)
    # A repeat uses the existing history link and produces no new history.
    historical = inside(root, data['source_history']) if data.get('source_history') else (
        source.parent / NAMES.sub('historic_notes') / (NAMES.text('edition_before', name=NAMES.text('source_note_file'), date=date) + ' — ' + digest(before)[:16]) / (NAMES.text('source_note_file') + '.md'))
    relative = Path(os.path.relpath(historical, source.parent)).as_posix()
    body = body.rstrip() + '\n\n## ' + NAMES.heading('history_documentation') + '\n\n[' + NAMES.text('source_form_previous_note_link') + '](<' + relative + '>)\n'
    hd = dict(id=data['id'] + term('-history-') + digest(before)[:16], type='system', origin='agent',
              method=NAMES.field('method', 'extracted'), created=date, updated=date, snapshot_of=data['id'],
              snapshot_sha256=digest(before), ai_history=[actor_event(actor, data['id'], date,
              [NAMES.text('source_form_scope_history_kept')])])
    def relink(m):
        target = m[1].strip('<>')
        if re.match(r'^[a-zA-Z]+:|^#', target):
            return m[0]
        from urllib.parse import unquote
        path, mark, fragment = target.partition('#')
        resolved = (source.parent / unquote(path)).resolve()
        return '](<' + Path(os.path.relpath(resolved, historical.parent)).as_posix() + (mark + fragment if mark else '') + '>)'
    historical_bytes = note_bytes(hd, '> ' + NAMES.text('source_form_historic_banner') + '\n\n' + rebase_wikilinks(root, re.sub(r'\]\(([^)]+)\)', relink, old), source))
    if data.get('source_history'):
        historical_bytes = historical.read_bytes()
    return body, historical, historical_bytes


def publish_form(root, source, source_note, actor, date, apply=False):
    """Short source and clean existing non-PDF reading edition; a PDF requires publication with a page check."""
    root = Path(root).resolve()
    source = find_source(root, source)
    before = source.read_bytes()
    data, oldbody = load_note(source)
    log = resolve_link(root, actor.get('log', '')[2:-2], source)
    if log is None or load_note(log)[0].get('type') != 'conversation':
        raise ValueError('Create the actual conversation log first')
    body, history, history_bytes = short_source(root, source, before, source_note, actor, date)
    files, expected, readings = {}, {}, []
    for material in data.get('materials', []):
        if not reading_path(material.get('path', '')):
            continue
        path = inside(root, material['path'])
        rb = path.read_bytes()
        expected[path] = rb
        if digest(rb) != material.get('sha256'):
            raise ValueError("The reading edition's registered hash does not match")
        rd, text = load_note(path)
        if rd.get('origin') == NAMES.field('origin', 'own') or rd.get('endorsement'):
            raise ValueError('An own or endorsed reading edition is protected')
        if rd.get('format') in FORMATS:
            control = inspect_reading(root, path)
            readings.append(path)
            continue
        original = inside(root, rd['material_path'])
        if original.suffix.lower() == '.pdf':
            raise ValueError('A PDF requires Docling and a page check; a PDF reading edition cannot be approved by a form change')
        if digest(original.read_bytes()) != rd['material_sha256']:
            raise ValueError('The original has changed; resolve that first')
        if rd.get('presentation') == term('clean-v1'):
            inspect_generic(root, path, rd, text)
            readings.append(path)
            continue
        # Links to the edition's block anchors are resolved before the form change, never moved to an arbitrary paragraph
        # or a whole transcript.
        linked = active_block_links(root, path)
        if linked:
            raise ValueError('Non-PDF has active block links; resolve them before the form change: ' + linked[0])
        # Only the extraction's block syntax is removed. Words, table cells and timecodes are kept.
        clean = re.sub(r'(?m)(?<!\\)\s*\^p\d{4}-b\d{4}[ \t]*$', '', text).lstrip('\n')
        clean = clean.rstrip() + '\n'
        rh = path.parent / NAMES.sub('historic_notes') / (NAMES.text('edition_before', name=NAMES.file('reading_edition'), date=date) + ' — ' + digest(rb)[:16])
        rd = copy.deepcopy(rd)
        rd.update(updated=date, presentation=term('clean-v1'), text_export=path.with_suffix('.txt').relative_to(root).as_posix())
        rd['ai_history'] = rd.get('ai_history', []) + [actor_event(actor, rd['id'], date,
            [NAMES.text('source_form_scope_anchors_moved')])]
        files[path.with_suffix('.txt')] = clean.encode('utf-8')
        files[rh / term('Reading-edition-before.txt')] = rb
        rd['presentation_manifest'] = (rh / term('form-check.json')).relative_to(root).as_posix()
        from pdf_publish import json_bytes
        files[path] = note_bytes(rd, clean)
        files[rh / term('form-check.json')] = json_bytes(dict(format=term('source-form-v1'), previous_sha256=digest(rb),
            original_sha256=rd['material_sha256'], body_sha256=digest(clean),
            removed_syntax='v1-block-anchors-only'))
        material.update(sha256=digest(files[path]), bytes=len(files[path]))
        readings.append(path)
    if not readings:
        raise ValueError('The source has no reading edition; prepare it first')
    if data.get('presentation') == term('short-v1') and body.strip() == oldbody.strip() and not files:
        return dict(status=term('unchanged'), source_id=data['id'], files=0)
    files[history] = history_bytes
    snapshot = history.with_name(term('Source-note-before.txt'))
    if not snapshot.exists():
        files[snapshot] = before
    data.update(updated=date, presentation=term('short-v1'), source_history=history.relative_to(root).as_posix())
    data['ai_history'] = data.get('ai_history', []) + [actor_event(actor, data['id'], date,
        [NAMES.text('source_form_scope_form_approved')], action='triage')]
    files[source] = note_bytes(data, body)
    for path in files:
        expected.setdefault(path, path.read_bytes() if path.exists() else None)
    expected[source] = before
    def check():
        for p in readings:
            rd, text = load_note(p)
            if rd.get('presentation') == term('clean-v1'):
                inspect_generic(root, p, rd, text)
    # An isolated preview also checks the transformation proof before writing.
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        preview = Path(tmp)
        for path, content in files.items():
            q = preview / path.relative_to(root)
            q.parent.mkdir(parents=True, exist_ok=True)
            q.write_bytes(content)
        for path in readings:
            rd, _ = load_note(path)
            original = inside(root, rd['material_path'])
            q = preview / original.relative_to(root)
            q.parent.mkdir(parents=True, exist_ok=True)
            q.write_bytes(original.read_bytes())
            if path in files:
                inspect_generic(preview, preview / path.relative_to(root))
    if apply:
        commit_files(files, expected, check)
    return dict(status=term('published') if apply else term('ready-to-publish'), source_id=data['id'], files=len(files))


def inspect_generic(root, path, data=None, body=None):
    """A form check is no upgrade of the text's quality or coverage."""
    if data is None:
        data, body = load_note(path)
    if data.get('presentation') != term('clean-v1'):
        return
    from pdf_contract import read_json
    mf = inside(root, data['presentation_manifest'])
    m = read_json(mf)
    original = inside(root, data['material_path'])
    if digest(original.read_bytes()) != data['material_sha256'] or m['original_sha256'] != data['material_sha256']:
        raise ValueError("The original's hash differs from the form check")
    before = mf.with_name(term('Reading-edition-before.txt')).read_bytes()
    if digest(before) != m['previous_sha256']:
        raise ValueError('The historical reading edition has changed')
    # Saved v1 metadata is kept in the snapshot; check the exact mechanical transformation.
    oldbody = before.decode('utf-8').split('---', 2)[2]
    expected = re.sub(r'(?m)(?<!\\)\s*\^p\d{4}-b\d{4}[ \t]*$', '', oldbody).lstrip('\n').rstrip() + '\n'
    if body.lstrip('\n') != expected or digest(expected) != m['body_sha256']:
        raise ValueError('The clean reading edition differs from the documented form change')
    if inside(root, data['text_export']).read_bytes() != expected.encode('utf-8'):
        raise ValueError('The clean text export differs from the reading edition')


def inspect_source(root, path, data=None):
    if data is None:
        data, _ = load_note(path)
    if data.get('presentation') != term('short-v1'):
        return
    history = inside(root, data['source_history'])
    hd, _ = load_note(history)
    snapshot = history.with_name(term('Source-note-before.txt'))
    if hd.get('snapshot_of') != data['id'] or digest(snapshot.read_bytes()) != hd.get('snapshot_sha256'):
        raise ValueError("The source note's original text is missing or has changed")
