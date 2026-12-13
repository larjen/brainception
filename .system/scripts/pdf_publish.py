"""Publish a locally reviewed PDF reading edition with version preservation and stable ids."""
import copy
import json
import os
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
UNKNOWN = NAMES.field('marker', 'unknown')  # the marker for unknown in the bank's language
FOLDER_VALUE = NAMES.folder
import re
import tempfile
import yaml
from source_paths import find_source, reading_path, resolve_link, rebase_wikilinks
from text_check import digest
from pdf_three_layers import apply_review
from pdf_contract import (inside, load_note, read_json, safe_markdown, inspect_reading, FORMATS, seen_errors,
    supplement_manifest, raw_from_text_layer, TEXT_LAYER_FORMAT, TEXT_LAYER_EXTRACTOR, SHORT_BROWSER_PRINTOUT,
    extractor_tool, marking_errors, transcribed_pages)

def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8')

from note_io import note_bytes, actor_event  # shared with the scripts that need no PDF module

def commit_files(files, expected, validate=None):
    """Pre-checked files; reject concurrent changes and roll back our own partial writes."""
    for path in files:
        actual = path.read_bytes() if path.exists() else None
        if actual != expected[path]:
            raise ValueError('The file has changed since the trial run: ' + str(path))
    written = []
    try:
        for path, data in files.items():
            if (path.read_bytes() if path.exists() else None) != expected[path]:
                raise ValueError('Concurrent change: ' + str(path))
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                temp = Path(stream.name)
                stream.write(data)
            try:
                os.replace(temp, path)
            finally:
                temp.unlink(missing_ok=True)
            written.append(path)
        if validate:
            validate()
    except Exception:
        for path in reversed(written):
            if path.read_bytes() != files[path]:
                continue  # Never overwrite someone else's later work.
            if expected[path] is None:
                path.unlink()
            else:
                path.write_bytes(expected[path])
        raise

def comparison_errors(bundle, pdf, reviews, count, texts=None, text_layer_path=False):
    """Findings from page_compare.py that the page review has not settled.

    A page that must be seen as an image (scan, text Docling lost, invisible text) must not only be
    compared as text; a lost fragment must be inserted or mentioned before the page is checked; and a
    web address or DOI in the corrected text must be in the text layer or mentioned in an observation. An address from
    a checked supplement comes from the web edition and is mentioned there.

    For a short browser printout from the text layer the raw text is the text layer itself, so the comparison
    with the page image is what can require the image: invisible text and images on the page. Text from the text layer
    that the corrected text removed must be mentioned in an observation, an open item or preserved metadata,
    whatever the page's status."""
    try:
        from page_compare import compare, image_reason, lost, undecided
        report = compare(bundle, pdf, reviews)
    except ImportError as error:
        raise ValueError('The page comparison needs pypdfium2; run with local_env.py --run pdf (or --run docling for a Docling package)') from error
    errors = []
    for p in range(1, count + 1):
        entry, review = report['pages'][str(p)], reviews[str(p)]
        reason = image_reason(entry)
        if reason and review.get('seen_as') != term('image'):
            errors.append(f'Page {p}: must be seen as an image, because {reason}')
        if review.get('status') == term('checked'):
            for stump in entry.get('undecided', []):
                errors.append(f'Page {p}: the text layer has "{stump}", which is neither inserted nor mentioned in an observation')
        notes = ''.join(x for x in review.get('observations') or [] if isinstance(x, str))
        notes += ''.join(s.get('url', '') + s.get('text', '') for s in review.get('supplements') or [] if isinstance(s, dict))
        notes = notes.replace(' ', '')
        if text_layer_path:
            page_part = read_json(inside(bundle, f'docling-pages/{p:03d}.json'))
            reason_text = ('the page has images that the text layer does not render' if page_part.get('figures') or page_part.get('images')
                     else 'the page has vector graphics (for example a diagram or QR code) that the text layer does not render' if page_part.get('vector_graphics')
                     else None)
            if reason_text and review.get('seen_as') != term('image'):
                errors.append(f'Page {p}: must be seen as an image, because {reason_text}')
            layer = {x['page']: x.get('text') or '' for x in read_json(bundle / 'raw-pdf.json')['pages']}[p]
            for stump in undecided(lost(layer, texts[p]), texts[p], review):
                errors.append(f'Page {p}: the text layer has "{stump}", which was removed without being mentioned')
        for address in entry.get('addresses', []):
            if address not in notes:
                errors.append(f'Page {p}: the address "{address}" is not written like that in the text layer')
    return errors

