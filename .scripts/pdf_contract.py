"""Shared contract for PDF reading editions, page reviews and exact text citations."""
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
import html
import json
import re
import unicodedata
from text_check import digest, quote_match
from pdf_three_layers import apply_review

FORMATS = {term('source-extract-v3')}  # PDF reading editions with a page check
ANCHOR = re.compile(r'(?<!\\)\^([a-zA-Z0-9-]+)[ \t]*$', re.M)


# The label before a supplement's gap leaves out "in the saved PDF" when the gap text says so itself. The reading
# manifest records the label's form as supplement_label, so a change of form gives a new version.
SUPPLEMENT_LABEL = 2


def gap_label(gap):
    # The phrase agents use for the saved PDF, in the bank's language.
    if NAMES.value('phrases', 'saved_pdf').lower() in (gap or '').lower():
        return NAMES.text('pdf_contract_gap_label_short')
    return NAMES.text('pdf_contract_gap_label')

def inside(root, relative):
    root = Path(root).resolve()
    if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
        raise ValueError('Expected a relative file path')
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError('File path leaves its folder: ' + relative)
    return path

def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))

from note_io import load_note  # shared with the scripts that need no PDF module

def plain(text):
    """Display syntax only; no change to words, punctuation, numbers or negations."""
    text = re.sub(r'\[([^\]]+)\]\([^\n]*?\)', r'\1', text)
    text = re.sub(r'<br\s*/?>', ' ', text, flags=re.I)
    text = re.sub(r'</?sup>', '', text)
    text = html.unescape(text)
    text = re.sub(r'\\([\\\[\]#<>%=^*_])', r'\1', text)
    text = re.sub(r'^#{1,6}\s+', '', text)
    return unicodedata.normalize('NFC', text).strip()

def safe_markdown(text):
    """Keep tables and lists, but not embedded images, HTML or Obsidian objects."""
    text = text.replace('<!-- image -->', '')
    text = re.sub(r'!\[([^\]]*)\]\(([^\n]*?)\)',
                  lambda m: '\\!\\[' + m[1] + '\\]\\(' + m[2] + '\\)', text)
    text = text.replace('![[', '\\!\\[\\[').replace('[[', '\\[\\[').replace(']]', '\\]\\]')
    text = re.sub(r'<(?!/?sup>|br\s*/?>)[^>]*>', lambda m: html.escape(m[0]), text)
    text = re.sub(r'(?m)(?<!\\)\^(?=[\w-]+\s*$)', r'\\^', text)
    return text.strip()

# The page review must say how the page was reviewed: images only when needed.
SEEN = {term('image'), term('text')}
# Observations in page reviews that claim the page was seen, in every language, because the check rejects them.
SEEN_CLAIM = NAMES.pattern('page_seen', every_language=True)
SHORT_PAGE = 200


def image_required(raw, status):
    """Why the page must be seen as an image, or None when a text comparison is enough."""
    if '<!-- image -->' in raw:
        return NAMES.text('pdf_contract_image_found')
    if status != term('checked'):
        return NAMES.text('pdf_contract_not_fully_checked')
    if len(plain(raw).strip()) < SHORT_PAGE:
        return NAMES.text('pdf_contract_little_text')
    return None


# Checked supplements: content that is cut off or missing in the saved PDF but exists in the publisher's
# web edition. The supplement stands in the page's corrected text as whole paragraphs, is bound to its own version
# (address, retrieval date and SHA-256 of the retrieved material) and states the gap in the saved PDF. The PDF page
# can then be checked, because the gap is bounded and covered.
SUPPLEMENT_FIELDS = ('id', 'url', 'retrieved', 'sha256', 'gap', 'text')
SUPPLEMENT_ORIGINS = (term('fetched'), term('received'))
SUPPLEMENT_ID = re.compile(r'[a-z0-9][a-z0-9-]{0,40}')
SUPPLEMENT_URL = re.compile(r'https?://[^\s<>()\[\]]+')
SHA256 = re.compile(r'[0-9a-f]{64}')


