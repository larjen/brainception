"""Compare Docling's page text with the PDF's text layer and the PDF's pages before the page review is filled in.

The block changes nothing. It reads a Docling raw package (raw-pdf.json and docling-pages/) and, when it
exists, the preserved PDF original, and reports per page:

  lost       Connected text fragments in the text layer that are not in Docling's text, not even
             in headers and footers. The comparison ignores spaces, upper and lower case,
             punctuation and ligatures, so columns in another order do not give findings.
  word_errors  Words Docling has split or joined compared with the text layer, for example "andtrust",
             "Smith 's" and "help workers". The character comparison without spaces does not see them.
  addresses  Web addresses and DOIs in the text that are not in the text layer character for character.
  scanning   Why the page is a scan: no text layer (Docling's text is OCR), a full-page image
             with an invisible OCR text layer, or visible text that is an image over an invisible text layer.
  invisible  Words in the text layer that are not visible on the page: the page is rendered with and without the text
             objects, and a word whose area is the same in both is invisible (invisible rendering, white text, cut off
             or outside the page). Text covered by a shape that also covers visible text is not caught;
             scattered single words where the character boxes do not fit the glyphs are not decided (invisible_undecided).
  repeated_line  The last line of the page's text layer when it is invisible and verbatim the next page's first line:
             Chrome printouts repeat the line at the page break. It is named as one line and not as invisible fragments,
             and when the post-processing's proposal has removed it, it stands under repeated_line_solved.

and for the whole document `reading_order`: page numbers like "4/17" in a browser printout's footer when they do not
follow the PDF pages.

  python3 00-System/scripts/page_compare.py <raw package> [--pdf <original.pdf>] [--text <review file.json>]

With --text, the review file's corrected text (after the changes) is compared instead of Docling's raw text.
The PDF part needs pypdfium2 and Pillow (the pdf or docling role in local_env.py); the rest uses only the standard library.
"""
import argparse
import json
import re
import unicodedata
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # sentences written into page reviews, in the content language

# 2: the page's own box decides its size and a repeated line at a page break is named as one line, so
# the findings on invisible text and scans differ from version 1. A published page check keeps the version it was made
# with and stays valid; reregister_reading.py --page-check lifts its machine reasons to the current version.
VERSION = 2
WINDOW = 4          # words in each window that must be found again in Docling's text
MIN_WORDS = 3       # a lost fragment must have at least this many words ...
MIN_LETTERS = 12    # ... or at least this many letters and digits
MAX_STUMP = 160     # characters shown of a long fragment


def _fold(s):
    """Shared normalisation: NFKC (ligatures), lower case, HTML entities and Markdown escapes."""
    s = unicodedata.normalize('NFKC', s).replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>')
    return re.sub(r'\\([_*\[\]#|`>-])', r'\1', s).casefold()


def _dense(s):
    """Only letters and digits; spaces, punctuation and hyphens at line breaks disappear."""
    return ''.join(ch for ch in _fold(s) if ch.isalnum())


def _markdown_plain(s):
    s = s.replace('<!-- image -->', ' ')
    return re.sub(r'^\s*#{1,6}\s+|\|', ' ', s, flags=re.M)


def lost(layer, docling):
    """Fragments of the text layer that are not in Docling's text (order and spaces do not matter)."""
    raw_words = re.findall(r'\S+', unicodedata.normalize('NFKC', layer))
    keys = [_dense(w) for w in raw_words]
    idx = [i for i, k in enumerate(keys) if k]
    if not idx:
        return []
    target = _dense(_markdown_plain(docling))
    covered = [False] * len(idx)
    width = min(WINDOW, len(idx))
    for start in range(len(idx) - width + 1):
        piece = ''.join(keys[idx[j]] for j in range(start, start + width))
        if piece in target:
            for j in range(start, start + width):
                covered[j] = True
    found, run = [], []
    for j, ok in enumerate(covered + [True]):
        if not ok:
            run.append(j)
            continue
        if run:
            letters = sum(len(keys[idx[k]]) for k in run)
            alpha = sum(ch.isalpha() for k in run for ch in keys[idx[k]] if ord(ch) < 0x250)
            # Numbers alone (table cells) and undecoded glyphs ("/square4", control characters) are not lost reading text.
            junk = any(re.search(r'/[A-Za-z]+\d|[\x00-\x08\x0e-\x1f]', raw_words[idx[k]]) for k in run)
            if (len(run) >= MIN_WORDS or letters >= MIN_LETTERS) and alpha >= 6 and not junk:
                text = ' '.join(raw_words[idx[k]] for k in run)
                found.append(text if len(text) <= MAX_STUMP else text[:MAX_STUMP] + ' …')
            run = []
    return found


