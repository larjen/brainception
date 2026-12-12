#!/usr/bin/env python3
"""Create the source folder, the unchanged original and the source note from an entry in the source queue.

Everything is checked before anything is written: kind and domains against 00-System/types.json, url (or `unknown`),
published (YYYY, YYYY-MM, YYYY-MM-DD or `unknown`), file name (lower-case letters, digits, hyphens; unique in the bank), that the original
matches the queue entry's SHA-256, and that the source does not already exist as material or as a folder.

  python3 00-System/scripts/create_source_note.py --spec sources.json --actor-file actor.json --date 2026-11-06 [--apply] [--out notes.json]

sources.json is a list of:
  {"queue": "queue-file-…", "title": "Short title in the content language", "alias": "Full original title", "kind": "article",
   "domains": ["<domain>"], "authors": ["Name"], "publisher": ["Publisher"], "mentions": [],
   "url": "https://… | unknown", "url_basis": "pdf-footer | pdf-header | pdf-text | pdf-doi | pdf-metadata | pdf-link | pdf-host-page | web-search | owner-link"?, "published": "2026-11-03 | 2026-11 | 2026 | unknown",
   "published_provenance": {…}?, "fname": "publisher-short-title.pdf" (files only)}

The note gets `read_depth: unknown` until the source has actually been read. The note gets only metadata and a placeholder; the short form is written at publication (prepare-source).
People and organisations without a note are listed, so they can be created with create-actor.
An image (JPEG) also gets a byte-identical PDF wrapping as a second material entry, so the PDF chain can prepare it;
run in the pdf environment then. Other image formats are rejected with a message, because wrap_image embeds only
JPEG without re-encoding.
A source that may only be used anonymised in a published piece gets "confidential": true and "confidential_reasons": [...] in
the specification (one or more of the reasons in the type registry: a named person without consent, given in confidence, a
third party, harm, private). If the file has an internal sensitivity label (MSIP_Label_*_Name), the entry is rejected until the
specification gives the owner's decision as "confidential": true (with reasons) or false; the label is saved in the
material's provenance.
  python3 00-System/scripts/create_source_note.py --labels <file>     # show only the labels
  python3 00-System/scripts/create_source_note.py --mentions <source note> --name "A" [--name "B"] --actor-file a.json --date D [--apply]
                                                       # add mentioned actors that have a note to an existing source
  python3 00-System/scripts/local_env.py --run pdf -- 00-System/scripts/create_source_note.py --front-page <pdf> --out <png> [--page N | --pages A-B]
                                                       # first page as an image; a PDF entry requires "front_page_seen": true.
                                                       # Run it with the role pdf: it needs pypdfium2, which the
                                                       # system's Python and the pdf environment do not have.
                                                       # --pages 1-6 renders each page to <png name>-p<N>.png: a book's title page and
                                                       # colophon are often images, and a book as PDF requires "colophon_seen": true
  python3 00-System/scripts/create_source_note.py --read <source note> --depth full|main-text|partial|summary --extent "…" --actor-file a.json --date D [--task extraction|source-check] [--apply]
                                                       # set read_depth, read_scope and read_date after actual reading
  python3 00-System/scripts/create_source_note.py --duplicate <queue entry> --source <source note> --actor-file a.json --date D [--apply]
                                                       # register a byte-identical received file and remove the queue entry
  python3 00-System/scripts/local_env.py --run validate -- 00-System/scripts/create_source_note.py --received-again <queue entry> --source <source note> --actor-file a.json --date D [--owner-decision "<the owner's words>"] [--material <bank path>] [--apply]
                                                       # a PDF with other bytes but the same text as the source's original (a new printout,
                                                       # the publisher's own PDF): compare the text layers word for word without the print
                                                       # lines; identical text is registered in received_again with the new hash and the
                                                       # queue entry removed, the file is not saved. Different text is registered only with
                                                       # the owner's words. Needs pypdf (the validate environment).
  python3 00-System/scripts/create_source_note.py --known <file | sha256>
                                                       # where the bank knows these bytes: material, the original behind a shrunk copy, or
                                                       # a file received again and not saved, with the owner's decision
  python3 00-System/scripts/create_source_note.py --add <queue entry> --source <source note> --fname <name.ext> --role "…" --actor-file a.json --date D [--confidential true|false --confidential-reason <reason>] [--apply]
                                                       # save a new file for an existing source as material and remove the queue entry;
                                                       # a file with a sensitivity label needs the owner's decision as --confidential
"""
import explain_errors  # an error is explained in plain words above the traceback
import yaml
import argparse, datetime, hashlib, json, re, shutil, sys
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
UNKNOWN = NAMES.field('marker', 'unknown')  # the marker for unknown in the bank's language
FOLDER_VALUE = NAMES.folder
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / '00-System/scripts'))
from source_paths import source_folder, valid_publication, valid_url_basis, invalid_filename_chars, URL_BASES
from note_io import slug
from note_io import note_bytes, actor_event, Front

QUEUE = Path(FOLDER_VALUE('inbox')) / NAMES.sub('queue')
IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.gif', '.webp', '.tif', '.tiff', '.heic'}
JPEG_EXTENSIONS = {'.jpg', '.jpeg'}  # the images wrap_image can wrap
MSIP = re.compile(rb'MSIP_Label_[0-9A-Fa-f-]+_Name(?:>([^<]{1,200})<| ?\(((?:[^()\\]|\\.){1,200})\))')


def mark_errors(root, decision, reasons, label):
    """Errors in the owner's decision on the confidential mark: a file with a sensitivity label needs a decision, and a yes
    needs one or more reasons from the type registry; reasons without a yes are an error."""
    allowed = bank_schema.types(root)['values']['confidential_reasons']
    out = []
    if label and not isinstance(decision, bool):
        out.append('the file has the sensitivity label %s; ask the owner and give confidential true (with a reason) or false' % ', '.join('»%s«' % x for x in label))
    if decision is not None and not isinstance(decision, bool):
        out.append('confidential must be true or false')
    reasons = reasons or []
    if decision is True and (not isinstance(reasons, list) or not reasons or len(set(reasons)) != len(reasons) or not set(reasons) <= set(allowed)):
        out.append('confidential: true needs confidential_reasons, one or more of: ' + ', '.join(allowed))
    if reasons and decision is not True:
        out.append('confidential_reasons without confidential: true')
    return out