def page_chunks(text):
    return re.split(r'\n\s*\n', text.strip()) if text.strip() else []


def supplement_blocks(text, review, root=None):
    """The page's supplements with their paragraph numbers. With root, a saved copy is checked against its hash."""
    items = review.get('supplements', [])
    if not isinstance(items, list):
        raise ValueError('supplements must be a list')
    chunks, used, result = page_chunks(text), set(), []
    for item in items:
        if not isinstance(item, dict) or any(not isinstance(item.get(k), str) or not item[k].strip() for k in SUPPLEMENT_FIELDS):
            raise ValueError('A supplement requires ' + ', '.join(SUPPLEMENT_FIELDS))
        if not SUPPLEMENT_ID.fullmatch(item['id']) or not SUPPLEMENT_URL.fullmatch(item['url']) or not SHA256.fullmatch(item['sha256']):
            raise ValueError('The supplement\'s id, address or SHA-256 is invalid: ' + item['id'])
        import datetime
        try:
            datetime.date.fromisoformat(item['retrieved'])
        except ValueError:
            raise ValueError('The supplement\'s retrieval date must be YYYY-MM-DD') from None
        if set(item) - set(SUPPLEMENT_FIELDS) - {'path', 'origin'}:
            raise ValueError('Unknown field in the supplement ' + item['id'])
        # Optional origin: 'received' for a file from the owner; without the field the supplement was retrieved.
        if item.get('origin', term('fetched')) not in SUPPLEMENT_ORIGINS:
            raise ValueError('The supplement\'s origin must be ' + term('fetched') + ' or ' + term('received') + ': ' + item['id'])
        own = page_chunks(item['text'])
        starts = [i for i in range(len(chunks) - len(own) + 1) if chunks[i:i + len(own)] == own]
        if len(starts) != 1:
            raise ValueError(f'The supplement {item["id"]} must appear exactly once as whole paragraphs in the page\'s corrected text')
        parts = list(range(starts[0] + 1, starts[0] + len(own) + 1))
        if used & set(parts):
            raise ValueError('Supplements must not overlap')
        used.update(parts)
        if 'path' in item:
            if root is not None and digest(inside(root, item['path']).read_bytes()) != item['sha256']:
                raise ValueError(f'The supplement {item["id"]}: the saved copy does not match its SHA-256')
        entry = dict(id=item['id'], url=item['url'], retrieved=item['retrieved'], sha256=item['sha256'],
                     gap=item['gap'], text_sha256=digest('\n\n'.join(own)), parts=parts)
        if 'path' in item:
            entry['path'] = item['path']
        if 'origin' in item:
            entry['origin'] = item['origin']
        result.append(entry)
    return result


def supplement_manifest(texts, reviews, root=None):
    """All supplements in the reading edition; the ids are unique across the pages."""
    result = []
    for page, text in texts.items():
        for entry in supplement_blocks(text, reviews[str(page)], root):
            result.append(dict(page=page, **entry))
    ids = [x['id'] for x in result]
    if len(ids) != len(set(ids)):
        raise ValueError('Supplement ids must be unique in the reading edition')
    return result


def seen_errors(reviews, raws):
    """Errors in how the pages were reviewed. reviews and raws are dicts from page number (str) to review and raw text."""
    errors = []
    observations = {p: [o.strip() for o in r.get('observations') or [] if isinstance(o, str)] for p, r in reviews.items()}
    # An observation on more than half of the pages is a stock sentence and does not show that this page was seen.
    counts = {}
    for values in observations.values():
        for o in set(values):
            counts[o] = counts.get(o, 0) + 1
    shared = {o for o, c in counts.items() if c >= 2 and 2 * c > len(observations)}
    for p, review in reviews.items():
        seen = review.get('seen_as')
        if seen not in SEEN:
            errors.append(f'Page {p}: set seen_as to ' + term('image') + ' or ' + term('text'))
            continue
        reason = image_required(raws[p], review.get('status'))
        if seen == term('text') and not reason and review.get('supplements'):
            reason = 'a supplement covers a gap in the saved PDF'
        if seen == term('text') and reason:
            errors.append(f'Page {p}: must be seen as an image, because {reason}')
        if seen == term('text') and any(SEEN_CLAIM.search(o) for o in observations[p]):
            errors.append(f'Page {p}: was only compared as text, but the observation says the page was seen')
        if seen == term('image') and not [o for o in observations[p] if o not in shared]:
            errors.append(f'Page {p}: write at least one observation from this very page, not only one that is on every page')
    return errors