def _layer_words(layer_text):
    """The text layer's words in order, with hyphenation at line breaks joined (identi-\\nfied -> identified)."""
    joined = re.sub(r'(\w)[-\u00ad]\s*\n\s*(\w)', r'\1\2', unicodedata.normalize('NFKC', layer_text))
    return [t.casefold().replace('’', "'") for t in re.findall(r"[^\W_]+(?:['’][^\W_]+)*", joined)]


class Vocabulary:
    """The text layer's words, their frequency and two- and three-word phrases."""

    def __init__(self, layer_text):
        words = _layer_words(layer_text)
        self.count = {}
        for w in words:
            self.count[w] = self.count.get(w, 0) + 1
        self.phrases = set()
        for n in (2, 3):
            for i in range(len(words) - n + 1):
                self.phrases.add(' '.join(words[i:i + n]))

    def __contains__(self, word):
        return word in self.count

    def __bool__(self):
        return bool(self.count)

    def frequent(self, word):
        return self.count.get(word, 0) >= 3


def _split(word, vocab, parts=3):
    """Split a joined word into up to three words from the text layer."""
    if parts == 1:
        return [word] if word in vocab else None
    for i in range(2, len(word) - 1):
        head = word[:i]
        if head in vocab:
            rest = _split(word[i:], vocab, parts - 1)
            if rest:
                return [head] + rest
    return [word] if word in vocab else None


def _plausible(parts, vocab):
    """Reject splits caused only by the text layer's own breaks: short fragments and broken ligatures ("con flicts")."""
    for i, part in enumerate(parts):
        if len(part) < 3 and not vocab.frequent(part):
            return False
        if len(part) < 6 and vocab.count.get(part, 0) < 2:
            return False  # a fragment found only here is the text layer's own break ("pro cess")
        if i and part[:2] in ('fi', 'fl', 'ff'):
            return False  # the text layer breaks the ligature; R5 in pdf_postprocess handles it
    return True


TOKEN = re.compile(r"'?[^\W_]+(?:'[^\W_]+)*")


def word_errors(text, vocab, docling_words=None):
    """Split and joined words in Docling's text compared with the text layer's vocabulary.

    A joined word is reported only when each part also stands as a word on its own in Docling's text. That
    tells Docling's joins ("andtrust") from the text layer's own breaks ("pro cess")."""
    if not vocab:
        return []
    plain = unicodedata.normalize('NFKC', _markdown_plain(text)).replace('’', "'")
    tokens = list(TOKEN.finditer(plain))
    found = []
    for ma, mb in zip(tokens, tokens[1:]):
        if not plain[ma.end():mb.start()].isspace():
            continue  # hyphen, slash or punctuation between: not a split word
        a, b = ma.group(0), mb.group(0)
        la, lb = a.casefold(), b.casefold()
        joined = la + lb
        if any(ch.isdigit() for ch in joined) or joined not in vocab:
            continue
        if lb.startswith("'") or (la not in vocab and lb not in vocab):
            # If both parts also stand elsewhere as words in Docling's text, it is the text layer that joined them.
            known = docling_words is not None and not lb.startswith("'") and \
                docling_words.get(la, 0) >= 2 and docling_words.get(lb, 0) >= 2
            if f'{la} {lb}' not in vocab.phrases and not known:
                found.append(NAMES.text('page_compare_word_error', docling=f'{a} {b}', layer=joined))
    for m in tokens:
        t = m.group(0)
        lt = t.casefold()
        if len(lt) < 6 or lt in vocab or lt.startswith("'") or any(ch.isdigit() for ch in lt):
            continue
        parts = _split(lt, vocab)
        if parts and len(parts) > 1 and ' '.join(parts) in vocab.phrases and _plausible(parts, vocab) \
                and (docling_words is None or all(part in docling_words for part in parts)):
            found.append(NAMES.text('page_compare_word_error', docling=t, layer=' '.join(parts)))
    return list(dict.fromkeys(found))