def sensitivity(data):
    """Internal sensitivity labels (Microsoft MSIP_Label_*_Name) in a file's metadata."""
    name_list = []
    for m in MSIP.finditer(data):
        v = (m.group(1) or m.group(2)).decode('utf-8', 'replace')
        v = re.sub(r'\\(.)', r'\1', v) if m.group(2) else v
        v = v.replace('\\\\', '\\').strip()
        if v and v not in name_list:
            name_list.append(v)
    return name_list
FNAME = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*\.[a-z0-9]+')


def owner_name(root):
    """Name of the owner's person note; the owner is stored as an id in 03-Bank/bank.json."""
    owner_ref = bank_schema.owner(root)
    for p in sorted((root / FOLDER_VALUE('people')).glob('*.md')):
        if re.search(r'^id: [\'"]?%s[\'"]?$' % re.escape(owner_ref or ''), p.read_text(encoding='utf-8').split('\n---', 1)[0], re.M):
            return p.stem
    raise ValueError("the owner's person note does not exist: %s" % owner_ref)


def type_list(root):
    t = bank_schema.types(root)  # kinds in the bank's language
    return t['kinds']['source'], t['domains']


def known_source_hashes(root):
    """SHA-256 of all materials the bank's sources already have."""
    out = set()
    for p in (root / FOLDER_VALUE('sources')).rglob('*.md'):
        if any(x in p.parts for x in (NAMES.sub('source_material'), NAMES.sub('historic_notes'), NAMES.sub('text_extracts'))):
            continue
        out.update(re.findall(r'(?m)^\s+sha256: ([0-9a-f]{64})$', p.read_text(encoding='utf-8')))
    return out


def link_trace(prov, q):
    """Carry a queue entry's link and fetch into a material's provenance, the same for a new source, a new file
    for an existing source and a file received again. Changes and returns prov."""
    if q.get('link'):  # the file took the place of a queued link; the link's trace follows the material
        prov['link_queue_id'] = q['link'].get('id')
        if q['link'].get('received'):
            prov['link_received'] = q['link']['received']
        if q['link'].get('message') and not prov.get('message'):
            prov['message'] = q['link']['message']
    if q.get('fetched'):  # fetched by a tool from the link's address, not sent as a file by the owner
        prov.pop('received_from', None)
        prov.update(source='web', url=q['fetched'].get('url'), fetched=q['fetched'].get('date'), tool=q['fetched'].get('tool'))
        if q['fetched'].get('final_url'):
            prov['final_url'] = q['fetched']['final_url']
    return prov