def same_version(root, manifest_path, bundle, bm, reviews):
    """The id of the note's current version if its manifest records the same bundle files, page check and supplement label.
    Why: a version is recognised by its recorded contents, not by how its id was computed, so the same contents are not
    published again as a new version."""
    from pdf_contract import SUPPLEMENT_LABEL
    path = Path(root) / manifest_path if manifest_path else None
    if not path or not path.exists():
        return None
    m = read_json(path)
    rec, page_check = m.get('artifacts') or {}, term('page-check.json')  # file names in the bank's language
    if m.get('format') != term('source-extract-v3-bundle-1') or m.get('supplement_label') != SUPPLEMENT_LABEL:
        return None
    if rec.get(page_check) != digest(json_bytes(reviews)):
        return None
    if any(rec.get(name) != digest(inside(bundle, name).read_bytes()) for name in bm['artifacts']):
        return None
    return m.get('revision')


def publish(root, source, bundle, reviews_path, actor, date, apply=False, source_note=None, replaces=None):
    root, bundle = Path(root).resolve(), Path(bundle).resolve()
    source = find_source(root, source)
    source_before = source.read_bytes()
    sd, source_body = load_note(source)
    if source.read_bytes() != source_before:
        raise ValueError('The source changed while being read')
    if sd.get('origin') == NAMES.field('origin', 'own') or sd.get('endorsement'):
        raise ValueError('Own or endorsed notes are not changed by PDF publishing')
    log = resolve_link(root, actor.get('log', '')[2:-2], source)
    if log is None or load_note(log)[0].get('type') != 'conversation':
        raise ValueError('First create the actual conversation log from the actor details')
    actor_event(actor, sd['id'], date, ['PDF publishing'])
    bm = read_json(bundle / 'bundle.json')
    if bm.get('format') not in ('docling-bank-input-v1', TEXT_LAYER_FORMAT) or (bundle / 'failure.json').exists():
        raise ValueError('A finished Docling or text layer package is missing')
    text_layer_path = bm['format'] == TEXT_LAYER_FORMAT
    if type(bm.get('total_pages')) is not int or bm['total_pages'] < 1:
        raise ValueError('The work package must have a positive PDF page count')
    required = {'raw-pdf.json', 'extraction.json'}
    for p in range(1, bm['total_pages'] + 1):
        required.update({f'docling-pages/{p:03d}.json', f'docling-pages/{p:03d}-reading.txt', f'docling-pages/{p:03d}-all-text.txt'})
    if not isinstance(bm.get('artifacts'), dict) or set(bm['artifacts']) != required:
        raise ValueError('The work package must contain exactly all raw page exports; no other files')
    for name, sha in bm['artifacts'].items():
        if digest(inside(bundle, name).read_bytes()) != sha:
            raise ValueError('Raw result changed since the Docling run: ' + name)
    matches = []
    for material in sd.get('materials', []):
        if material.get('path', '').lower().endswith('.pdf') and material.get('kind') == term('original-file'):
            pdf = inside(root, material['path'])
            actual = digest(pdf.read_bytes())
            if actual == bm['source_sha256'] and actual == material.get('sha256'):
                matches.append((material, pdf))
    # Several origin entries may legitimately point to the same preserved file.
    matches = list({pdf: (material, pdf) for material, pdf in matches}.values())
    if len(matches) != 1:
        raise ValueError('The work package does not match exactly one registered PDF original on the source')
    material, pdf = matches[0]
    count = bm['total_pages']
    native = read_json(bundle / 'raw-pdf.json')
    if native.get('source_sha256') != bm['source_sha256'] or [x['page'] for x in native['pages']] != list(range(1, count + 1)):
        raise ValueError('The native text of the whole PDF version must be kept')
    extraction = read_json(bundle / 'extraction.json')
    if text_layer_path:
        # only short browser printouts, and the raw text must be the text layer itself.: a package made
        # without Docling may be of any length, and it is marked as such in the reading edition.
        if count > SHORT_BROWSER_PRINTOUT and extraction.get('without_docling') is not True:
            raise ValueError(f'The text layer route is only for short browser printouts (at most {SHORT_BROWSER_PRINTOUT} pages); use Docling, '
                             'or, when the owner has said no to the package pdf-full, make the package with --text-layer --without-docling')
        if extraction.get('tool') != term('pdf-text-layer'):
            raise ValueError('The text layer package must be made by prepare_sources.py --text-layer')
        wrong = raw_from_text_layer(native, {p: inside(bundle, f'docling-pages/{p:03d}-reading.txt').read_text(encoding='utf-8')
                                             for p in range(1, count + 1)})
        if wrong:
            raise ValueError('; '.join(wrong))
    reviews = read_json(reviews_path)
    if set(reviews) != {str(p) for p in range(1, count + 1)}:
        raise ValueError('A page review is missing for one or more PDF pages')
    texts, partial, metadata = {}, [], []
    seen = seen_errors(reviews, {str(p): inside(bundle, f'docling-pages/{p:03d}-reading.txt').read_text(encoding='utf-8')
                                 for p in range(1, count + 1)})
    if seen:
        raise ValueError('The page review does not tell the truth about how the pages were reviewed:\n' + '\n'.join(seen))
    for p in range(1, count + 1):
        review = reviews[str(p)]
        for field in ['agent', 'model', 'model_version', 'model_id']:
            if not isinstance(review.get(field), str) or not review[field]:
                raise ValueError(f'Page {p}: the reviewer\'s model trace is missing {field}')
        if not isinstance(review.get('observations'), list) or not review['observations']:
            raise ValueError(f'Page {p}: describe what was actually reviewed')
        rawpath = f'docling-pages/{p:03d}-reading.txt'
        if review.get('raw_file') != rawpath:
            raise ValueError(f'Page {p}: the review points to the wrong raw text')
        raw = inside(bundle, rawpath).read_text(encoding='utf-8')
        text, _, status, issues = apply_review(raw, review, bm['source_sha256'], digest(raw), p)
        texts[p] = text
        if status != term('checked'):
            partial.append(p)
        if any(not isinstance(x, str) or not x.strip() for x in issues):
            raise ValueError(f'Page {p}: a specific uncertainty must be text')
        if review.get('reading_file') != f'docling-pages/{p:03d}' + term('-checked.txt'):
            raise ValueError(f'Page {p}: wrong destination for the checked text')
        for field in review.get('preserved_metadata', []):
            if not isinstance(field, str):
                raise ValueError('Print metadata must be text')
            if field not in metadata:
                metadata.append(field)
    supplements = supplement_manifest(texts, reviews, root)
    unmarked = marking_errors(extraction, reviews)
    if unmarked:
        raise ValueError('The page review does not say how the text was made:\n' + '\n'.join(unmarked))
    tool_name = extractor_tool(extraction, reviews) if text_layer_path else 'Docling'
    transcribed = transcribed_pages(reviews)
    found = comparison_errors(bundle, pdf, reviews, count, texts, text_layer_path)
    if found:
        raise ValueError('The page comparison has unsettled findings:\n' + '\n'.join(found))
    existing = None
    for item in sd.get('materials', []):
        if reading_path(item.get('path', '')):
            candidate = inside(root, item['path'])
            rd, oldbody = load_note(candidate)
            if rd.get('material_path') == material['path']:
                existing = (candidate, rd, oldbody)
                reading_before = candidate.read_bytes()
                break
    replaced_material = None
    if replaces and not existing:
        # The owner has decided that a new original of the same source replaces the old one (ingest-source step 2.2). The
        # existing reading edition is then renewed as a new version instead of a new reading edition beside it; id, quotes
        # and history are kept, and the old original must still be unchanged in materials.
        target = (root / replaces).resolve() if not Path(replaces).is_absolute() else Path(replaces).resolve()
        hit = [item for item in sd.get('materials', []) if reading_path(item.get('path', '')) and inside(root, item['path']) == target]
        if not hit:
            raise ValueError('--replace-reading: the reading edition is not a material in the source note')
        rd0, body0 = load_note(target)
        kept = [m for m in sd.get('materials', []) if m.get('kind') == term('original-file') and m.get('path') == rd0.get('material_path')]
        if not kept or not inside(root, kept[0]['path']).is_file() or digest(inside(root, kept[0]['path']).read_bytes()) != kept[0].get('sha256'):
            raise ValueError('--replace-reading: the old original must still be unchanged in materials')
        if rd0.get('material_path') == material['path']:
            raise ValueError('--replace-reading: the reading edition is already based on this material')
        replaced_material = rd0.get('material_path')
        existing = (target, rd0, body0)
        reading_before = target.read_bytes()
    elif replaces:
        raise ValueError('--replace-reading is only used when the material does not already have a reading edition')
    folder = source.parent
    if existing:
        reading, rd, oldbody = existing
        if rd.get('origin') == NAMES.field('origin', 'own') or rd.get('endorsement'):
            raise ValueError('Own or endorsed reading edition is protected')
        rd = copy.deepcopy(rd)
        material_id = rd['material_id']
    else:
        key = bm['source_sha256']
        registry = root / term('00-Settings/curation/shrunk-attachments.json')
        if registry.exists():
            for x in read_json(registry)['files']:
                if x['path'] == material['path']:
                    key = x['original_sha256']
        material_id = 'mat-' + key
        ident = 'source-text-' + key[:12]
        ids = {load_note(p)[0].get('id') for p in (root / FOLDER_VALUE('sources')).rglob((NAMES.file('reading_edition') + '*.md'))}
        if ident in ids:
            ident += '-' + digest(sd['id'])[:8]
        if ident in ids:
            raise ValueError('The reading edition\'s id is not unique')
        number = 1
        while True:
            reading = folder / (NAMES.file('reading_edition') + (f' {number}' if number > 1 else '') + '.md')
            if not reading.exists():
                break
            number += 1
        rd = dict(id=ident, type='source_text', origin='agent', method=NAMES.field('method', 'extracted'), created=date,
                  domains=sd['domains'], source_ids=[sd['id']], material_id=material_id,
                  language=UNKNOWN)
        oldbody = ''
    # The supplement label is part of the version, so a new label gives a new version instead of "unchanged".
    # Without supplements the version is as before, so an unchanged republication is still unchanged.
    inputs = dict(bundle=bm, reviews=reviews, presentation=term('clean-v3'))
    if any(isinstance(r, dict) and r.get('supplements') for r in reviews.values()):
        from pdf_contract import SUPPLEMENT_LABEL
        inputs['supplement_label'] = SUPPLEMENT_LABEL
    revision = same_version(root, rd.get('text_manifest'), bundle, bm, reviews) \
        or digest(json_bytes(inputs))[:24]
    base = folder / NAMES.sub('text_extracts') / material_id / NAMES.sub('versions') / revision
    mf = base / term('reading-manifest.json')
    if rd.get('text_manifest') == mf.relative_to(root).as_posix():
        inspect_reading(root, reading)
        if source_note is not None:
            from source_form import publish_form
            return publish_form(root, source, source_note, actor, date, apply)
        return dict(status=term('unchanged'), source_id=sd['id'], reading=reading.relative_to(root).as_posix(), revision=revision)
    if base.exists():
        raise FileExistsError('Another publication already exists at the version path; no files are overwritten')
    files = {}
    for name in bm['artifacts']:
        files[inside(base, name)] = inside(bundle, name).read_bytes()
    files[base / term('page-check.json')] = json_bytes(reviews)
    old_anchors = []
    historical = None
    if existing:
        from pdf_contract import blocks
        # A text edition of the same source (e.g. from XML or a web page) has inline anchors instead of a manifest;
        # they are kept so existing citations can be moved to the PDF edition.
        old_anchors = (list(inspect_reading(root, reading)['blocks'])
                       if rd.get('format') in FORMATS else list(blocks(oldbody)))
        historical = folder / NAMES.sub('historic_notes') / (NAMES.text('edition_before', name=NAMES.file('reading_edition'), date=date) + ' — ' + digest(reading.read_bytes())[:16]) / (NAMES.file('reading_edition') + '.md')
        if historical.exists():
            raise FileExistsError('A historical reading edition already exists; the version preservation needs a review')
        files[base / term('reading-edition-before.txt')] = reading_before
        files[base / term('source-note-before.txt')] = source_before
        # The exact old frontmatter is in the .txt snapshot. History is system material,
        # so a later changed PDF does not give a false, current source_text approval.
        hd = dict(id=rd['id'] + term('-history-') + digest(reading.read_bytes())[:16], type='system',
            origin='agent', method=NAMES.field('method', 'extracted'), created=date, updated=date,
            snapshot_of=rd['id'], snapshot_sha256=digest(reading.read_bytes()),
            original_sha256=rd.get('material_sha256'),
            ai_history=[actor_event(actor, rd['id'], date, [NAMES.text('pdf_publish_history_scope')])])
        # Full wikilinks are kept. Relative PDF links are adjusted to the new folder.
        def relink(match):
            original_target = match[1]
            if re.match(r'^[a-zA-Z]+:|^#', original_target):
                return match[0]
            rawpath, mark, fragment = original_target.strip('<>').partition('#')
            from urllib.parse import unquote
            target = (reading.parent / unquote(rawpath)).resolve()
            if target.suffix.lower() == '.pdf' and (not target.is_file() or digest(target.read_bytes()) != rd.get('material_sha256')):
                return NAMES.text('pdf_publish_historical_pdf', sha256=str(rd.get('material_sha256')))
            relative = Path(os.path.relpath(target, historical.parent)).as_posix()
            return '](<' + relative + (mark + fragment if mark else '') + '>)'
        hbody = rebase_wikilinks(root, re.sub(r'\]\(([^)]+)\)', relink, oldbody), reading)
        files[historical] = note_bytes(hd, '> ' + NAMES.text('pdf_publish_historical_banner') + '\n\n' + hbody)
    rd.update(format=term('source-extract-v3'), updated=date, material_path=material['path'],
        material_sha256=bm['source_sha256'], page_count=count, coverage=term('partial') if partial else term('full'),
        poor_pages=partial, ocr_pages=list(range(1, count + 1)),
        extractor=dict(name=NAMES.text('pdf_publish_extractor', tool=tool_name), version=extraction['version']),
        review_manifest=(base / term('page-check.json')).relative_to(root).as_posix(),
        text_manifest=mf.relative_to(root).as_posix())
    if sd.get('confidential') is True:  # the reading edition carries its source's mark and reasons
        rd['confidential'], rd['confidential_reasons'] = True, list(sd.get('confidential_reasons') or [])
    rd['ai_history'] = rd.get('ai_history', []) + [actor_event(actor, rd['id'], date,
        [NAMES.text('pdf_publish_published_scope', count=count, partial=partial),
         NAMES.text('pdf_publish_preserved_scope')]
        + ([NAMES.text('pdf_publish_without_docling_scope')] if extraction.get('without_docling') is True else [])
        + ([NAMES.text('pdf_publish_transcribed_scope', pages=', '.join(map(str, transcribed)),
                       agent=reviews[str(transcribed[0])]['agent'], model=reviews[str(transcribed[0])]['model'])] if transcribed else [])
        + ([NAMES.text('pdf_publish_basis_changed_scope', old=replaced_material, new=material['path'])] if replaced_material else []))]
    from pdf_contract import render_clean, SUPPLEMENT_LABEL
    title = re.search(r'^# .+$', oldbody, re.M)
    title = title[0] if title else '# ' + NAMES.text('pdf_publish_title_fallback', title=source.stem)
    relative_pdf = Path(os.path.relpath(pdf, reading.parent)).as_posix()
    body, manifest_blocks, indexed = render_clean(title, texts, reviews, relative_pdf, revision)
    for p, text in texts.items():
        files[base / (f'docling-pages/{p:03d}' + term('-checked.txt'))] = text.encode('utf-8')
    export = reading.with_suffix('.txt')
    if export.exists() and rd.get('text_export') != export.relative_to(root).as_posix():
        raise FileExistsError('An unregistered text export already exists; it is not overwritten')
    rd['text_export'] = export.relative_to(root).as_posix()
    files[export] = (body.rstrip() + '\n').encode('utf-8')
    transitions = []
    if historical:
        # Only technical transitions in the manifest; no old address lists in the reading text.
        for anchor in old_anchors:
            transitions.append(dict(anchor=anchor, historical_path=historical.relative_to(root).as_posix(), historical_anchor=anchor))
    files[reading] = note_bytes(rd, body)
    artifacts = {path.relative_to(base).as_posix(): digest(data) for path, data in files.items() if path.is_relative_to(base)}
    manifest = dict(format=term('source-extract-v3-bundle-1'), supplement_label=SUPPLEMENT_LABEL, title=title, relative_pdf=relative_pdf, revision=revision, source_id=sd['id'],
        source_sha256=bm['source_sha256'], material_id=material_id, original_path=material['path'],
        reading_id=rd['id'], reading_path=reading.relative_to(root).as_posix(),
        reading_sha256=digest(files[reading]), total_pages=count, coverage=rd['coverage'],
        checked_pages=count - len(partial), partial_pages=partial, blocks=manifest_blocks,
        previous_reading_sha256=digest(reading.read_bytes()) if existing else None,
        historical_reading_path=historical.relative_to(root).as_posix() if historical else None,
        old_anchor_transitions=transitions, artifacts=artifacts)
    if supplements:
        manifest['supplements'] = supplements
    files[mf] = json_bytes(manifest)
    sd['updated'] = date
    sm = next((x for x in sd['materials'] if x.get('path') == reading.relative_to(root).as_posix()), None)
    if sm is None:
        sm = dict(kind=term('full-source-text'), path=reading.relative_to(root).as_posix())
        sd['materials'].append(sm)
    sm.update(sha256=manifest['reading_sha256'], bytes=len(files[reading]), provenance=dict(
        derived_from=material['path'], tool=NAMES.text('pdf_publish_tool', tool=tool_name), date=date,
        manifest=mf.relative_to(root).as_posix(), coverage=rd['coverage']))
    sd['ai_history'] = sd.get('ai_history', []) + [actor_event(actor, sd['id'], date,
        [NAMES.text('pdf_publish_source_scope')])]
    if source_note is not None:
        from source_form import short_source
        source_body, history_path, history_bytes = short_source(root, source, source_before, source_note, actor, date)
        files[history_path] = history_bytes
        snapshot = history_path.with_name(term('Source-note-before.txt'))
        if not snapshot.exists():
            files[snapshot] = source_before
        sd['presentation'] = term('short-v1')
        sd['source_history'] = history_path.relative_to(root).as_posix()
        sd['ai_history'].append(actor_event(actor, sd['id'], date,
            [NAMES.text('pdf_publish_short_source_scope')], action='triage'))
    files[source] = note_bytes(sd, source_body)
    expected = {p: p.read_bytes() if p.exists() else None for p in files}
    expected[source] = source_before
    expected[reading] = reading_before if existing else None
    # Validate the whole proposed package before the bank is touched.
    with tempfile.TemporaryDirectory(prefix=term('pdf-publishing-trial-')) as tmp:
        preview = Path(tmp)
        for path, data in files.items():
            q = preview / path.relative_to(root)
            q.parent.mkdir(parents=True, exist_ok=True)
            q.write_bytes(data)
        q = preview / material['path']
        q.parent.mkdir(parents=True, exist_ok=True)
        q.write_bytes(pdf.read_bytes())
        for supplement in supplements:  # Saved copies of supplements are also checked in the trial run.
            if 'path' in supplement:
                q = preview / supplement['path']
                q.parent.mkdir(parents=True, exist_ok=True)
                q.write_bytes(inside(root, supplement['path']).read_bytes())
        inspect_reading(preview, preview / reading.relative_to(root))
    report = dict(status=term('ready-to-publish'), source_id=sd['id'], reading=reading.relative_to(root).as_posix(),
                  revision=revision, pages=count, partial_pages=partial, files=len(files))
    if apply:
        if digest(pdf.read_bytes()) != bm['source_sha256']:
            raise ValueError('The original changed during the trial run')
        commit_files(files, expected, lambda: inspect_reading(root, reading))
        report['status'] = term('published')
    return report