ADDRESS = re.compile(r'(?:https?://|www\.)[^\s<>"\]\)]+|\b10\.\d{4,9}/[^\s<>"\]\)]+', re.I)


def _address_key(s):
    s = unicodedata.normalize('NFKC', s)
    s = re.sub(r'\\([_*\[\]#|`>-])', r'\1', s)
    return re.sub(r'\s+', '', s).rstrip('.,;:')


def addresses(text, layer):
    """Web addresses and DOIs in the text that are not in the text layer character for character (without spaces)."""
    if not layer.strip():
        return []
    flat = _address_key(layer)
    unhyphen = _address_key(re.sub(r'-\s*\n\s*', '', layer))
    found = []
    # Link targets in Markdown (](...)) come from the PDF's link annotations, not from the visible text.
    shown = re.sub(r'\]\((?:[^()]|\([^()]*\))*\)', ']', unicodedata.normalize('NFKC', text))
    for m in ADDRESS.finditer(shown):
        key = _address_key(m.group(0))
        if len(key) < 8:
            continue
        if key in flat or key in unhyphen or key.casefold() in flat.casefold():
            continue
        # A line break can both split an address at a real hyphen and insert a hyphenation, and an
        # underscore can stand as a space in the text layer. So also compare without - and _; a
        # dash or another character instead of the hyphen is still reported.
        loose = key.replace('-', '').replace('_', '')
        if loose and loose in flat.replace('-', '').replace('_', ''):
            continue
        found.append(key)
    return list(dict.fromkeys(found))


FOOTER = re.compile(r'(?<![\d/])(\d{1,3})\s?/\s?(\d{1,3})(?![\d/])')