def plan_item(root, spec, actor, date_text, hashes=None):
    """Return (errors, plan). The plan holds the files to write; nothing is written here."""
    root = Path(root); problems_found = []; pre = '%s: ' % spec.get('queue', spec.get('title', '?'))
    kinds, domains = type_list(root)
    datetime.date.fromisoformat(date_text)
    for k in ('queue', 'title', 'alias', 'kind', 'domains', 'url', 'published'):
        if not spec.get(k):
            problems_found.append(pre + 'missing %s' % k)
    if not spec.get('queue') or not spec.get('title'):
        return problems_found, None
    spec = dict(spec, url=spec.get('url') or UNKNOWN, published=spec.get('published') or UNKNOWN,
                domains=spec.get('domains') or [], kind=spec.get('kind') or '')  # the rest is checked anyway, so all errors are shown together
    if spec['kind'] and spec['kind'] not in kinds:
        problems_found.append(pre + 'invalid kind %r; valid: %s' % (spec['kind'], ', '.join(kinds)))
    for d in spec['domains']:
        if d not in domains:
            problems_found.append(pre + 'invalid domain %r' % d)
    if spec['url'] != UNKNOWN and not re.match(r'https?://\S+$', spec['url']):
        problems_found.append(pre + 'url must be a full http(s) address or %s' % UNKNOWN)
    if spec['url'] != UNKNOWN and re.search(r'(…|\.\.\.)$', spec['url']):
        problems_found.append(pre + 'url looks truncated')
    if not spec.get('authors') and not spec.get('publisher'):
        problems_found.append(pre + 'the source has no sender (authors or publisher); the owner must approve a sender or reject the source')
    if invalid_filename_chars(spec['title']):
        problems_found.append(pre + 'the title must not contain %s (file names on Windows); write the full name in alias' % ' '.join(invalid_filename_chars(spec['title'])))
    if not valid_publication(spec['published']):
        problems_found.append(pre + 'published must be YYYY, YYYY-MM, YYYY-MM-DD or %s' % UNKNOWN)
    if spec.get('url_basis') and spec['url'] == UNKNOWN:
        problems_found.append(pre + 'url_basis without url')
    if spec.get('url_basis') and not valid_url_basis(spec['url_basis']):
        problems_found.append(pre + 'url_basis must begin with ' + ', '.join(sorted(URL_BASES)))
    qp = root / QUEUE / (spec['queue'] + '.json')
    if not qp.exists():
        return problems_found + [pre + 'the queue entry does not exist'], None
    q = json.loads(qp.read_text(encoding='utf-8'))
    plan = dict(spec=spec, queue=q)
    if q['kind'] == term('file'):
        src = root / q['file']; data = src.read_bytes(); h = hashlib.sha256(data).hexdigest()
        if h != q['sha256']:
            problems_found.append(pre + "the queue's copy does not match the queue entry's SHA-256")
        if h in (hashes if hashes is not None else known_source_hashes(root)):
            problems_found.append(pre + 'the file already exists as material in the bank (use find-existing-source)')
        for find in known_file(root, h):  # registered earlier as received again and not saved
            if find['found_as'].startswith('received again'):
                problems_found.append(pre + 'the file was received before and registered on %s without being saved (%s%s); '
                                      'follow that decision, or add it to that source with --add on the owner\'s word'
                                      % (find['source'], find.get('note'), '; the owner: »%s«' % find['owner_decision'] if find.get('owner_decision') else ''))
        fn = spec.get('fname') or ''
        if not FNAME.fullmatch(fn):
            problems_found.append(pre + 'fname must be lower-case letters, digits and hyphens, e.g. publisher-short-title.pdf')
        elif Path(fn).suffix != Path(q['file']).suffix.lower():
            problems_found.append(pre + 'fname must have the same file type as the original (%s)' % Path(q['file']).suffix)
        elif list((root / FOLDER_VALUE('sources')).glob('*/' + NAMES.sub('source_material') + '/' + fn)):
            problems_found.append(pre + 'the file name %s already exists in the bank' % fn)
        if Path(q['file']).suffix.lower() == '.pdf' and spec.get('front_page_seen') is not True:
            problems_found.append(pre + 'look at the first page as an image before writing publisher and title (create_source_note.py --front-page <pdf> --out <png>), and set "%s": true' % 'front_page_seen')
        if (Path(q['file']).suffix.lower() == '.pdf' and spec['kind'] == NAMES.field('kind', 'book', 'source')
                and spec.get('colophon_seen') is not True):
            problems_found.append(pre + 'a book: look at the title page and the colophon as images before writing published and publisher; '
                                  'they are often pages without a text layer (create_source_note.py --front-page <pdf> --out <png> --pages 1-6, '
                                  'and the last pages if the colophon is not there), and set "%s": true' % 'colophon_seen')
        mark = sensitivity(data)
        problems_found += [pre + e for e in mark_errors(root, spec.get('confidential'), spec.get('confidential_reasons'), mark)]
        key = h; plan.update(src=src, data=data, sha=h, mark=mark)
    else:
        if spec['url'] == UNKNOWN:
            problems_found.append(pre + 'a link entry must have its url')
        if spec.get('fname'):
            problems_found.append(pre + 'fname is only used for files')
        key = hashlib.sha256(q['url'].encode()).hexdigest()
    sid = 'source-%s-%s' % (slug(spec['title']), key[:8])
    folder = root / source_folder(spec['title'], sid)
    if folder.exists():
        problems_found.append(pre + 'the source folder already exists: %s' % folder.relative_to(root))
    has_note = lambda x, *folders: any((root / FOLDER_VALUE(f) / (x + '.md')).exists() for f in folders)
    missing_items = [x for x in spec.get('authors', []) + spec.get('publisher', []) if not has_note(x, 'people', 'organizations')]
    # Mentions may also be products, as with --mentions.
    missing_items += [x for x in spec.get('mentions', []) if not has_note(x, 'people', 'organizations', 'products')]
    if problems_found:
        return problems_found, None
    rel = folder.relative_to(root)
    prov = dict(received=q['received'], received_from=owner_name(root), queue_id=q['id'])
    if q.get('message'):
        prov['message'] = q['message']
    d = dict(id=sid, type='source', origin='agent', method=NAMES.field('method', 'extracted'), created=date_text, updated=date_text,
             domains=spec['domains'], kind=spec['kind'], aliases=[spec['alias']])
    for k in ('authors', 'publisher', 'mentions'):
        if spec.get(k):
            d[k] = ['[[%s]]' % x for x in spec[k]]
    if spec.get('confidential') is True:
        d['confidential'], d['confidential_reasons'] = True, list(spec['confidential_reasons'])
    d['url'] = spec['url']
    if spec.get('url_basis'):
        d['url_basis'] = spec['url_basis']
    d.update(reference=spec.get('reference', spec['alias']), published=spec['published'], status=NAMES.field('status', 'unprocessed', 'source'),
             read_depth=UNKNOWN, read_scope=UNKNOWN, read_date=UNKNOWN)  # upgraded only when the source has actually been read
    if q['kind'] == term('file'):
        prov['original_name'] = q['original_name']
        link_trace(prov, q)
        dst = rel / NAMES.sub('source_material') / spec['fname']
        if plan.get('mark'):
            prov['sensitivity_label'] = plan['mark']
        d['materials'] = [dict(kind=term('original-file'), path=dst.as_posix(), sha256=plan['sha'], bytes=len(plan['data']), provenance=prov)]
        plan['dst'] = root / dst
        if dst.suffix.lower() in IMAGE_EXTENSIONS:  # the image is prepared through a byte-identical PDF wrapping
            if dst.suffix.lower() not in JPEG_EXTENSIONS:
                return [pre + 'only a JPEG image can be wrapped without re-encoding, so a %s image cannot become a source '
                        'this way; ask the owner for the image as JPEG or PDF' % dst.suffix.lower()], None
            try:
                import wrap_image
                pdf_bytes, _, _ = wrap_image.wrap_bytes(plan['data'])
            except ImportError:
                return [pre + 'an image is wrapped with pikepdf; run create_source_note.py in the pdf environment (local_env.py --run pdf)'], None
            except ValueError as e:
                return [pre + 'the image cannot be wrapped: %s' % e], None
            pdst = dst.with_name(dst.stem + term('-pdf-wrapper.pdf'))
            sha_pdf = hashlib.sha256(pdf_bytes).hexdigest()
            d['materials'].append(dict(kind=term('original-file'), path=pdst.as_posix(), sha256=sha_pdf, bytes=len(pdf_bytes),
                provenance=dict(derived_from=dst.as_posix(), tool=NAMES.text('source_note_wrapper_tool'),
                                date=date_text, purpose=NAMES.text('source_note_wrapper_purpose')),
                processing=dict(method=term('jpeg-in-pdf-wrapper-without-recoding'), date=date_text,
                                text_check=NAMES.text('source_note_wrapper_text_check'),
                                original_path=dst.as_posix(), original_sha256=plan['sha'], original_bytes=len(plan['data']))))
            plan.update(pdst=root / pdst, pdf_bytes=pdf_bytes)
    else:
        d['materials'] = []
        d['provenance'] = prov
    if spec.get('published_provenance'):
        d['published_provenance'] = spec['published_provenance']
    d['ai_history'] = [actor_event(actor, sid, date_text, [NAMES.text('source_note_scope_created', queue_rows=q['id'])], action=term('extraction'))]
    plan.update(id=sid, folder=root / rel, note=root / rel / (spec['title'] + '.md'),
                bytes=note_bytes(d, '# %s\n\n%s\n' % (spec['title'], NAMES.text('source_note_body_placeholder'))), missing=missing_items)
    return [], plan