# Short browser printouts with a clean text layer: the raw text is the PDF's own text layer split into
# paragraphs, not Docling. Only line breaks and spaces may separate it from the text layer.
TEXT_LAYER_FORMAT = term('text-layer-bank-input-v1')
TEXT_LAYER_EXTRACTOR = term('PDF text layer')
SHORT_BROWSER_PRINTOUT = 12


# Without the package pdf-full a PDF of any length is extracted from its text layer (prepare_sources.py
# --text-layer --without-docling), and a page without a usable text layer is transcribed by the agent from the page image.
# Both are marked: the extraction says `without_docling`, the reading edition's extractor name says it, and each
# transcribed page names who transcribed it, with which model and when. The marks are checked here, so they cannot be
# left out at publication or removed afterwards: the extraction lists the pages (`transcribe_pages`) and is hash-bound.
WITHOUT_DOCLING = NAMES.text('pdf_publish_without_docling')
WITH_TRANSCRIPTION = NAMES.text('pdf_publish_with_transcription')
TRANSCRIPTION = NAMES.text('transcription_method')
UNKNOWN = NAMES.field('marker', 'unknown')


def transcribed_pages(reviews):
    return sorted(int(p) for p, r in reviews.items() if r.get('transcription') is not None)


def extractor_tool(extraction, reviews):
    """The tool name of a text layer package in the reading edition's extractor name, with its marks."""
    return (TEXT_LAYER_EXTRACTOR + (WITHOUT_DOCLING if extraction.get('without_docling') is True else '')
            + (WITH_TRANSCRIPTION if transcribed_pages(reviews) else ''))


def marking_errors(extraction, reviews, extractor_name=None):
    """Errors when an extraction without Docling or an agent's transcription is not marked as such."""
    errors = []
    pages = transcribed_pages(reviews)
    if pages and extraction.get('without_docling') is not True:
        errors.append('Pages %s are marked as transcribed, but the extraction is not marked as made without Docling' % pages)
    # The extraction names the pages without a usable text layer, and it is bound by the package's hashes, so a mark
    # cannot be taken off a page afterwards.
    wanted = sorted(extraction.get('transcribe_pages') or []) if extraction.get('without_docling') is True else pages
    if pages != wanted:
        errors.append('The extraction names pages %s as transcribed from the page image, but the page review marks %s' % (wanted, pages))
    for p in pages:
        review, mark = reviews[str(p)], reviews[str(p)]['transcription']
        if not isinstance(mark, dict) or mark.get('method') != TRANSCRIPTION:
            errors.append(f'Page {p}: the transcription mark must name the method "{TRANSCRIPTION}"')
            continue
        for field in ('agent', 'model', 'model_id', 'date'):
            if not isinstance(mark.get(field), str) or not mark[field].strip() or mark[field] != review.get(field):
                errors.append(f'Page {p}: the transcription mark must name the {field} of the page review (apply_page_check.py fills it in)')
        if mark.get('agent') == UNKNOWN:
            errors.append(f'Page {p}: a transcription must name the agent that made it')
        if review.get('seen_as') != term('image'):
            errors.append(f'Page {p}: a transcribed page must be seen as an image')
    if extractor_name is not None and extraction.get('tool') == term('pdf-text-layer'):
        want = extractor_tool(extraction, reviews)
        if not str(extractor_name).startswith(want) or (WITHOUT_DOCLING in str(extractor_name)) != (extraction.get('without_docling') is True):
            errors.append(f'The reading edition\'s extractor name must begin with "{want}", so the way the text was made can be seen')
    return errors