def reading_order(pages):
    """The browser printout's page numbers (n/m) per PDF page; None when they follow the PDF pages or are missing."""
    candidates = {}
    for p, text in pages.items():
        for m in FOOTER.finditer(text):
            n, total = int(m.group(1)), int(m.group(2))
            if 1 <= n <= total and total >= 2:
                candidates.setdefault(total, {}).setdefault(p, []).append(n)
    if not candidates:
        return None
    total, hits = max(candidates.items(), key=lambda kv: len(kv[1]))
    if len(hits) < max(2, len(pages) // 2) or total != len(pages):
        return None
    printed = {}
    for p, values in hits.items():
        # The last n/m on the page is the browser's footer.
        printed[p] = values[-1]
    if all(printed.get(p) == p for p in pages if p in printed):
        return None
    order = [p for p, _ in sorted(printed.items(), key=lambda kv: kv[1])]
    return dict(total=total, footer={str(p): n for p, n in sorted(printed.items())},
                order=order,
                message=NAMES.text('page_compare_order', order=', '.join(map(str, order))))


FULL_PAGE = 0.85    # share of the page an image must cover to be a full-page image
CONTRAST = 40       # greyscale difference with and without text below which a word counts as invisible
IMAGE_TEXT = 0.3    # share of invisible words above which the page counts as text as an image
MIN_JUDGED = 30     # words needed before a page can count as text as an image
PAD = 0.5           # margin around the word relative to the line height
SCALE = 2           # rendering at 144 dpi for the visibility check


def pdf_pages(pdf):
    """Per page: whether it is a scan (and why), and words in the text layer that are not visible on the page. Needs pypdfium2."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    document = pdfium.PdfDocument(str(pdf))
    result = {}
    try:
        for number in range(1, len(document) + 1):
            page = document[number - 1]
            try:
                result[number] = _pdf_page(page, raw)
            finally:
                page.close()
    finally:
        document.close()
    return result


def _pdf_page(page, raw):
    width, height = page.get_size()
    area = width * height or 1
    full_images, text_objects, invisible_objects = 0, 0, 0
    for obj in page.get_objects(max_depth=15):
        if obj.type == raw.FPDF_PAGEOBJ_IMAGE:
            left, bottom, right, top = obj.get_bounds()
            covered = max(0, min(right, width) - max(left, 0)) * max(0, min(top, height) - max(bottom, 0))
            if covered / area >= FULL_PAGE:
                full_images += 1
        elif obj.type == raw.FPDF_PAGEOBJ_TEXT:
            text_objects += 1
            if raw.FPDFTextObj_GetTextRenderMode(obj.raw) == raw.FPDF_TEXTRENDERMODE_INVISIBLE:
                invisible_objects += 1
    textpage = page.get_textpage()
    try:
        words = _words_with_position(textpage)
    finally:
        textpage.close()
    reason = None
    if full_images and not words:
        reason = NAMES.text('page_compare_scan_no_layer')
    elif full_images and text_objects and invisible_objects * 2 >= text_objects:
        reason = NAMES.text('page_compare_scan_hidden_ocr')
    hidden, judged, share, runs, uncertain = [], 0, 0, [], 0
    # The page's effective box, also when the boxes are inherited from the document: get_cropbox() then answers with a
    # default size, and every word would be looked for in the wrong place of the rendering.
    crop_left, crop_bottom, crop_right, crop_top = page.get_bbox()
    if not reason and words and page.get_rotation() == 0:  # a rotated page is not decided
        # The page is rendered with and without the text objects. A word whose area is the same in the two images adds
        # nothing to what is visible: invisible rendering, white text, text cut off or covered by a shape.
        # If the word overlaps other, visible text, the difference shows anyway, so such text is not reported.
        from PIL import ImageChops
        before = _render(page)
        for obj in reversed([o for o in page.get_objects(max_depth=15) if o.type == raw.FPDF_PAGEOBJ_TEXT]):
            page.remove_obj(obj)  # only in memory; the PDF file is not saved
        difference = ImageChops.difference(before, _render(page))
        for text, (left, bottom, right, top) in words:
            if len(_dense(text)) < 3:
                continue  # ligature fragments and single characters often have an empty character box
            left, right = sorted((left, right))
            bottom, top = sorted((bottom, top))
            if right - left < 0.5 or top - bottom < 0.5:
                continue  # the character box cannot decide anything
            judged += 1
            runs.append(False)
            if right <= crop_left or left >= crop_right or top <= crop_bottom or bottom >= crop_top:
                hidden.append(text)  # entirely outside the visible page
                runs[-1] = True
                continue
            # Character boxes can be slightly off the glyphs; a word counts as invisible only when the area
            # around it does not change either.
            pad = (top - bottom) * PAD
            # The rendering starts at the crop box's top left corner.
            box = (max(0, int((left - crop_left - pad) * SCALE)), max(0, int((crop_top - top - pad) * SCALE)),
                   min(before.width, int((right - crop_left + pad) * SCALE) + 1),
                   min(before.height, int((crop_top - bottom + pad) * SCALE) + 1))
            if difference.crop(box).getextrema()[1] < CONTRAST:
                hidden.append(text)
                runs[-1] = True
        share = len(hidden) / judged if judged else 0
        groups = sum(1 for i, h in enumerate(runs) if h and (i == 0 or not runs[i - 1]))
        if share >= IMAGE_TEXT and judged >= MIN_JUDGED:
            # Most of the text layer is not visible: the visible text is an image, and the text layer is OCR.
            reason, hidden = NAMES.text('page_compare_text_as_image'), []
        elif len(hidden) >= 6 and len(hidden) < 2 * groups:
            # Scattered single words amid visible text: the character boxes do not fit the glyphs, so nothing is decided.
            uncertain, hidden = len(hidden), []
    return dict(scanning=reason, invisible=_collect_words(hidden)[:20], share_invisible=round(share, 2),
                invisible_undecided=uncertain, invisible_words=hidden)


def _render(page):
    bitmap = page.render(scale=SCALE, grayscale=True)
    try:
        return bitmap.to_pil().convert('L')
    finally:
        bitmap.close()


def _words_with_position(textpage):
    """The text layer's words with their combined bounds in PDF coordinates."""
    words, current, box = [], [], None
    count = textpage.count_chars()
    for i in range(count):
        ch = textpage.get_text_range(i, 1)
        if not ch or ch.isspace() or ch in '\x00\ufffe\r\n':
            if current:
                words.append((''.join(current), box))
            current, box = [], None
            continue
        left, bottom, right, top = textpage.get_charbox(i)
        if box and (left < box[0] - 2 or bottom > box[3] or top < box[1]):
            words.append((''.join(current), box))  # new line without a space between
            current, box = [], None
        current.append(ch)
        box = (left, bottom, right, top) if box is None else (min(box[0], left), min(box[1], bottom), max(box[2], right), max(box[3], top))
    if current:
        words.append((''.join(current), box))
    return words


def _collect_words(words):
    """Invisible words grouped in pieces of about 80 characters at most, so "Layout ref. <A-01> draft" shows together."""
    groups, line = [], []
    for w in words:
        line.append(w)
        if len(' '.join(line)) > 80:
            groups.append(' '.join(line))
            line = []
    if line:
        groups.append(' '.join(line))
    return groups


def _run(want, words):
    """Where the word sequence want stands as a connected run in words, or -1."""
    for i in range(len(words) - len(want) + 1):
        if words[i:i + len(want)] == want:
            return i
    return -1


def _judged(line):
    """The line's words as the visibility check judges them: words of fewer than three letters or digits are left out."""
    return [_dense(w) for w in line.split() if len(_dense(w)) >= 3]


def repeated_lines(layer, facts):
    """{page: line} where one of the last three lines of the page's text layer is invisible on the page and verbatim one
    of the first three lines of the next page's text layer, where it is visible. layer: {page: text layer};
    facts: pdf_pages(). Without the PDF's facts nothing is found: the text alone cannot tell the copy from the page's
    own text. The line must have at least three judged words and stand once among the page's lines."""
    out = {}
    for p in sorted(layer):
        hidden = [_dense(w) for w in (facts.get(p) or {}).get('invisible_words') or []]
        if not hidden or not (layer.get(p + 1) or '').strip():
            continue
        lines = [x.strip() for x in layer[p].split('\n') if x.strip()]
        first = [x.strip() for x in layer[p + 1].split('\n') if x.strip()][:3]
        hidden_next = [_dense(w) for w in (facts.get(p + 1) or {}).get('invisible_words') or []]
        for line in reversed(lines[-3:]):
            want = _judged(line)
            if len(want) >= 3 and line in first and lines.count(line) == 1 and _run(want, hidden) >= 0 \
                    and _run(want, hidden_next) < 0:
                out[p] = line
                break
    return out


def compare(bundle, pdf=None, reviews=None, suggested=None, facts=None):
    """Report for the whole raw package. reviews: review file (page -> review), when the corrected text is to be used.

    suggested: {page number: Docling's text after the post-processing's own proposals}. Joined and split words are then
    looked for in that text, and a find in the raw text that the proposals remove is listed under `solved_words`
    instead of `word_errors`: a proposal that restores a dash between two words has already settled it.
    facts: the result of pdf_pages() when the caller has already rendered the PDF's pages."""
    bundle = Path(bundle)
    native = json.loads((bundle / 'raw-pdf.json').read_text(encoding='utf-8'))
    layer = {p['page']: p.get('text') or '' for p in native['pages']}
    doc = '\n'.join(layer[p] for p in sorted(layer))
    facts = facts if facts is not None else (pdf_pages(pdf) if pdf else {})
    repeated = repeated_lines(layer, facts)
    vocab = Vocabulary(doc)
    docling_words = {}
    for p in layer:
        for t in TOKEN.findall(unicodedata.normalize('NFKC', (bundle / f'docling-pages/{p:03d}-reading.txt')
                                                     .read_text(encoding='utf-8')).replace('’', "'")):
            docling_words[t.casefold()] = docling_words.get(t.casefold(), 0) + 1
    pages, shown = {}, {}
    for p in sorted(layer):
        reading = (bundle / f'docling-pages/{p:03d}-reading.txt').read_text(encoding='utf-8')
        allpath = bundle / f'docling-pages/{p:03d}-all-text.txt'
        alltext = allpath.read_text(encoding='utf-8') if allpath.exists() else reading
        review = (reviews or {}).get(str(p))
        text = apply_changes(reading, review.get('changes') or []) if review else reading
        shown[p] = alltext
        entry = dict(lost=lost(layer[p], reading + '\n' + alltext),
                     word_errors=word_errors(text, vocab, docling_words) if layer[p].strip() else [],
                     addresses=addresses(text, doc))
        if suggested and p in suggested and suggested[p] != text and entry['word_errors']:
            after = word_errors(suggested[p], vocab, docling_words)
            entry['solved_words'] = [item for item in entry['word_errors'] if item not in after]
            entry['word_errors'] = after
        entry.update(facts.get(p, {}))
        if not entry.get('scanning') and not layer[p].strip() and len(_dense(_markdown_plain(reading))) >= 20:
            entry['scanning'] = NAMES.text('page_compare_no_text_layer')
        if entry.get('invisible'):
            entry['lost'] = _without_invisible(entry['lost'], entry['invisible'])
        hidden = entry.pop('invisible_words', None) or []
        if p in repeated and _dense(repeated[p]) in _dense(_markdown_plain(text)):
            # One whole repeated line, not invisible fragments: it is named as such, and the rest stays as invisible text.
            at = _run(_judged(repeated[p]), [_dense(w) for w in hidden])
            entry['invisible'] = _collect_words(hidden[:at] + hidden[at + len(_judged(repeated[p])):])[:20]
            solved = suggested and p in suggested and _dense(repeated[p]) not in _dense(_markdown_plain(suggested[p]))
            entry['repeated_line_solved' if solved else 'repeated_line'] = repeated[p]
        if entry.get('scanning'):
            # An OCR text layer is not a reliable answer key; the page must be seen as an image in any case.
            entry['lost'], entry['word_errors'], entry['addresses'] = [], [], []
            entry.pop('solved_words', None)
            entry.pop('repeated_line', None)
            entry.pop('repeated_line_solved', None)
        pages[str(p)] = entry
    _drop_running_heads(pages)
    if reviews:
        for p, entry in pages.items():
            review = reviews.get(p) or {}
            reading = (bundle / f'docling-pages/{int(p):03d}-reading.txt').read_text(encoding='utf-8')
            entry['undecided'] = undecided(entry['lost'], apply_changes(reading, review.get('changes') or []), review)
    order = reading_order({p: (layer[p] if layer[p].strip() else shown[p]) for p in layer})
    return dict(program=term('page-comparison'), version=VERSION, source_sha256=native.get('source_sha256'),
                pdf_checked=bool(pdf), pages=pages, reading_order=order)


def _without_invisible(stumps, hidden):
    """Invisible text is not lost by Docling; it is reported separately."""
    gone = {_dense(w) for h in hidden for w in h.split()}
    out = []
    for stump in stumps:
        words = stump.split()
        rest = [w for w in words if _dense(w) not in gone]
        if len(rest) < len(words):
            # Short leftovers next to the invisible text ("PM 22" after "4:21") belong to it.
            short = lambda w: len(_dense(w)) <= 2 or _dense(w).isdigit()
            while rest and short(rest[-1]):
                rest.pop()
            while rest and short(rest[0]):
                rest.pop(0)
        if len(rest) >= MIN_WORDS or sum(len(_dense(w)) for w in rest) >= MIN_LETTERS:
            out.append(' '.join(rest))
    return out


def _drop_running_heads(pages):
    """Remove fragments that recur on at least three pages when digits are ignored (headers like "JXMPL 12,7 558")."""
    def key(stump):  # without digits and words of at most two characters ("PM", page numbers)
        return ''.join(re.sub(r'\d', '', _dense(w)) for w in stump.split() if len(re.sub(r'\d', '', _dense(w))) > 2)
    seen = {}
    for p, entry in pages.items():
        for stump in set(entry['lost']):
            seen.setdefault(key(stump), set()).add(p)
    for entry in pages.values():
        entry['lost'] = [x for x in entry['lost'] if len(seen[key(x)]) < 3]


def undecided(stumps, text, review):
    """Lost fragments that are not settled: neither inserted in the corrected text nor mentioned in preserved
    metadata, an observation or an open item. A long fragment is mentioned when its first three words are there, also
    when a short word the text holds, such as an inserted footnote mark, stands in front of or after it."""
    pool_text = _dense(text)
    text_words = {_dense(w) for w in re.findall(r'\S+', _fold(text))}
    notes = _dense('\n'.join(x for key in ('preserved_metadata', 'observations', 'issues')
                              for x in (review.get(key) or []) if isinstance(x, str)))
    # The text's words split at every sign, so a footnote mark put in after a word (»Bill[1]«) is its own word.
    marks = set(re.findall(r'[^\W_]+', _fold(text)))
    settled = lambda ws: _dense(' '.join(ws)) in pool_text or _dense(' '.join(ws[:3])) in notes
    open_ = []
    for stump in stumps:
        words = stump.rstrip(' …').split()
        if settled(words):
            continue
        # A short word at the edge of a fragment that the text does hold, such as the footnote mark »1« in front of a
        # removed print line, is not part of what was lost: the rest must still be inserted or mentioned by itself, and
        # must still be long enough to be a fragment.
        rest = list(words)
        while rest and len(_dense(rest[0])) <= 2 and _dense(rest[0]) in marks:
            rest.pop(0)
        while rest and len(_dense(rest[-1])) <= 2 and _dense(rest[-1]) in marks:
            rest.pop()
        if (len(rest) < len(words) and (len(rest) >= MIN_WORDS or sum(len(_dense(w)) for w in rest) >= MIN_LETTERS)
                and settled(rest)):
            continue
        # A rebuilt table or figure has the words in another order: all the words are in the text.
        long_words = [_dense(w) for w in words if len(_dense(w)) >= 3]
        if long_words and all(w in text_words or w in pool_text for w in long_words):
            continue
        open_.append(stump)
    return open_


def apply_changes(text, changes):
    for change in changes:
        before = change.get('before') if isinstance(change, dict) else None
        if isinstance(before, str) and before and text.count(before) == 1:
            text = text.replace(before, change.get('after', ''), 1)
    return text


def entries(entry):
    """The page's findings as specific items for the review file's issues."""
    out = []
    if entry.get('scanning'):
        out.append(NAMES.text('page_compare_issue_scan', reason=entry['scanning']))
    for stump in entry.get('lost', []):
        out.append(NAMES.text('page_compare_issue_lost', stump=stump))
    for item in entry.get('word_errors', []):
        out.append(NAMES.text('page_compare_issue_word', item=item))
    for address in entry.get('addresses', []):
        out.append(NAMES.text('page_compare_issue_address', address=address))
    if entry.get('repeated_line'):
        out.append(NAMES.text('page_compare_issue_repeated_line', line=entry['repeated_line']))
    if entry.get('invisible'):
        out.append(NAMES.text('page_compare_issue_invisible', words='; '.join(f'»{t}«' for t in entry['invisible'][:5])))
    return out


def image_reason(entry):
    """Why the page must be seen as an image according to the comparison, or None."""
    if entry.get('scanning'):
        return entry['scanning']
    if entry.get('lost'):
        return NAMES.text('page_compare_reason_lost')
    if entry.get('invisible') or entry.get('repeated_line') or entry.get('repeated_line_solved'):
        return NAMES.text('page_compare_reason_invisible')
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('bundle', type=Path)
    parser.add_argument('--pdf', type=Path)
    parser.add_argument('--text', type=Path, help='review file whose corrected text is compared')
    parser.add_argument('--only-findings', action='store_true', help='show only pages with findings')
    args = parser.parse_args()
    reviews = json.loads(args.text.read_text(encoding='utf-8')) if args.text else None
    report = compare(args.bundle, args.pdf, reviews)
    if args.only_findings:
        report['pages'] = {p: e for p, e in report['pages'].items() if any(e.get(k) for k in ('lost', 'word_errors', 'addresses', 'scanning', 'invisible', 'repeated_line'))}
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