def write_plan(plan):
    (plan['folder'] / NAMES.sub('source_material')).mkdir(parents=True) if 'dst' in plan else plan['folder'].mkdir(parents=True)
    if 'dst' in plan:
        shutil.copyfile(plan['src'], plan['dst'])
        if hashlib.sha256(plan['dst'].read_bytes()).hexdigest() != plan['sha']:
            raise SystemExit('the copy does not match: %s' % plan['dst'])
    if 'pdst' in plan:
        plan['pdst'].write_bytes(plan['pdf_bytes'])
    plan['note'].write_bytes(plan['bytes'])


def add_mentions(root, note, name_list, actor, date_text, apply=False):
    """Add mentioned people, organisations and products that have a note to an existing source's mentions, with ai_history.
    Returns (errors, added)."""
    note = Path(note)
    text_value = note.read_text(encoding='utf-8')
    fm, body = text_value.split('---', 2)[1], text_value.split('---', 2)[2]
    d = Front.of(yaml.safe_load(fm), fm)  # unchanged fields keep their lines
    if d.get('type') != 'source':
        return ['not a source note: %s' % note], []
    problems_found = ['%s has no note in %s, %s or %s (create-actor)' % (n, FOLDER_VALUE('people'), FOLDER_VALUE('organizations'), FOLDER_VALUE('products')) for n in name_list
            if not any((root / f / (n + '.md')).exists() for f in (FOLDER_VALUE('people'), FOLDER_VALUE('organizations'), FOLDER_VALUE('products')))]
    exists_already = {str(x).strip('[]') for k in ('authors', 'publisher', 'mentions') for x in d.get(k) or []}
    new_items = [n for n in dict.fromkeys(name_list) if n not in exists_already]
    if problems_found or not new_items or not apply:
        return problems_found, new_items
    d['mentions'] = list(d.get('mentions') or []) + ['[[%s]]' % n for n in new_items]
    d['updated'] = date_text
    d['ai_history'] = list(d.get('ai_history') or []) + [actor_event(actor, d['id'], date_text, [NAMES.text('source_note_scope_mentions', links=', '.join('[[%s]]' % n for n in new_items))], action=term('relations'))]
    note.write_bytes(note_bytes(d, body.lstrip('\n')))
    return [], new_items


def set_read(root, note, depth_name, scope, actor, date_text, action_name=term('extraction'), apply=False):
    """Set the source's read_depth, read_scope and read_date after an actual reading, with an ai_history entry.
    Only those three fields and updated change; a lowering is rejected. Returns (errors, changes)."""
    from depth_levels import schema
    s = schema(root)
    note = Path(note)
    text_value = note.read_text(encoding='utf-8')
    fm, body = text_value.split('---', 2)[1], text_value.split('---', 2)[2]
    d = Front.of(yaml.safe_load(fm), fm)  # unchanged fields keep their lines
    if d.get('type') != 'source':
        return ['not a source note: %s' % note], {}
    depth_order = s['read_depth']  # deepest first
    if depth_name not in depth_order or depth_name == UNKNOWN:
        return ['unknown reading depth %r; use %s' % (depth_name, ', '.join(x for x in depth_order if x != UNKNOWN))], {}
    if depth_name in s['needs_scope'] and not (scope or '').strip():
        return ['%s requires --extent, e.g. »%s«' % (depth_name, NAMES.value('phrases', 'extent_transcript'))], {}
    datetime.date.fromisoformat(date_text)
    current_value = d.get('read_depth') or UNKNOWN
    if current_value in depth_order and depth_order.index(depth_name) > depth_order.index(current_value):
        return ["rejected: %s is lower than the source's current read_depth %s" % (depth_name, current_value)], {}
    changed_fields = {k: v for k, v in (('read_depth', depth_name), ('read_scope', scope or UNKNOWN), ('read_date', date_text)) if d.get(k) != v}
    if not changed_fields or not apply:
        return [], changed_fields
    d.update(changed_fields)
    d['updated'] = date_text
    d['ai_history'] = list(d.get('ai_history') or []) + [actor_event(actor, d['id'], date_text, [
        NAMES.text('source_note_scope_read', depth_name=depth_name, scope=scope or UNKNOWN, date_text=date_text)], action=action_name)]
    note.write_bytes(note_bytes(d, body.lstrip('\n')))
    return [], changed_fields


def register_duplicate(root, queue_id, note, actor, date_text, apply=False):
    """A received file is byte-identical with a source's original (sha256 or processing.original_sha256): register
    the receipt in the material's provenance.received_again, write ai_history and remove the queue entry.
    The file is not saved again. Returns a list of errors."""
    q = json.loads((root / QUEUE / (queue_id + '.json')).read_text(encoding='utf-8'))
    if q.get('kind') != term('file'):
        return ['only file entries can be duplicates of a material']
    h = hashlib.sha256((root / q['file']).read_bytes()).hexdigest()
    text_value = Path(note).read_text(encoding='utf-8')
    d = Front.of(yaml.safe_load(text_value.split('---', 2)[1]), text_value.split('---', 2)[1])
    body = text_value.split('---', 2)[2]
    mat = next((m for m in d.get('materials') or [] if h in (m.get('sha256'), (m.get('processing') or {}).get('original_sha256'))), None)
    if not mat:
        return ["the queue entry's file (SHA-256 %s…) is not a material in %s" % (h[:12], Path(note).name)]
    field_name = 'sha256' if mat.get('sha256') == h else 'processing.original_sha256'
    if not apply:
        return []
    post = dict(original_name=q.get('original_name'), received=q.get('received'), received_from=owner_name(root), queue_id=queue_id,
                note=NAMES.text('source_note_received_again_note', field_name=field_name))
    if q.get('message'):
        post['message'] = q['message']
    link_trace(post, q)
    mat.setdefault('provenance', {}).setdefault('received_again', []).append(post)
    d['updated'] = date_text
    d['ai_history'] = list(d.get('ai_history') or []) + [actor_event(actor, d['id'], date_text, [
        NAMES.text('source_note_scope_duplicate', kind=mat.get('kind'), queue_rows=queue_id, sha=h[:12], field_name=field_name)])]
    Path(note).write_bytes(note_bytes(d, body.lstrip('\n')))
    import queue_source
    queue_source.remove(root, queue_id, registered=True)
    return []