def _letters(text):
    return ''.join(ch for ch in unicodedata.normalize('NFKC', text) if not ch.isspace())


def raw_from_text_layer(rawpdf, raws):
    """Errors when a page's raw text is not the text layer itself (apart from line breaks and spaces)."""
    layer = {x['page']: x.get('text') or '' for x in rawpdf['pages']}
    return [f'Page {p}: the raw text is not the PDF\'s text layer' for p, raw in raws.items()
            if _letters(raw) != _letters(layer.get(int(p), ''))]


def blocks(body):
    result = {}
    for match in ANCHOR.finditer(body):
        anchor = match[1]
        if anchor in result:
            raise ValueError('Duplicate block anchor: ' + anchor)
        before = body[:match.start()].rstrip()
        chunk = before.rsplit('\n\n', 1)[-1]
        # An inline anchor belongs to the paragraph on the same line.
        result[anchor] = dict(text=chunk, plain=plain(chunk))
    return result

def render_clean(title, texts, reviews, relative_pdf, revision):
    """The source's text with human page references; addresses live in the manifest."""
    body = title + '\n\n'
    indexed, entries = {}, []
    for page, text in texts.items():
        body += ('## ' + NAMES.text('pdf_contract_page_heading', page=page) + '\n\n'
                 + NAMES.text('pdf_contract_original_page_link', page=page, relative_pdf=relative_pdf) + '\n\n')
        issues = reviews[str(page)]['issues']
        if issues:
            body += '> ' + NAMES.text('pdf_contract_caveat_label') + ': ' + ' '.join(safe_markdown(x).replace('\n', ' ') for x in issues) + '\n\n'
        # Supplements are marked visibly: the gap in the saved PDF before, and where the PDF text continues after.
        supplements = supplement_blocks(text, reviews[str(page)])
        first = {s['parts'][0]: s for s in supplements}
        last = {s['parts'][-1]: s for s in supplements}
        by_part = {part: s for s in supplements for part in s['parts']}
        for part, chunk in enumerate(page_chunks(text), 1):
            if part in first:
                s = first[part]
                from urllib.parse import urlsplit
                body += (f'> {NAMES.text("pdf_contract_supplement_label")}: [{urlsplit(s["url"]).netloc}]({s["url"]}), {s.get("origin", term("fetched"))} '
                         f'{s["retrieved"]}. ' + gap_label(s['gap']) + safe_markdown(s['gap']).replace('\n', ' ') + '\n\n')
            anchor = f'v3-{revision[:12]}-p{page:04d}-b{part:04d}'
            rendered = safe_markdown(chunk)
            start = len(body)
            body += rendered + '\n\n'
            entries.append(dict(anchor=anchor, page=page, part=part, text_sha256=digest(chunk),
                                start=start, end=start + len(rendered)))
            indexed[anchor] = dict(text=rendered, plain=plain(rendered), page=page)
            if part in by_part:
                s = by_part[part]
                indexed[anchor]['supplement'] = dict(id=s['id'], sha256=s['sha256'])
            if part in last:
                body += '> ' + NAMES.text('pdf_contract_supplement_end') + '\n\n'
    return body, entries, indexed


def citation_link(root, path, control, anchor):
    block = control['blocks'][anchor]
    fragment = NAMES.text('pdf_contract_page_heading', page=block['page'])
    return Path(path).relative_to(root).as_posix() + '#' + fragment

def manifest_path(root, path, data):
    if not data.get('text_manifest'):
        raise ValueError('The PDF reading edition has no text_manifest')
    return inside(root, data['text_manifest'])