STAMP = r'\d{1,4}[./-]\d{1,2}[./-]\d{1,4},?\s+\d{1,2}[.:]\d{2}(?::\d{2})?(?:\s?[AaPp]\.?[Mm]\.?)?'  # a date with a time of day
PAGE_OF = r'(?:(?:page|side)\s+)?\d{1,4}\s*(?:/|of|af)\s*\d{1,4}'
URL = r'(?:https?://|www\.)\S+'
PRINT_ONLY = re.compile(r'(?:\s|%s|%s|%s)*' % (STAMP, PAGE_OF, URL), re.I)
MAX_DIFFERENCES = 40


def print_line(line):
    """True for a line at the top or bottom of a page that is certainly a browser's print header or footer: nothing but a date
    with a time of day, a web address and a page count (»3/17«), or a line that begins with a date and a time of day (the
    header a browser prints: the stamp and the tab's title). Everything else counts as the source's text."""
    line = line.strip()
    return bool(line and (PRINT_ONLY.fullmatch(line) or re.match(STAMP + r'(?:\s|$)', line)))


def text_words(pages):
    """(words of the text, the print lines left out) for a list of page texts. Print lines are taken only from the top and the
    bottom of a page, line by line until the first line that is not one; the same kind of line inside the page is text. Line
    breaks and spaces are not compared, because two printouts of the same text break the lines differently; a word split by a
    hyphen at a line end is not joined."""
    words, left_out = [], []
    for page in pages:
        lines = [x for x in (page or '').replace('\u00a0', ' ').splitlines() if x.strip()]
        first, last = 0, len(lines)
        while first < last and print_line(lines[first]):
            first += 1
        while last > first and print_line(lines[last - 1]):
            last -= 1
        left_out += [' '.join(x.split()) for x in lines[:first] + lines[last:]]
        for line in lines[first:last]:
            words += line.split()
    return words, left_out


def compare_texts(saved_pages, received_pages):
    """Compare two files' text layers word for word, without the print lines. Returns dict(identical, differences, words_saved,
    words_received, pages_saved, pages_received, print_lines_saved, print_lines_received, text_layer). `differences` has one
    entry per place: the words only in the saved file, the words only in the received file and the words just before. A file
    without a text layer is never identical: there is nothing to compare."""
    import difflib
    a, left_a = text_words(saved_pages); b, left_b = text_words(received_pages)
    out = dict(pages_saved=len(saved_pages), pages_received=len(received_pages), words_saved=len(a), words_received=len(b),
               print_lines_saved=len(left_a), print_lines_received=len(left_b), text_layer=bool(a and b), differences=[])
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag != 'equal':
            out['differences'].append(dict(after=' '.join(a[max(0, i1 - 6):i1]), only_saved=' '.join(a[i1:i2]), only_received=' '.join(b[j1:j2])))
    out['identical'] = bool(out['text_layer'] and not out['differences'])
    return out


def pdf_pages(path):
    """(page texts, document properties) of a PDF's text layer. Needs pypdf: run in the validate or docling environment."""
    try:
        from pypdf import PdfReader
        import pdf_limits; pdf_limits.raise_parsing_limit()
    except ModuleNotFoundError:
        raise SystemExit('--received-again needs pypdf. Run it as: python3 00-System/scripts/local_env.py --run validate -- '
                         '00-System/scripts/create_source_note.py --received-again …')
    reader = PdfReader(str(path))
    pages = [(p.extract_text() or '') for p in reader.pages]
    meta = {str(k).lstrip('/'): str(v) for k, v in (reader.metadata or {}).items() if str(k).lstrip('/') in ('Producer', 'Creator', 'CreationDate', 'ModDate', 'Title')}
    return pages, meta


def receipt_summary(result):
    """One line in the bank's language on how the received file differs from the saved one."""
    parts = [NAMES.text('source_note_receipt_identical_text' if result['identical'] else 'source_note_receipt_different_text', count=len(result['differences']))]
    if result['pages_saved'] != result['pages_received']:
        parts.append(NAMES.text('source_note_receipt_pages', saved=result['pages_saved'], received=result['pages_received']))
    changed = sorted(k for k in set(result.get('properties_saved', {})) | set(result.get('properties_received', {}))
                     if result.get('properties_saved', {}).get(k) != result.get('properties_received', {}).get(k))
    if changed:
        parts.append(NAMES.text('source_note_receipt_properties', names=', '.join(changed)))
    return '; '.join(parts)


def register_received_again(root, queue_id, note, actor, date_text, apply=False, owner_decision=None, material=None, pages_of=pdf_pages):
    """A received PDF has other bytes than a source's original but may hold the same text: a new browser printout of the same
    post, or the publisher's own PDF of an article saved as a printout. Compare the two text layers word for word,
    without the print lines. With identical text the receipt is registered in the material's provenance.received_again with the
    new file's hash and the differences, ai_history is written and the queue entry removed; the file is not saved. With
    differences in the text nothing is registered unless `owner_decision` holds the owner's words, which are then stored
    verbatim with the differences. A new original that is to replace the old one is not this command: use --add and
    --replace-reading. Returns (errors, result); nothing is written without `apply`."""
    root = Path(root).resolve(); note = Path(note)
    note = (root / note if not note.is_absolute() and (root / note).is_file() else note).resolve()
    qp = root / QUEUE / (queue_id + '.json')
    if not qp.exists():
        return ['the queue entry does not exist'], {}
    q = json.loads(qp.read_text(encoding='utf-8'))
    if q.get('kind') != term('file'):
        return ['only file entries can be registered as received again'], {}
    if not note.is_file():
        return ['the source note does not exist: %s' % note], {}
    src = root / q['file']
    if src.suffix.lower() != '.pdf':
        return ['only a PDF can be compared by its text layer; ask the owner about %s' % src.name], {}
    data = src.read_bytes(); h = hashlib.sha256(data).hexdigest()
    if h != q.get('sha256'):
        return ["the queue's copy does not match the queue entry's SHA-256"], {}
    text_value = note.read_text(encoding='utf-8')
    d = Front.of(yaml.safe_load(text_value.split('---', 2)[1]), text_value.split('---', 2)[1])  # unchanged fields keep their lines
    body = text_value.split('---', 2)[2]
    if d.get('type') != 'source':
        return ['%s is not a source note' % note.name], {}
    mats = [m for m in d.get('materials') or [] if m.get('kind') == term('original-file') and str(m.get('path', '')).lower().endswith('.pdf')]
    if any(h in (m.get('sha256'), (m.get('processing') or {}).get('original_sha256')) for m in mats):
        return ["the file is byte-identical with the source's material; use --duplicate"], {}
    if material:
        mats = [m for m in mats if m.get('path') == Path(material).as_posix()]
    if not mats:
        return ['%s has no PDF original to compare with%s' % (note.name, ' at ' + str(material) if material else '')], {}
    owner_decision = ' '.join((owner_decision or '').split())
    received_pages, received_meta = pages_of(src)
    best = None
    for m in mats:  # several originals: the one whose text is identical, else the one with the fewest differences
        if not (root / m['path']).is_file():
            continue
        saved_pages, saved_meta = pages_of(root / m['path'])
        r = compare_texts(saved_pages, received_pages)
        r.update(material=m['path'], properties_saved=saved_meta, properties_received=received_meta)
        if best is None or (r['identical'], -len(r['differences'])) > (best[1]['identical'], -len(best[1]['differences'])):
            best = (m, r)
    if best is None:
        return ["the source's PDF original is not in the bank; nothing to compare with"], {}
    mat, result = best
    result.update(received_sha256=h, received_bytes=len(data), summary=receipt_summary(result), apply=bool(apply), registered=False)
    result['differences_total'] = len(result['differences'])
    result['differences'] = result['differences'][:MAX_DIFFERENCES]
    if not result['text_layer']:
        return ['one of the files has no text layer, so the texts cannot be compared; ask the owner (ingest-source, step 2, item 2)'], result
    if not result['identical'] and not owner_decision:
        result['next'] = "the text differs: show the owner the differences; register with --owner-decision \"<the owner's words>\" or follow ingest-source, step 2, item 2"
        return ([] if not apply else ["the text differs in %d place(s); nothing registered without --owner-decision" % result['differences_total']]), result
    if not apply:
        return [], result
    post = dict(original_name=q.get('original_name'), received=q.get('received'), received_from=owner_name(root), queue_id=queue_id,
                received_sha256=h, received_bytes=len(data), text_identical=result['identical'], note=result['summary'])
    if not result['identical']:
        post['differences'] = [{k: v for k, v in x.items() if k != 'after' and v} for x in result['differences']]
    if owner_decision:
        post['owner_decision'] = owner_decision
    if q.get('message'):
        post['message'] = q['message']
    link_trace(post, q)
    mat.setdefault('provenance', {}).setdefault('received_again', []).append(post)
    d['updated'] = date_text
    d['ai_history'] = list(d.get('ai_history') or []) + [actor_event(actor, d['id'], date_text, [
        NAMES.text('source_note_scope_received_again', kind=mat.get('kind'), queue_rows=queue_id, sha=h[:12], summary=result['summary'])])]
    note.write_bytes(note_bytes(d, body.lstrip('\n')))
    import queue_source
    queue_source.remove(root, queue_id, registered=True)
    result['registered'] = True
    return [], result


def known_file(root, file_or_hash):
    """Where the bank already knows a file's bytes: as a source's material, as the original behind a shrunk copy, or as a file
    received again and registered without being saved. Takes a file or a SHA-256; returns a list of finds with the
    source note and, for a receipt, what was registered and the owner's decision. Reads only; the hash step of
    find-existing-source uses it."""
    root = Path(root)
    h = str(file_or_hash).lower() if re.fullmatch(r'[0-9a-fA-F]{64}', str(file_or_hash)) else hashlib.sha256(Path(file_or_hash).read_bytes()).hexdigest()
    finds = []
    for p in sorted((root / FOLDER_VALUE('sources')).rglob('*.md')):
        if any(x in p.parts for x in (NAMES.sub('source_material'), NAMES.sub('historic_notes'), NAMES.sub('text_extracts'))):
            continue
        text_value = p.read_text(encoding='utf-8')
        if h not in text_value or not text_value.startswith('---'):
            continue
        d = yaml.safe_load(text_value.split('---', 2)[1]) or {}
        if d.get('type') != 'source':
            continue
        for m in d.get('materials') or []:
            base = dict(sha256=h, source=p.relative_to(root).as_posix(), title=p.stem, material=m.get('path'))
            if m.get('sha256') == h:
                finds.append(dict(base, found_as='material'))
            if (m.get('processing') or {}).get('original_sha256') == h:
                finds.append(dict(base, found_as='original of a shrunk copy'))
            for r in (m.get('provenance') or {}).get('received_again') or []:
                if r.get('received_sha256') == h:
                    finds.append(dict(base, found_as='received again, not saved', received=r.get('received'), queue_id=r.get('queue_id'),
                                      text_identical=r.get('text_identical'), note=r.get('note'), **({'owner_decision': r['owner_decision']} if r.get('owner_decision') else {})))
    return finds