def inspect_reading(root, path, data=None, body=None):
    """Reject outdated text, raw layers, page review, coverage and false block anchors."""
    root, path = Path(root), Path(path)
    if data is None:
        data, body = load_note(path)
    if data.get('format') not in FORMATS:
        return None
    mf = manifest_path(root, path, data)
    manifest = read_json(mf)
    base = mf.parent
    original = inside(root, data['material_path'])
    sh = digest(original.read_bytes())
    if sh != manifest.get('source_sha256') or sh != data.get('material_sha256'):
        raise ValueError('The original has changed since the PDF page review')
    if manifest.get('reading_id') != data.get('id') or manifest.get('material_id') != data.get('material_id'):
        raise ValueError('Reading edition and manifest have different identities')
    if manifest.get('source_id') not in data.get('source_ids', []):
        raise ValueError('The manifest belongs to another source')
    if manifest.get('reading_path') != path.relative_to(root).as_posix():
        raise ValueError('The manifest points to another reading edition')
    if digest(path.read_bytes()) != manifest.get('reading_sha256'):
        raise ValueError('The reading edition has changed since the PDF page review')
    for relative, expected in manifest.get('artifacts', {}).items():
        if digest(inside(base, relative).read_bytes()) != expected:
            raise ValueError('PDF raw layer or page review changed: ' + relative)
    reviewpath = inside(root, data['review_manifest'])
    if reviewpath != base / term('page-check.json'):
        raise ValueError('review_manifest and reading manifest are not from the same version')
    reviews = read_json(reviewpath)
    count = manifest.get('total_pages')
    if type(count) is not int or count < 1 or set(reviews) != {str(i) for i in range(1, count + 1)}:
        raise ValueError('The page review does not cover all PDF pages')
    from pypdf import PdfReader
    import pdf_limits; pdf_limits.raise_parsing_limit()
    pdf = PdfReader(str(original))
    if pdf.is_encrypted and not pdf.decrypt(''):
        raise ValueError('The PDF cannot be opened without a password')
    if len(pdf.pages) != count:
        raise ValueError('The page review does not cover the original\'s actual PDF page count')
    rawpdf = read_json(base / 'raw-pdf.json')
    if rawpdf.get('source_sha256') != sh or [p['page'] for p in rawpdf['pages']] != list(range(1, count + 1)):
        raise ValueError('The native raw extract does not belong to the whole PDF version')
    if data.get('page_count') != count:
        raise ValueError('Wrong page_count in the PDF reading edition')
    partial, page_texts = [], {}
    bodyblocks = {}
    contract_blocks = manifest.get('blocks')
    if manifest.get('format') != term('source-extract-v3-bundle-1') or not isinstance(contract_blocks, list):
        raise ValueError('The reading manifest has an unknown format or no block list')
    for p in range(1, count + 1):
        review = reviews[str(p)]
        raw = inside(base, review['raw_file']).read_text(encoding='utf-8')
        text = inside(base, review['reading_file']).read_text(encoding='utf-8')
        corrected, _, status, issues = apply_review(raw, review, sh, digest(raw), p)
        if corrected != text:
            raise ValueError(f'Page {p}: correction trail and checked text differ')
        if status != term('checked'):
            partial.append(p)
        if f'#page={p}>' not in body:
            raise ValueError(f'Page {p}: reference to the original is missing')
        if any(issue not in body and safe_markdown(issue) not in body for issue in issues):
            raise ValueError(f'Page {p}: a specific uncertainty is hidden in the reading edition')
        chunks = re.split(r'\n\s*\n', text.strip()) if text.strip() else []
        for i, chunk in enumerate(chunks, 1):
            found = [x for x in contract_blocks if x['page'] == p and x['part'] == i]
            if len(found) != 1 or found[0]['text_sha256'] != digest(chunk):
                raise ValueError(f'Page {p}: missing or wrong block manifest')
            anchor, rendered = found[0]['anchor'], safe_markdown(chunk)
            actual = body.lstrip('\n')[found[0]['start']:found[0]['end']]
            if actual != rendered:
                raise ValueError(f'Page {p}: block {anchor} differs from the checked text')
            bodyblocks[anchor] = dict(text=actual, plain=plain(actual), page=p)
        page_texts[p] = text
    if manifest.get('supplements', []) != supplement_manifest(page_texts, reviews, root):
        raise ValueError('The supplements\' version binding does not match the page review')
    if str((data.get('extractor') or {}).get('name', '')).startswith(TEXT_LAYER_EXTRACTOR):
        text_layer_errors = raw_from_text_layer(rawpdf, {p: inside(base, reviews[str(p)]['raw_file']).read_text(encoding='utf-8')
                                                       for p in range(1, count + 1)})
        if text_layer_errors:
            raise ValueError('; '.join(text_layer_errors))
    if (base / 'extraction.json').is_file():
        unmarked = marking_errors(read_json(base / 'extraction.json'), reviews, (data.get('extractor') or {}).get('name', ''))
        if unmarked:
            raise ValueError('; '.join(unmarked))
    coverage = term('partial') if partial else term('full')
    if data.get('coverage') != coverage or manifest.get('coverage') != coverage:
        raise ValueError('coverage does not match the current page review')
    if sorted(data.get('poor_pages', [])) != partial or sorted(manifest.get('partial_pages', [])) != partial:
        raise ValueError('The specific remaining page numbers do not match')
    if re.search(r'!\[|!\[\[|<img\b', body):
        raise ValueError('The PDF reading edition contains embedded images')
    if manifest.get('supplement_label') != SUPPLEMENT_LABEL:
        raise ValueError('The reading manifest has another supplement label than %s' % SUPPLEMENT_LABEL)
    expected, entries, indexed = render_clean(manifest['title'], page_texts, reviews,
                                              manifest['relative_pdf'], manifest['revision'])
    if body.lstrip('\n').rstrip() != expected.rstrip() or contract_blocks != entries:
        raise ValueError('The reading edition\'s order or the text outside the checked blocks has changed')
    for anchor, block in indexed.items():
        if 'supplement' in block:
            bodyblocks[anchor]['supplement'] = block['supplement']
    export = inside(root, data['text_export'])
    if export.read_bytes() != expected.rstrip().encode('utf-8') + b'\n':
        raise ValueError('The plain text export differs from the reading edition')
    if ANCHOR.search(body):
        raise ValueError('Technical block anchors must not show in the clean reading edition')
    return dict(manifest=manifest, manifest_path=mf, reviews=reviews,
                review_sha256=digest(reviewpath.read_bytes()), blocks=bodyblocks, pages=page_texts)