def add_material(root, queue_id, note, fname, role_name, actor, date_text, apply=False, confidential=None, reasons=None):
    """A new file belongs to an existing source (e.g. a post's infographic): save it unchanged in the source's Source-material,
    write the materials entry with origin and ai_history and remove the queue entry. The file must not
    already be a material (then it is a duplicate: use --duplicate). The reading edition is not touched. A file with a sensitivity
    label needs the owner's decision as confidential (True with reasons, or False), as with --spec. Returns a list of errors."""
    # The source note may be given relative to the bank or to the working folder; the paths below are compared with the
    # bank's root, so both are made absolute.
    root = Path(root).resolve(); note = Path(note)
    note = (root / note if not note.is_absolute() and (root / note).is_file() else note).resolve()
    qp = root / QUEUE / (queue_id + '.json')
    if not qp.exists():
        return ['the queue entry does not exist']
    q = json.loads(qp.read_text(encoding='utf-8'))
    if q.get('kind') != term('file'):
        return ['only file entries can be added to a source']
    if not note.is_file():
        return ['the source note does not exist: %s' % note]
    text_value = note.read_text(encoding='utf-8')
    d = Front.of(yaml.safe_load(text_value.split('---', 2)[1]), text_value.split('---', 2)[1])
    body = text_value.split('---', 2)[2]
    if d.get('type') != 'source':
        return ['%s is not a source note' % note.name]
    src = root / q['file']; data = src.read_bytes(); h = hashlib.sha256(data).hexdigest(); problems_found = []
    if h != q.get('sha256'):
        problems_found.append("the queue's copy does not match the queue entry's SHA-256")
    if h in known_source_hashes(root):
        problems_found.append('the file already exists as material in the bank; use --duplicate')
    if not role_name or not role_name.strip():
        problems_found.append('give --role: what the file is for the source')
    if not FNAME.fullmatch(fname or ''):
        problems_found.append('fname must be lower-case letters, digits and hyphens, e.g. publisher-short-title-attachment.jpeg')
    elif Path(fname).suffix != Path(q['file']).suffix.lower():
        problems_found.append('fname must have the same file type as the original (%s)' % Path(q['file']).suffix)
    elif list((root / FOLDER_VALUE('sources')).glob('*/' + NAMES.sub('source_material') + '/' + fname)):
        problems_found.append('the file name %s already exists in the bank' % fname)
    mark = sensitivity(data)
    problems_found += mark_errors(root, confidential, reasons, mark)
    if problems_found or not apply:
        return problems_found
    dst = note.parent / NAMES.sub('source_material') / fname
    prov = dict(received=q['received'], received_from=owner_name(root), queue_id=q['id'], original_name=q.get('original_name'))
    if q.get('message'):
        prov['message'] = q['message']
    link_trace(prov, q)
    prov['role'] = role_name.strip()
    if mark:
        prov['sensitivity_label'] = mark
    if confidential is True:  # the source keeps the reasons it had and gets the new ones
        d['confidential'] = True
        d['confidential_reasons'] = list(dict.fromkeys(list(d.get('confidential_reasons') or []) + list(reasons)))
    post = dict(kind=term('original-file'), path=dst.relative_to(root).as_posix(), sha256=h, bytes=len(data), provenance=prov)
    mats = list(d.get('materials') or [])
    last_index = max((i for i, m in enumerate(mats) if m.get('kind') == term('original-file')), default=len(mats) - 1)
    mats.insert(last_index + 1, post)
    d['materials'] = mats
    d['updated'] = date_text
    d['ai_history'] = list(d.get('ai_history') or []) + [actor_event(actor, d['id'], date_text, [
        NAMES.text('source_note_scope_material', path=post['path'], sha=h[:12], queue_rows=queue_id, role_name=prov['role'])])]
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    if hashlib.sha256(dst.read_bytes()).hexdigest() != h:
        dst.unlink()
        return ['the copy does not match the SHA-256; nothing registered']
    note.write_bytes(note_bytes(d, body.lstrip('\n')))
    import queue_source
    queue_source.remove(root, queue_id, registered=True)
    return []


MAX_PAGES = 12  # a title page and a colophon are a few pages; more than this is a reading, which belongs to prepare-source


def page_range(text_value, total):
    """'3' or '1-6' as a list of page numbers within the document; ValueError with a message otherwise."""
    m = re.fullmatch(r'\s*(\d+)\s*(?:-\s*(\d+))?\s*', str(text_value))
    if not m:
        raise ValueError('pages must be N or A-B, e.g. 1-6')
    first = int(m.group(1)); last = int(m.group(2) or first)
    if first < 1 or last < first:
        raise ValueError('pages must be N or A-B with 1 <= A <= B')
    if last > total:
        raise ValueError('the PDF has %d pages' % total)
    if last - first + 1 > MAX_PAGES:
        raise ValueError('at most %d pages at a time' % MAX_PAGES)
    return list(range(first, last + 1))


def cover(pdf, result_out, page_part=1, pages=None):
    """Render a PDF page as PNG, so publisher and title can be read from the page image before the source note is written; logos and
    text in images are not in the text layer. With `pages` ('A-B') each page is rendered to <name>-p<N><suffix>, so a
    book's title page and colophon can be seen. Requires pypdfium2 (the role pdf)."""
    try:
        import pypdfium2 as pdfium
    except ModuleNotFoundError:
        raise SystemExit('--front-page needs pypdfium2, which the PDF packages have. Run it as: '
                         'python3 00-System/scripts/local_env.py --run pdf -- 00-System/scripts/create_source_note.py --front-page <pdf> --out <png>')
    doc = pdfium.PdfDocument(str(pdf))
    result_out = Path(result_out)
    result_out.parent.mkdir(parents=True, exist_ok=True)
    if pages is None:
        doc[page_part - 1].render(scale=1.5).to_pil().save(result_out)
        return str(result_out)
    written = []
    for n in page_range(pages, len(doc)):
        out = result_out.with_name('%s-p%d%s' % (result_out.stem, n, result_out.suffix))
        doc[n - 1].render(scale=1.5).to_pil().save(out)
        written.append(str(out))
    return '\n'.join(written)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == '--front-page':
        ap = argparse.ArgumentParser(description='Render the first page as an image before the source note. Needs the docling '
                                     'environment: python3 00-System/scripts/local_env.py --run pdf -- 00-System/scripts/create_source_note.py --front-page …')
        ap.add_argument('--front-page', required=True, help="the PDF file (e.g. the queue entry's file)"); ap.add_argument('--out', required=True)
        ap.add_argument('--page', type=int, default=1)
        ap.add_argument('--pages', help="a range A-B, e.g. 1-6 for a book's title page and colophon; one image per page")
        a = ap.parse_args()
        try:
            print(cover(a.front_page, a.out, a.page, a.pages)); return
        except ValueError as e:
            sys.exit('--pages: %s' % e)
    if len(sys.argv) > 1 and sys.argv[1] == '--duplicate':
        ap = argparse.ArgumentParser(description='Register a received duplicate and remove the queue entry')
        ap.add_argument('--duplicate', required=True, help="the queue entry's id"); ap.add_argument('--source', required=True)
        ap.add_argument('--actor-file', required=True); ap.add_argument('--date', required=True); ap.add_argument('--apply', action='store_true')
        a = ap.parse_args()
        problems_found = register_duplicate(ROOT, a.duplicate, a.source, json.loads(Path(a.actor_file).read_text(encoding='utf-8')), a.date, a.apply)
        print('\n'.join(problems_found) or ('registered and removed from the queue' if a.apply else "dry run: identical with the source's material"))
        sys.exit(1 if problems_found else 0)
    if len(sys.argv) > 1 and sys.argv[1] == '--received-again':
        ap = argparse.ArgumentParser(description="Register a received PDF with other bytes but the same text as a source's original")
        ap.add_argument('--received-again', required=True, help="the queue entry's id"); ap.add_argument('--source', required=True)
        ap.add_argument('--owner-decision', help="the owner's words verbatim; required to register a file whose text differs")
        ap.add_argument('--material', help="bank path of the original to compare with, when the source has several PDFs")
        ap.add_argument('--actor-file', required=True); ap.add_argument('--date', required=True); ap.add_argument('--apply', action='store_true')
        a = ap.parse_args()
        problems_found, result = register_received_again(ROOT, a.received_again, a.source, json.loads(Path(a.actor_file).read_text(encoding='utf-8')),
                                                         a.date, a.apply, a.owner_decision, a.material)
        print(json.dumps(dict(result, errors=problems_found), ensure_ascii=False, indent=1))
        sys.exit(1 if problems_found else 0)
    if len(sys.argv) == 3 and sys.argv[1] == '--known':
        print(json.dumps(known_file(ROOT, sys.argv[2]), ensure_ascii=False, indent=1)); return
    if len(sys.argv) > 1 and sys.argv[1] == '--add':
        ap = argparse.ArgumentParser(description='Add a new file to an existing source and remove the queue entry')
        ap.add_argument('--add', required=True, help="the queue entry's id"); ap.add_argument('--source', required=True)
        ap.add_argument('--fname', required=True); ap.add_argument('--role', required=True, help='what the file is for the source')
        ap.add_argument('--confidential', choices=['true', 'false'], help="the owner's decision; required for a file with a sensitivity label")
        ap.add_argument('--confidential-reason', action='append', help='with --confidential true: a reason from the type registry (repeatable)')
        ap.add_argument('--actor-file', required=True); ap.add_argument('--date', required=True); ap.add_argument('--apply', action='store_true')
        a = ap.parse_args()
        decision = None if a.confidential is None else a.confidential == 'true'
        problems_found = add_material(ROOT, a.add, a.source, a.fname, a.role, json.loads(Path(a.actor_file).read_text(encoding='utf-8')), a.date, a.apply, decision, a.confidential_reason)
        print('\n'.join(problems_found) or ('saved, registered and removed from the queue' if a.apply else 'dry run: can be added to the source'))
        sys.exit(1 if problems_found else 0)
    if len(sys.argv) > 1 and sys.argv[1] == '--read':
        ap = argparse.ArgumentParser(description="Set the source's reading depth after an actual reading")
        ap.add_argument('--read', required=True, help='the source note')
        ap.add_argument('--depth', required=True, choices=[NAMES.field('read_depth', k) for k in ('full', 'main-text', 'partial', 'summary')])
        ap.add_argument('--extent', help='what has been read; required for a full, main-text or partial reading')
        ap.add_argument('--task', default=term('extraction'), choices=[term('extraction'), term('source-check')], help='the task the reading belonged to')
        ap.add_argument('--actor-file', required=True); ap.add_argument('--date', required=True); ap.add_argument('--apply', action='store_true')
        a = ap.parse_args()
        problems_found, changed_fields = set_read(ROOT, Path(a.read), a.depth, a.extent, json.loads(Path(a.actor_file).read_text(encoding='utf-8')), a.date, a.task, a.apply)
        print('\n'.join(problems_found) if problems_found else json.dumps(dict(apply=a.apply, modifications=changed_fields), ensure_ascii=False))
        sys.exit(1 if problems_found else 0)
    if len(sys.argv) > 1 and sys.argv[1] == '--mentions':
        ap = argparse.ArgumentParser(description='Add mentions to an existing source note')
        ap.add_argument('--mentions', required=True, help='the source note'); ap.add_argument('--name', action='append', required=True)
        ap.add_argument('--actor-file', required=True); ap.add_argument('--date', required=True); ap.add_argument('--apply', action='store_true')
        a = ap.parse_args()
        problems_found, new_items = add_mentions(ROOT, Path(a.mentions), a.name, json.loads(Path(a.actor_file).read_text(encoding='utf-8')), a.date, a.apply)
        print('\n'.join(problems_found) if problems_found else ('added: ' if a.apply else 'will add: ') + (', '.join(new_items) or 'nothing new'))
        if a.apply and new_items and not problems_found:
            import subprocess
            subprocess.run([sys.executable, str(ROOT / '00-System/scripts/navigation.py'), str(a.mentions), '--apply'], check=False)
        sys.exit(1 if problems_found else 0)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    if len(sys.argv) == 3 and sys.argv[1] == '--labels':  # show only labels, e.g. during the duplicate check
        print(json.dumps(sensitivity(Path(sys.argv[2]).read_bytes()), ensure_ascii=False)); return
    ap.add_argument('--spec', required=True); ap.add_argument('--actor-file', required=True); ap.add_argument('--date', required=True)
    ap.add_argument('--apply', action='store_true'); ap.add_argument('--out'); ap.add_argument('--root', default=str(ROOT))
    a = ap.parse_args(); root = Path(a.root)
    specs = json.loads(Path(a.spec).read_text(encoding='utf-8'))
    actor = json.loads(Path(a.actor_file).read_text(encoding='utf-8'))
    hashes = known_source_hashes(root); problems_found = []; plans = []
    title_list = [s.get('title') for s in specs]
    for t in set(title_list):
        if title_list.count(t) > 1:
            problems_found.append('the title %r appears more than once' % t)
    for s in specs:
        f, p = plan_item(root, s, actor, a.date, hashes)
        problems_found += f
        if p:
            plans.append(p)
    if problems_found:  # nothing is written when one entry fails
        print('\n'.join(problems_found)); sys.exit(1)
    result_out = {}
    for p in plans:
        rel = p['note'].relative_to(root).as_posix(); result_out[p['queue']['id']] = rel
        print(('created ' if a.apply else 'will create ') + rel)
        if p['missing']:
            print('  missing note (create-actor): ' + ', '.join(p['missing']))
        if p.get('mark'):
            print("  sensitivity label: %s; confidential: %s (the owner's decision)" % (', '.join(p['mark']), p['spec'].get('confidential')))
        if a.apply:
            write_plan(p)
    if a.out:
        Path(a.out).write_text(json.dumps(result_out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('applied' if a.apply else 'dry run')


if __name__ == '__main__':
    main()