def citation_errors(root, citation, readings):
    required = ['reading_id', 'anchor', 'quote', 'reading_sha256', 'source_sha256', 'review_sha256']
    if not isinstance(citation, dict) or any(not isinstance(citation.get(k), str) or not citation[k] for k in required):
        return ['Text citation is missing id, anchor, verbatim quote or version hashes']
    selected = readings.get(citation['reading_id'])
    if selected is None:
        return ['The text citation does not point to a valid checked reading edition']
    m = selected['manifest']
    if (citation['reading_sha256'] != m['reading_sha256'] or citation['source_sha256'] != m['source_sha256']
            or citation['review_sha256'] != selected['review_sha256']):
        return ['The text citation needs a new check after a changed PDF, reading edition or page review']
    block = selected['blocks'].get(citation['anchor'])
    if not block or not block.get('page'):
        return ['The text citation points to a historical or missing text anchor']
    if selected['reviews'][str(block['page'])]['status'] != term('checked'):
        return ['The text citation is on a page with specific uncertainties; use and check the original']
    # A quote from a web supplement is bound to the supplement's version, not only to the PDF page.
    supplement = block.get('supplement')
    if supplement and (citation.get('supplement_id') != supplement['id'] or citation.get('supplement_sha256') != supplement['sha256']):
        return ['The quote is in a web supplement; bind it to the supplement\'s id and version (supplement_id, supplement_sha256)']
    if not supplement and (citation.get('supplement_id') or citation.get('supplement_sha256')):
        return ['The quote is bound to a supplement, but is in the PDF page\'s own text']
    if not quote_match(citation['quote'], block['plain'])['match']:
        return ['The quote\'s wording is not in the given checked text block']
    if citation.get('page', block['page']) != block['page']:
        return ['The quote\'s PDF page number does not match the text anchor']
    return []
