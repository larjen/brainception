"""Machine proposals for the page review of a Docling extraction (rules R1-R15).

The raw package and its hash are not touched. The program reads reviews-template.json, raw-pdf.json and
docling-pages/<page>-reading.txt and writes a NEW review file, where known, recurring errors are ordinary
changes (before, after, reason) and flags are specific items in issues.
The status stays not-rechecked: the agent approves or removes each proposal on the
page image before the page can be published. Each change is unique in the text it applies to,
so pdf_three_layers.apply_review accepts it unchanged.

  R1  HTML entities (&amp; &lt; &gt;) are proposed as the character.
  R2  Dashes and hyphens are restored from the PDF's text layer where the words are otherwise the same.
      Hyphens at line breaks are proposed only with evidence elsewhere in the text layer; otherwise they
      become an item. Straight quotation marks and apostrophes are accepted and not touched.
  R3  Numbered headings get their level from the numbering (1.1 -> ###, 1.1.1 -> ####).
  R5  Words split by a space are joined: broken ligatures (fi fl ff) when the document breaks them
      throughout, and other split words and drop caps with evidence in the text layer.
  R6  Reference lists without bullets in the PDF: list items become paragraphs; a footnote asterisk first
      on a line is escaped.
  R7  Web addresses: link wrappings are removed, \\_ becomes _, and spaces in addresses are removed following
      the text layer.
  R8  Character codes from undecoded formulas (ð Þ ¼ þ) are written as the character when the page has both ð and Þ.
  R9  (not in text Docling OCR'ed from an image) A paragraph beginning with a lowercase letter after a paragraph
      without closing punctuation is joined with the previous one.
  R10 Heading level by font: with --pdf, font size and weight are read from the PDF's text layer
      (pypdfium2), and unnumbered headings get an item with the proposed level. No change;
      the agent decides the level on the page image.
  R11 Figure and table titles that Docling put in the header but that stand right above an image or
      a table are proposed inserted into the text before the image or table.
  R12 A soft hyphen (U+00AD) followed by a space, left from a line break, is removed and the word joined when the
      joined word stands unbroken elsewhere in the text layer; the rest stay with R4's item.
  R13 A table row whose cells all hold the same text is a group heading Docling copied into every cell: cells 2..n are
      proposed emptied. With Docling's page JSON the row must be a cell spanning the columns.
  R14 With --pdf: the last line of the page's text layer, when it is invisible and verbatim the next page's first line
      (Chrome printouts repeat it at the page break), is proposed removed from the page's text.
  R15 A short paragraph that stands at the top of at least three pages before the first body paragraph (a logo, a
      running header) is proposed removed and is added to the page's preserved metadata; R9 never joins it with the
      body text. The document's first page is left alone: there it may be the title.
  LIG Ligature characters (ﬁ ﬂ ...) are written as the letters; only on the text layer route, which prepare_sources.py
      --text-layer puts into the template.
  STAMP An e-mail address repeated on at least half the pages (a buyer's or recipient's stamp) becomes one item on the
      first of those pages, without the address: stop and ask the owner before the file is committed.
  R4  Flags without a change: empty image markers, control characters, loose accents, dotless ı,
      undecoded formulas, speaker labels at the end of a paragraph, paragraphs beginning with a lowercase letter,
      repeated paragraphs, missing opening quotation marks, ^ and two dollar signs on one line.

Then page_compare.py runs: scans, text Docling lost, joined and split words,
differing web addresses and DOIs and invisible text become items in issues, and the page gets image_needed
when it must be seen as an image. Joined and split words are looked for in the text after the proposals, so a word a
proposal already restores is listed in postprocessing.page_compare.solved_by_suggestions instead of as an item. A browser printout in the wrong page order becomes an item on page 1.

  python3 00-System/scripts/pdf_postprocess.py <raw package> --out <new-review-file.json> --pdf <original.pdf> [--pages 1,2]

Standard library only, apart from R10 and the page comparison with --pdf, which need pypdfium2 (the
docling role in local_env.py).
"""
import argparse
import difflib
import json
import re
import unicodedata
from pathlib import Path
from text_check import digest
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # sentences written into page reviews, in the content language

VERSION = 7  # raised when the rules change, so reviews from an earlier rule set can be told apart
SOFT = set('-‐‑‒–—―−\'"`´‘’‚“”„«»')
QUOTES = set('\'"`´‘’‚“”„«»')
TARGET = set('–—―‒−-')  # quotation marks are not restored
MD = set('#*|_`>[]\\')
LIGATURE_MAP = {chr(c): unicodedata.normalize('NFKC', chr(c)) for c in range(0xFB00, 0xFB07)}
DASHNAME = {'—': NAMES.text('pdf_postprocess_dash_em'), '–': NAMES.text('pdf_postprocess_dash_en'),
            '―': NAMES.text('pdf_postprocess_dash_bar'), '‒': NAMES.text('pdf_postprocess_dash_figure')}
HYPHEN = NAMES.text('pdf_postprocess_hyphen')


def _reason(rule, text):
    return NAMES.text('pdf_postprocess_reason', version=VERSION, rule=rule, text=text)


def _unique_span(text, start, end):
    """Widen [start,end) line by line until the excerpt occurs exactly once."""
    while True:
        snippet = text[start:end]
        if snippet and text.count(snippet) == 1:
            return start, end
        if start == 0 and end == len(text):
            return None
        if end < len(text):
            nxt = text.find('\n', end + 1)
            end = len(text) if nxt < 0 else nxt
        if start > 0 and text.count(text[start:end]) != 1:
            prv = text.rfind('\n', 0, start - 1)
            start = 0 if prv < 0 else prv + 1


def _emit(text, edits, rule, why):
    """edits: list of (start, end, new) on text without overlap. Grouped per line into changes."""
    changes = []
    lines = {}
    for s, e, new in sorted(edits):
        ls = text.rfind('\n', 0, s) + 1
        le = text.find('\n', e)
        le = len(text) if le < 0 else le
        lines.setdefault((ls, le), []).append((s, e, new))
    # changes are generated from the start against the running text, so each is unique when applied
    current = text
    shift = 0
    for (ls, le), group in sorted(lines.items()):
        line = text[ls:le]
        newline = line
        for s, e, new in sorted(group, reverse=True):
            newline = newline[:s - ls] + new + newline[e - ls:]
        if newline == line:
            continue
        a, b = ls + shift, le + shift
        span = _unique_span(current, a, b)
        if span is None:
            continue
        ua, ub = span
        before = current[ua:ub]
        after = current[ua:a] + newline + current[b:ub]
        changes.append(dict(before=before, after=after, reason=_reason(rule, why(group, line)), rule=rule))
        current = current[:ua] + after + current[ub:]
        shift += len(newline) - len(line)
    return current, changes


# R1 ---------------------------------------------------------------------------------------
ENT = {'&amp;': '&', '&lt;': '<', '&gt;': '>'}


def r1(text):
    edits = [(m.start(), m.end(), ENT[m.group()]) for m in re.finditer('&amp;|&lt;|&gt;', text)]
    return _emit(text, edits, 'R1', lambda g, l: NAMES.text('pdf_postprocess_r1', count=len(g), chars=" ".join(sorted({n for s, e, n in g}))))


# R2 ---------------------------------------------------------------------------------------
def _skeleton(s):
    idx = [i for i, c in enumerate(s) if not (c.isspace() or c in SOFT or c in MD or c == '­')]
    return ''.join(s[i] for i in idx), idx


def _layer_norm(s):
    return ''.join(LIGATURE_MAP.get(c, c) for c in s)


def _rebuild(gd, gl, left, right):
    """New text for a gap in the Docling text from the same gap in the text layer, or None.
    Quotation marks and apostrophes are kept as Docling wrote them."""
    gl = gl.replace('\u00ad', '')
    if any(c in MD for c in gd) or '\n' in gd:
        return None
    qd = [c for c in gd if c in QUOTES]
    ql = [c for c in gl if c in QUOTES]
    if len(qd) != len(ql):
        return None
    sd = ''.join(c for c in gd if c in SOFT and c not in QUOTES)
    sl = ''.join(c for c in gl if c in SOFT and c not in QUOTES)
    if not sl or sd == sl:
        return None
    if not set(sl) <= TARGET or not set(sd) <= set('- '):
        return None
    if '−' in sl:  # minus sign: en dash between numbers (page range), otherwise untouched
        if not (left.isdigit() and right.isdigit()) or sl != '−':
            return None
        sl = '–'
        gl = gl.replace('−', '–')
    if '-' in sl and re.search(r'-\s*\n', gl):
        return term('HYPHEN')
    if len(sd) == len(sl) and sd:
        out, k = [], 0
        for c in gd:
            if c in SOFT and c not in QUOTES:
                out.append(sl[k]); k += 1
            else:
                out.append(c)
        return ''.join(out)
    if not sd:
        new = re.sub(r'\s*\n\s*', '', gl) if not gd.strip() and ' ' not in gd else gl
        new = re.sub(r'\s+', ' ', new)
        it = iter(qd)  # Docling's own quotation marks are put back in the text layer's places
        return ''.join(next(it) if c in QUOTES else c for c in new)
    if sd in gd:
        return gd.replace(sd, sl, 1)
    return None


_WORDLIST = None


def _wordlist():
    """The system's English word list, if it exists (macOS and Linux); otherwise empty."""
    global _WORDLIST
    if _WORDLIST is None:
        try:
            _WORDLIST = {w.strip().lower() for w in open('/usr/share/dict/words', encoding='utf-8', errors='ignore')}
        except OSError:
            _WORDLIST = set()
    return _WORDLIST


def _english(words):
    """Is the document English? At least 60 % of the text layer's words are in the system word list."""
    word_ = [w for w in words if len(w) >= 3 and w.isalpha()]
    return bool(word_) and sum(w in _wordlist() for w in word_) >= 0.6 * len(word_)


def _in_wordlist(w):
    w = w.lower()
    stem_list = {w} | {w[:-len(e)] + r for e, r in (('s', ''), ('es', ''), ('ies', 'y'), ('ed', ''), ('ed', 'e'),
                                                   ('ing', ''), ('ing', 'e'), ('er', ''), ('ly', '')) if w.endswith(e)}
    return any(len(s) >= 3 and s in _wordlist() for s in stem_list)


def _word(part, words, english=False):
    """Is the part at a hyphenation a word on its own? The text layer's vocabulary, the system word list or an
    abbreviation in capitals ("AI"). The parts of a compound ("long-term", "well-known") often
    stand only at the line break, so the text layer alone is no evidence."""
    if len(part) >= 2 and part.isupper():
        return True
    w = part.lower()
    if len(w) < 3:
        return False
    return w in words or (english and _in_wordlist(w))  # the word list has base forms: makers -> maker


def r2(text, layer, doc=None):
    if not layer or len(layer.strip()) < 50:
        return text, [], []
    layer = _layer_norm(layer)
    sk_d, id_d = _skeleton(text)
    sk_l, id_l = _skeleton(layer)
    sm = difflib.SequenceMatcher(None, sk_d, sk_l, autojunk=False)
    edits, issues, kinds = [], [], {}
    plain = re.sub(r'\s+', ' ', _layer_norm(doc or layer))
    unbroken = re.sub(r'\w+[-\u00ad]\s*\n\s*\w+', ' ', _layer_norm(doc or layer))
    words = set(re.findall(r'\w+', unbroken.lower()))
    english = _english(words)
    for a, b, size in sm.get_matching_blocks():
        if size < 12:
            continue
        for k in range(4, size - 4):
            d0, d1 = id_d[a + k - 1], id_d[a + k]
            l0, l1 = id_l[b + k - 1], id_l[b + k]
            if d1 == d0 + 1 and l1 == l0 + 1:
                continue
            gd, gl = text[d0 + 1:d1], layer[l0 + 1:l1]
            new = _rebuild(gd, gl, text[d0], text[d1])
            if new is None or new == gd:
                continue
            if new == term('HYPHEN'):
                ws = re.search(r'(\w+)$', text[:d0 + 1]); we = re.match(r'\w+', text[d1:])
                if not ws or not we or gd:
                    continue
                left, right = ws.group(1), we.group(0)
                hyph, joined = f'{left}-{right}', left + right
                if re.search(r'(?<![\w-])' + re.escape(hyph) + r'(?![\w-])', plain):
                    edits.append((d0 + 1, d1, '-')); kinds['hyphen'] = kinds.get('hyphen', 0) + 1
                elif re.search(r'(?<![\w-])' + re.escape(joined) + r'(?![\w-])', plain):
                    continue
                elif right[:1].isupper() or (_word(left, words, english) and _word(right, words, english)
                                             and not (english and _in_wordlist(joined))):
                    # a joined word in the word list ("prepared") is an ordinary hyphenation, not a compound
                    issues.append(NAMES.text('pdf_postprocess_r2_issue', joined=joined, hyphenated=hyph))
                continue
            edits.append((d0 + 1, d1, new))
            for c in set(new) - set(gd):
                key = DASHNAME.get(c, HYPHEN)
                kinds[key] = kinds.get(key, 0) + 1

    # Word pairs the alignment did not reach because Docling read the text in another order (for example a
    # sidebar in three columns): "word-word" in Docling's text, where the text layer on the same page only has
    # "word—word" or "word – word".
    touched_edits = [(s, e) for s, e, _ in edits]
    for m in re.finditer(r'(?<![\w-])(\w+)-(\w+)(?![\w-])', text):
        a, b = m.end(1), m.start(2)
        if any(s == a or (s < b and a < e) for s, e in touched_edits):
            continue
        left, right = m.group(1), m.group(2)
        if re.search(r'(?<![\w-])' + re.escape(left) + r'-' + re.escape(right) + r'(?![\w-])', layer):
            continue
        hits = {re.sub(r'\s+', ' ', x) for x in re.findall(r'(?<![\w-])' + re.escape(left) + r'(\s*[—–―‒]\s*)'
                                                           + re.escape(right) + r'(?![\w-])', layer)}
        if len(hits) == 1:
            sep = hits.pop()
            dash = sep.strip()
            # spaces on both sides are typeset; a space on only one side is a line break in the text layer
            sep = f' {dash} ' if sep == f' {dash} ' else dash
            edits.append((a, b, sep))
            touched_edits.append((a, b))

    def why(group, line):
        found = {}
        for s, e, new in group:
            for c in set(new):
                if c in TARGET:
                    key = DASHNAME.get(c, HYPHEN)
                    found[key] = found.get(key, 0) + 1
        what = ', '.join(f'{n} {k}' for k, n in sorted(found.items()))
        return NAMES.text('pdf_postprocess_r2', what=what)
    new_text, changes = _emit(text, edits, 'R2', why)
    return new_text, changes, list(dict.fromkeys(issues))


# R3 ---------------------------------------------------------------------------------------
HEAD = re.compile(r'^(#{1,6}) ((\d+)(\.\d+)+)\.?(?= \S)', re.M)


def r3(text):
    edits = []
    for m in HEAD.finditer(text):
        level = 1 + m.group(2).count('.') + 1
        level = min(level, 6)
        if level != len(m.group(1)):
            edits.append((m.start(1), m.end(1), '#' * level))
    return _emit(text, edits, 'R3', lambda g, l: NAMES.text('pdf_postprocess_r3', level=len(g[0][2])))



# R5 ------------------------------------------------------------------------------------------
WORD = r"[^\W\d_]+"
STOP = set('''a an and are as at be by day down for from in into is it may of on or out over so that the
then this to up us way we where with i og en et er at af for fra med på til som de den det der men har kan
ikke om så var vi jeg du han hun sig ud op ind'''.split())


def _word_evidence(doc):
    """Word counts and word pairs from the text layer, without hyphenations at line breaks."""
    import collections
    flat = re.sub(r'\w+[-­]\s*\n\s*\w+', ' ', _layer_norm(doc or ''))
    low = flat.lower()
    toks = re.findall(WORD, low)
    split = len(re.findall(r'(?:fi|fl|ff) [a-zæøå]', low))
    inside = len(re.findall(r'[a-zæøå](?:fi|fl|ff)[a-zæøå]', low))
    broken = split >= 5 and split > inside  # the text layer breaks the ligatures throughout
    return collections.Counter(toks), collections.Counter(zip(toks, toks[1:])), broken


def r5(text, doc=None, evidence=None):
    """Words split by a space (ligatures, PDF letter spacing, drop cap) are joined when the joined word
    is elsewhere in the text layer and at least one of the parts otherwise never stands alone."""
    if not doc:
        return text, []
    uni, bi, broken = evidence or _word_evidence(doc)
    edits = []
    for m in re.finditer(r'(?<![\w-])(' + WORD + r') (?=(' + WORD + r')(?![\w-]))', text):
        x, y = m.group(1), m.group(2)
        if not y[:1].islower():
            continue
        joined = (x + y).lower()
        xl0 = x.lower()
        if broken and re.search('(fi|fl|ff|ffi|ffl)$', xl0) and y.lower() not in STOP:
            edits.append((m.end(1), m.start(2), '')); continue
        if len(joined) < 5 or not uni[joined]:
            continue
        xl, yl = x.lower(), y.lower()
        pair = bi[(xl, yl)]
        alone_x = uni[xl] - pair
        alone_y = uni[yl] - pair
        dropcap = len(x) == 1 and x.isupper() and (m.start() == 0 or text[m.start() - 1] == '\n')
        if dropcap and uni[joined] >= 2:
            edits.append((m.end(1), m.start(2), '')); continue
        if pair > 1 or xl in STOP or yl in STOP or uni[joined] < 2:
            continue  # a recurring word pair, or a common word, is a real word pair
        if (alone_x <= 0 and len(x) <= 6) or (alone_y <= 0 and len(y) <= 6) or re.search('(fi|fl|ff|ffi|ffl)$', xl):
            edits.append((m.end(1), m.start(2), ''))
    lig = lambda g, l: NAMES.text('pdf_postprocess_r5', count=len(g))
    return _emit(text, edits, 'R5', lig)


def ligatures(text):
    """Typographic ligature characters (U+FB00–FB06: ﬁ ﬂ ﬀ ﬃ ﬄ ﬅ ﬆ) written as ordinary letters, so the words can
    be searched and quotes bound. Used on the text layer route, where post-processing otherwise does not run."""
    edits = [(m.start(), m.end(), LIGATURE_MAP[m.group()]) for m in re.finditer('[' + ''.join(LIGATURE_MAP) + ']', text)]
    return _emit(text, edits, 'LIG', lambda g, l: NAMES.text(
        'pdf_postprocess_lig', count=len(g), pairs=" ".join(sorted({text[s:e] + "→" + n for s, e, n in g}))))


# R6 ------------------------------------------------------------------------------------------
REF = re.compile(r'^- (?:[A-ZÆØÅÀ-Þ][^\s,]*,|[A-ZÆØÅ][\w\'’-]+ [A-Z]\.|———|---|―|[A-ZÆØÅ][\w-]+ (?:and|og|&) '
                 r'|(?:[A-Z]\.\s?){1,3}(?:[a-z]+ )?[A-ZÆØÅ][\w\'’-]+(?:,| and )'  # initials first: "L. A. Northam,", "M. van Testen,"
                 r'|[A-ZÆØÅ][\w-]+(?: [A-ZÆØÅ][\w-]+){0,2}\. )')  # organisation as author: "Example Institute."
NUM = re.compile(r'^(\d{1,3})\. ')  # Docling numbers a reference it split at a line break
YEAR = re.compile(r'\b(1[89]|20)\d\d[a-z]?\b')
BULLETS = set('•●▪◦■□➢►')


def r6(text, layer=None):
    """Reference lists without bullets in the PDF: list items become paragraphs; a footnote asterisk
    first on a line is escaped so it does not show as a list item."""
    edits = []
    if not (layer and BULLETS & set(layer)):
        lines = text.split('\n')
        pos, starts = 0, []
        for line in lines:
            starts.append(pos); pos += len(line) + 1
        i = 0

        def item(line):
            return line.startswith('- ') or bool(NUM.match(line))

        flat_value = re.sub(r'\s+', ' ', layer or '')

        def body_of(line):
            if line.startswith('- '):
                return line[2:]
            m = NUM.match(line)
            first = re.match(r'\S+', line[m.end():])
            # a number that also stands before the text in the text layer is the reference list's own and is kept
            if first and re.search(r'(?<!\d)' + m.group(1) + r'\.? ?' + re.escape(first.group(0)), flat_value):
                return line
            return line[m.end():]
        while i < len(lines):
            if item(lines[i]):
                j = i
                while j < len(lines) and item(lines[j]):
                    j += 1
                block = lines[i:j]
                # the year can be in the fragment Docling split from the reference ("2. [Annual Meeting, 2024")
                refs = [l for n, l in enumerate(block) if (REF.match(l) or REF.match('- ' + body_of(l)))
                        and (YEAR.search(l) or (n + 1 < len(block) and NUM.match(block[n + 1]) and YEAR.search(block[n + 1])))]
                if len(block) >= 2 and len(refs) >= 0.7 * len(block) and any(l.startswith('- ') for l in block):
                    for k in range(i, j):
                        a = starts[k]
                        body = body_of(lines[k])
                        if body.startswith('---') and layer and '———' in layer:
                            body = re.sub(r'(?<![\w-])---(?![\w-])', '———', body)
                        body = body.replace('https: //', 'https://').replace('http: //', 'http://')
                        # a numbered fragment that does not begin like a reference is the rest of the previous one
                        continued = (k > i and NUM.match(lines[k]) and not REF.match('- ' + body)
                                   and (body[:1].islower() or body[:1] in '[(' or not YEAR.search(body[:60])))
                        if continued:  # merge the fragment with the previous reference in one change
                            s, _, prev = edits.pop()
                            edits.append((s, a + len(lines[k]), prev + ' ' + body))
                        else:
                            edits.append((a, a + len(lines[k]), body if k == i else '\n' + body))
                i = j
            else:
                i += 1
    for m in re.finditer(r'(?m)^\* ', text):
        edits.append((m.start(), m.start() + 1, '\\*'))
    return _emit(text, edits, 'R6', lambda g, l: (
        NAMES.text('pdf_postprocess_r6_footnote') if g[0][2] == '\\*' else
        NAMES.text('pdf_postprocess_r6_references')))


# R7 ------------------------------------------------------------------------------------------
def r7(text, layer=None):
    """Web addresses: Markdown links become visible text, \\_ in addresses becomes _,
    and a space after / in an address is removed when the text layer has the address in one piece."""
    edits = []
    for m in re.finditer(r'\[([^\]\n]+)\]\(((?:https?://|www\.)[^)\s]*)\)', text):
        edits.append((m.start(), m.end(), m.group(1)))
    taken = [(a, b) for a, b, _ in edits]
    free = lambda a, b: all(b <= x or a >= y for x, y in taken)
    for m in re.finditer(r'(?:https?://|www\.)\S+', text):
        for e in re.finditer(r'\\_', m.group(0)):
            a = m.start() + e.start()
            if free(a, a + 2):
                edits.append((a, a + 2, '_'))
    flat = re.sub(r'\s+', '', layer or '')
    for m in re.finditer(r'((?:https?://|www\.)\S*/) (\S+)', text):
        if flat and (m.group(1) + m.group(2)) in flat and free(m.end(1), m.start(2)):
            edits.append((m.end(1), m.start(2), ''))
    return _emit(text, edits, 'R7', lambda g, l: NAMES.text('pdf_postprocess_r7', count=len(g)))


# R8 ------------------------------------------------------------------------------------------
CODES = {'ð': '(', 'Þ': ')', '¼': '=', 'þ': '+'}


def r8(text):
    """Known character codes from undecoded formulas (ð Þ ¼ þ) when the page has both ð and Þ.
    Docling's double apostrophe '' is a quotation mark and is accepted like other straight marks."""
    edits = []
    if 'ð' in text and 'Þ' in text:
        edits += [(m.start(), m.end(), CODES[m.group()]) for m in re.finditer('[ðÞ¼þ]', text)]
    return _emit(text, edits, 'R8', lambda g, l: NAMES.text('pdf_postprocess_r8', count=len(g)))


# R9 ------------------------------------------------------------------------------------------
def captions(page_part):
    """Text Docling OCR'ed inside an image (text items whose parent is an image or a group in one)."""
    if not page_part:
        return set()
    def parent_of(item):
        return (item.get('parent') or {}).get('$ref', '')
    groups = page_part.get('groups') or []
    in_image = set()
    for gi, g in enumerate(groups):  # groups can be inside images
        ref = parent_of(g)
        while ref.startswith('#/groups/'):
            ref = parent_of(groups[int(ref.rsplit('/', 1)[1])]) if ref.rsplit('/', 1)[1].isdigit() else ''
        if ref.startswith('#/pictures/'):
            in_image.add('#/groups/%d' % gi)
    return {re.sub(r'\s+', ' ', t.get('text', '')).strip() for t in page_part.get('texts') or []
            if parent_of(t).startswith('#/pictures/') or parent_of(t) in in_image} - {''}


def r9(text, page_part=None, headers=()):
    """A paragraph beginning with a lowercase letter after a paragraph without closing punctuation
    was split at a column or page break and is joined with the previous one. Text Docling
    OCR'ed from an image, for example a screenshot of a conversation, is not joined."""
    edits = []
    ocr = captions(page_part)
    for m in re.finditer(r'([^\n])\n\n(?=[a-zæøå])', text):
        start = text.rfind('\n', 0, m.start()) + 1
        prev = text[start:m.end(1)]
        if not re.search(r'[\wæøå,;\-–—)]$', prev) or re.match(r'(#|- |\||<!--|\d+\. )', prev):
            continue
        end_at = text.find('\n', m.end())
        nxt = text[m.end():len(text) if end_at < 0 else end_at]
        if ocr and any(re.sub(r'\s+', ' ', x).strip() in ocr for x in (prev, nxt)):
            continue
        if prev.strip() in headers:
            continue  # a repeated page header is not the start of the paragraph that follows it
        edits.append((m.end(1), m.end(), ' '))
    return _emit(text, edits, 'R9', lambda g, l: NAMES.text('pdf_postprocess_r9'))


# R12 -----------------------------------------------------------------------------------------
def r12(text, doc=None, evidence=None):
    """A soft hyphen followed by a space is what Docling keeps of a hyphenation at a line break (»gennem\u00ad ført«).
    The word is joined when the joined word stands unbroken elsewhere in the text layer and the hyphenated form does
    not; a soft hyphen can also code a word's own hyphen, so without that evidence nothing is proposed."""
    if not doc or '\u00ad' not in text:
        return text, []
    uni = (evidence or _word_evidence(doc))[0]
    plain = re.sub(r'\s+', ' ', _layer_norm(doc)).lower()
    edits = []
    for m in re.finditer(WORD + r'(?:\u00ad[ \t]+' + WORD + r')+', text):
        parts = re.split(r'\u00ad[ \t]+', m.group(0))
        if not uni[''.join(parts).lower()]:
            continue
        if re.search(r'(?<![\w-])' + re.escape('-'.join(parts).lower()) + r'(?![\w-])', plain):
            continue  # the text layer also writes the word with a hyphen inside a line: not decided here
        edits += [(m.start() + g.start(), m.start() + g.end(), '') for g in re.finditer(r'\u00ad[ \t]+', m.group(0))]
    return _emit(text, edits, 'R12', lambda g, l: NAMES.text('pdf_postprocess_r12', count=len(g)))


# R13 -----------------------------------------------------------------------------------------
def _spanning_cells(page_part):
    """Texts of table cells that span at least three columns in Docling's page JSON, or None without table data."""
    tables = (page_part or {}).get('tables') or []
    if not tables:
        return None
    return {re.sub(r'\s+', ' ', c.get('text') or '').strip() for t in tables
            for c in (t.get('data') or {}).get('table_cells') or [] if c.get('col_span', 1) >= 3} - {''}


def r13(text, page_part=None):
    """A table row where every cell holds the same text is a group heading that spans the table; Docling fills the
    text into each cell. Cells 2..n are proposed emptied, with the cell widths kept. With Docling's page JSON the text
    must be a cell that spans the columns there; a row of equal numbers or a row with two cells is left alone."""
    spans = _spanning_cells(page_part)
    edits, pos = [], 0
    for line in text.split('\n'):
        start, pos = pos, pos + len(line) + 1
        if not line.startswith('|') or not line.rstrip().endswith('|') or '\\|' in line:
            continue
        cells = line.rstrip()[1:-1].split('|')
        value = cells[0].strip()
        if len(cells) < 3 or not value or any(c.strip() != value for c in cells) or not any(ch.isalpha() for ch in value):
            continue
        if spans is not None and re.sub(r'\s+', ' ', value) not in spans:
            continue
        new = '|' + cells[0] + '|' + '|'.join(' ' * len(c) for c in cells[1:]) + '|'
        edits.append((start, start + len(line.rstrip()), new))
    return _emit(text, edits, 'R13', lambda g, l: NAMES.text('pdf_postprocess_r13'))


# R14 -----------------------------------------------------------------------------------------
def r14(text, line=None):
    """The invisible copy of the next page's first line that ends the page's text layer (page_compare.repeated_lines)
    is removed from the page's text when it stands there exactly once, as a paragraph of its own or as the end of
    the last paragraph."""
    if not line or text.count(line) != 1:
        return text, []
    at = text.index(line)
    if text[at + len(line):].strip():
        return text, []  # not the end of the page's text: Docling moved it, and the agent settles it on the page
    start = at
    while start and text[start - 1] in ' \t\n':
        start -= 1
    if start and at and text[at - 1] not in ' \t\n':
        return text, []  # the line begins inside a word
    return _emit(text, [(start, at + len(line), '')], 'R14', lambda g, l: NAMES.text('pdf_postprocess_r14', line=line[:80]))


# R15 -----------------------------------------------------------------------------------------
IMAGE = '<!-- image -->'


def _blocks(text):
    return [b.strip() for b in re.split(r'\n\s*\n', text) if b.strip()]


def page_headers(texts):
    """{page: [header paragraphs]} for short paragraphs that stand at the top of at least three pages before the first
    body paragraph, for example a logo text Docling read as body text. Image markers between them are passed over.
    texts: {page: Docling's text}. A paragraph of more than 60 characters, a table row or a list item is body text."""
    def candidate(block):
        return len(block) <= 60 and '\n' not in block and not re.match(r'(\||- |\d+\. |<!--)', block)
    found = set()
    while True:
        count = {}
        for text in texts.values():
            for block in _blocks(text):
                if block == IMAGE or block in found:
                    continue
                if candidate(block):
                    count[block] = count.get(block, 0) + 1
                break
        new = {b for b, n in count.items() if n >= 3}
        if not new:
            break
        found |= new
    out = {}
    for page, text in texts.items():
        top = []
        for block in _blocks(text):
            if block == IMAGE:
                continue
            if block not in found:
                break
            top.append(block)
        if top:
            out[page] = top
    return out


def r15(text, headers=()):
    """The page's repeated header paragraphs (page_headers) are removed from the top of the text, one change each."""
    changes = []
    for header in headers:
        m = re.match(r'(?:\s|' + re.escape(IMAGE) + r')*?(' + re.escape(header) + r'[ \t]*(?:\n\s*|\Z))', text)
        if not m or not text[m.end():].strip():
            continue  # not at the top any more, or nothing else on the page
        text, ch = _emit(text, [(m.start(1), m.end(1), '')], 'R15', lambda g, l: NAMES.text('pdf_postprocess_r15', header=header))
        changes += ch
    return text, changes


# R4 ---------------------------------------------------------------------------------------
ACCENT = {'¨': '̈', '´': '́', '`': '̀', 'ˆ': '̂', '˜': '̃', '¸': '̧', 'ˇ': '̌'}
# Characters OCR mistakes for each other: (read, meant). A word in the page text that the text layer does not have, and
# that becomes a word of the text layer when one such character is put back, is named in an item.
CONFUSABLE = (('l', 'I'), ('I', 'l'), ('1', 'l'), ('l', '1'), ('1', 'I'), ('I', '1'), ('0', 'O'), ('O', '0'))
TOKEN = re.compile(r'[^\W_]+')


def confusable_words(text, doc):
    """[(word in the page text, the text layer's word, count)] for words that stand nowhere in the text layer but differ
    from a word it has at least twice only by characters OCR confuses (»Al« for »AI«). Case counts; pure numbers are
    left alone."""
    import collections
    known = collections.Counter(TOKEN.findall(_layer_norm(doc or '')))
    if not known:
        return []
    found = {}
    for word in TOKEN.findall(re.sub(r'&\w+;', ' ', text)):  # an entity such as &lt; is not a word
        if word in known or len(word) < 2 or word.isdigit():
            continue
        if word not in found:
            guesses = []
            for read, meant in CONFUSABLE:
                if read not in word:
                    continue
                guesses.append(word.replace(read, meant))  # every such character, and each one alone
                guesses += [word[:i] + meant + word[i + 1:] for i, c in enumerate(word) if c == read]
            # a word the text layer has only once may be its own slip (»crucia1«), so it is no evidence
            hit = next((g for g in guesses if known[g] >= 2 and not g.isdigit()), None)
            found[word] = [hit, 0]
        found[word][1] += 1
    return [(w, hit, n) for w, (hit, n) in found.items() if hit]


def r4(text, layer=None, doc=None):
    issues = []
    for word, meant, n in confusable_words(text, doc or layer)[:5]:
        issues.append(NAMES.text('pdf_postprocess_r4_confusable', word=word, meant=meant, count=n))
    if layer is not None:
        # A loose character as its own paragraph that does not stand alone in the text layer is OCR of a photo or graphic.
        tokens = set(re.findall(r'\S+', _layer_norm(layer)))
        for m in re.finditer(r'(?:^|\n\n)([^\s#|<>-]{1,2})(?=\n\n|\n?$)', text):
            if m.group(1) not in tokens and not m.group(1).isdigit():
                issues.append(NAMES.text('pdf_postprocess_r4_loose_char', char=m.group(1)))
    n = text.count('<!-- image -->')
    if n:
        issues.append(NAMES.text('pdf_postprocess_r4_image_markers', count=n))
    ctl = sorted({f'U+{ord(c):04X}' for c in text if (ord(c) < 32 and c not in '\n\t') or c == '­'})
    if ctl:
        issues.append(NAMES.text('pdf_postprocess_r4_control', codes=", ".join(ctl)))
    for m in re.finditer(r'\w*[¨´`ˆ˜¸ˇ]\w*', text):
        word = m.group(0)
        if re.search(r'\w[´`](s|t|re|ve|ll|d|m)$', word) or word[:1] in '´`':
            continue  # used as an apostrophe (it´s, don`t)
        guess = re.sub(r'(\w)¸', lambda x: unicodedata.normalize('NFC', x.group(1) + ACCENT['¸']), word)
        guess = re.sub(r'([¨´`ˆ˜ˇ])(\w)', lambda x: unicodedata.normalize('NFC', x.group(2) + ACCENT[x.group(1)]), guess)
        if guess != word and len(word) > 1 and not any(unicodedata.combining(c) for c in guess):
            issues.append(NAMES.text('pdf_postprocess_r4_accent', word=word, guess=guess))
    # A soft hyphen inside a word, with no space after it, may be the word's own hyphen (»pro-inflammatory«) or a stray
    # one (»employ-ees«); the PDF codes both the same, so the item counts them and never proposes a removal.
    inside = re.findall(r'\w+(?:\u00ad\w+)+', text)
    if inside:
        issues.append(NAMES.text('pdf_postprocess_r4_soft_hyphen_in_word', count=sum(w.count('\u00ad') for w in inside),
                                 examples=', '.join(w.replace('\u00ad', '|') for w in list(dict.fromkeys(inside))[:4])))
    if 'ı' in text:
        issues.append(NAMES.text('pdf_postprocess_r4_dotless_i', count=text.count("ı")))
    codes = sorted({c for c in text if c in 'ðÞþ¼�'})
    if codes or 'formula-not-decoded' in text:
        issues.append(NAMES.text('pdf_postprocess_r4_formula', codes=', '.join(codes + (['formula-not-decoded'] if 'formula-not-decoded' in text else []))))
    for m in re.finditer(r'(?m)\b([A-ZÆØÅ]{3,}(?: [A-ZÆØÅ]{2,})?):\s*$', text):
        issues.append(NAMES.text('pdf_postprocess_r4_speaker', speaker=m.group(1)))
    low = re.findall(r'\n\n([a-zæøå][^\n]{0,40})', text)
    if low:
        issues.append(NAMES.text('pdf_postprocess_r4_lowercase', count=len(low), example=low[0][:30]))
    seen = {}
    for para in re.split(r'\n\s*\n', text):
        key = re.sub(r'[#*\s]+', ' ', para).strip().lower()
        if len(key) >= 40:
            seen[key] = seen.get(key, 0) + 1
    dup = [k for k, n in seen.items() if n > 1]
    if dup:
        issues.append(NAMES.text('pdf_postprocess_r4_duplicate', count=len(dup), example=dup[0][:40]))
    for line in text.split('\n'):
        opens = len(re.findall(r"(?:^|[\s(])['‘]\w", line))
        closes = len(re.findall(r"[^\Ws]['’](?=[\s,.;:)]|$)", line))
        if closes > opens:
            issues.append(NAMES.text('pdf_postprocess_r4_quote', line=line[:50]))
            break
    if re.search(r'(?<!\\)\^', text.replace('<sup>', '')):
        issues.append(NAMES.text('pdf_postprocess_r4_caret'))
    if re.search(r'(?<!\\)\$(?=\S)[^$\n]*?(?<=\S)(?<!\\)\$(?!\d)', text):
        issues.append(NAMES.text('pdf_postprocess_r4_dollars'))
    return list(dict.fromkeys(issues))


# R10 -----------------------------------------------------------------------------------------
# Font size and weight from the PDF's text layer with pypdfium2. FPDFText_GetFontSize gives
# the size before the text matrix, so the effective size is size × the matrix's scale. The weight is taken
# from the font (FPDFFont_GetWeight), then from the font name (".B", "Bold", "Semibold" ...) and from the
# fill+stroke render mode, which some PDFs use for fake bold.
BOLDNAME = re.compile(r'bold|black|heavy|semibold|demibold|demi\b|\.b$|\.bi$|-bd|bdit|-b$|,b$|-hv|medium(?=.*cond)', re.I)
ITALNAME = re.compile(r'italic|oblique|\.i$|\.bi$|-it$|-it\b|bdit|,i$', re.I)


def _fold(s):
    return ''.join(c.lower() for c in unicodedata.normalize('NFKC', s) if c.isalnum())


def pdf_fonts(pdf, pages=None):
    """Per page a list of (character, effective size, weight, italic, font family) from the PDF's text layer.
    The size is rounded to half points. Needs pypdfium2."""
    import ctypes
    import math
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    document = pdfium.PdfDocument(str(pdf))
    result = {}
    buf = ctypes.create_string_buffer(256)
    flags = ctypes.c_int()
    matrix = raw.FS_MATRIX()
    try:
        for number in range(1, len(document) + 1):
            if pages and number not in pages:
                continue
            page = document[number - 1]
            textpage = page.get_textpage()
            fonts, chars = {}, []
            try:
                for i in range(raw.FPDFText_CountChars(textpage.raw)):
                    code = raw.FPDFText_GetUnicode(textpage.raw, i)
                    ch = chr(code) if 0 < code < 0x110000 else ' '
                    if not ch.isalnum():
                        chars.append((ch, 0.0, 0, False, ''))
                        continue
                    raw.FPDFText_GetMatrix(textpage.raw, i, matrix)
                    size = raw.FPDFText_GetFontSize(textpage.raw, i) * math.sqrt(abs(matrix.a * matrix.d - matrix.b * matrix.c))
                    obj = raw.FPDFText_GetTextObject(textpage.raw, i)
                    key = ctypes.cast(obj, ctypes.c_void_p).value
                    if key not in fonts:
                        raw.FPDFText_GetFontInfo(textpage.raw, i, buf, 256, ctypes.byref(flags))
                        name = buf.value.decode('latin-1').split('+')[-1]
                        font = raw.FPDFTextObj_GetFont(obj) if obj else None
                        weight = raw.FPDFFont_GetWeight(font) if font else -1
                        if weight <= 0:
                            weight = raw.FPDFText_GetFontWeight(textpage.raw, i)
                        angle = ctypes.c_int(0)
                        if font:
                            raw.FPDFFont_GetItalicAngle(font, ctypes.byref(angle))
                        stroke = obj and raw.FPDFTextObj_GetTextRenderMode(obj) == raw.FPDF_TEXTRENDERMODE_FILL_STROKE
                        if weight <= 0:
                            weight = 700 if BOLDNAME.search(name) or stroke else 400
                        italic = bool(ITALNAME.search(name) or angle.value != 0)
                        family = re.split(r'[-,.]', name)[0]
                        fonts[key] = (weight, italic, family)
                    chars.append((ch, round(size * 2) / 2, *fonts[key]))
            finally:
                textpage.close()
                page.close()
            result[number] = chars
    finally:
        document.close()
    return result


def _style(chars, text, body=None):
    """The font of text on the page: (size, weight, capitals, other font, italic), or None when the text
    is not found. The tuple sorts by how prominent the font is. If the text appears in several places (for example
    also in a running header), the most prominent occurrence is chosen."""
    want = _fold(text)
    if len(want) < 2:
        return None
    family = body[2] if body else None
    seq = [(f, s, w, i, fam) for c, s, w, i, fam in chars if c.isalnum() for f in _fold(c)]
    flat = ''.join(c[0] for c in seq)
    best, pos = None, flat.find(want)
    while pos >= 0:
        part = seq[pos:pos + len(want)]
        def mode(values):
            count = {}
            for v in values:
                count[v] = count.get(v, 0) + 1
            return max(count, key=lambda v: (count[v], str(v)))
        letters = [c[0] for c in part if c[0].isalpha()]
        upper = [c for c in text if c.isalpha()]
        style = (mode(c[1] for c in part), mode(c[2] for c in part),
                 len(upper) > 1 and all(c.isupper() for c in upper),
                 bool(family) and mode(c[4] for c in part) != family,
                 sum(c[3] for c in part) * 2 > len(part))
        best = style if best is None or style > best else best
        pos = flat.find(want, pos + 1)
    return best


def body_style(font_value):
    """The body text's font (size, weight, font family): the most frequent, weighted by letters."""
    count = {}
    for chars in font_value.values():
        for c, size, weight, italic, family in chars:
            if c.isalpha() and not italic:
                count[(size, weight, family)] = count.get((size, weight, family), 0) + 1
    return max(count, key=count.get) if count else None


NUMBER = re.compile(r'^((\d+)(\.\d+)*)[.:]?\s')
DECISION_LINES = re.compile(r'^(#{1,6}) (.+?)[ \t]*$', re.M)


def _clean(line):
    return re.sub(r'^\*\*(.+)\*\*$', r'\1', line.strip()).strip()


TITLES = re.compile(r'^(fig(ure|ur)?|tab(le|el)?|exhibit|chart|box|boks|panel)\.?\s*[\dIVX]+\b', re.I)


def _key(style):
    """Fonts that differ only by half a point, weight nuances or font family count as one."""
    size, weight, caps, other, italic = style
    return (int(size + 0.5), 2 if weight >= 600 else 1 if weight >= 500 else 0, caps, italic)


def heading_levels(texts, font_value):
    """Proposed heading levels by font for the whole document.

    texts: {page: Docling's text}. Returns {page: [(line, current, proposal, style)]}, where proposal is a level
    (2-5) or None when the font decides nothing. Numbered headings
    calibrate: if there are any, levels are proposed only for fonts that the numbered headings use themselves.
    Otherwise level 2 is the most prominent font used by at least three headings; more prominent
    fonts (title, boxes, pull quotes) are not proposed changed, and each less prominent font
    used by at least two headings gets the next level. Figure and table titles do not count."""
    body = body_style(font_value)
    if body is None:
        return {}
    found = []
    for page, text in sorted(texts.items()):
        chars = font_value.get(page)
        if not chars:
            continue
        for m in DECISION_LINES.finditer(text):
            title = _clean(m.group(2))
            found.append((page, m.group(0), len(m.group(1)), _style(chars, title, body), title))

    def plain(style):
        size, weight, caps, other, italic = style
        return size <= body[0] and weight < max(body[1] + 100, 500) and not (caps or other or italic)
    heads = [f for f in found if f[3] and f[2] and not plain(f[3]) and not TITLES.match(f[4])]
    calib, uses = {}, {}
    for page, line, level, style, title in heads:
        n = NUMBER.match(title)
        if n and int(n.group(2)) < 100:
            calib.setdefault(_key(style), []).append(2 + n.group(1).count('.'))
        uses[_key(style)] = uses.get(_key(style), 0) + 1
    levels = {}
    if calib:
        levels = {k: max(set(v), key=v.count) for k, v in calib.items()}
    else:
        styles = sorted((k for k, n in uses.items() if n >= 2), reverse=True)
        top = next((k for k in styles if uses[k] >= 3), None)
        if top is not None:
            below = [k for k in styles if k < top]
            levels = {top: 2, **{k: min(3 + i, 5) for i, k in enumerate(below)}}
    out = {}
    for page, line, level, style, title in found:
        if style is None or TITLES.match(title) or plain(style):
            proposal = None  # the body text's font decides nothing: some headings differ only by colour
        else:
            proposal = levels.get(_key(style))
        out.setdefault(page, []).append((line, level, proposal, style))
    return out


def r10(text, level_map):
    """Items with a proposed heading level by font. level_map is the page's list from
    heading_levels(). Numbered headings are left to R3. No change: the agent decides
    the level on the page image, because sources use fonts differently."""
    want = []
    for line, level, proposal, style in level_map or []:
        if not level or not proposal or proposal == level or NUMBER.match(_clean(line.lstrip('#'))):
            continue
        if not any(l.startswith('#') and _fold(l) == _fold(line) for l in text.split('\n')):
            continue
        size, weight, caps, other, italic = style
        what = f'{size:g} pt' + (' ' + NAMES.text('pdf_postprocess_r10_bold') if weight >= 600 else '') + (
            ' ' + NAMES.text('pdf_postprocess_r10_caps') if caps else '') + (' ' + NAMES.text('pdf_postprocess_r10_italic') if italic else '')
        want.append(NAMES.text('pdf_postprocess_r10_item', title=_clean(line.lstrip("#"))[:60], level=proposal, style=what))
    if not want:
        return []
    return [NAMES.text('pdf_postprocess_r10', items='; '.join(want))]


# R11 -----------------------------------------------------------------------------------------
def _order(doc, kind):
    """The order of body images or tables in Docling's reading order, as they stand in the text."""
    seen = []

    def walk(node):
        for child in node.get('children', []):
            ref = child.get('$ref', '')
            parts = ref.split('/')
            if len(parts) != 3:
                continue
            item = doc.get(parts[1], [])[int(parts[2])] if parts[2].isdigit() else None
            if item is None:
                continue
            if parts[1] == kind:
                seen.append(int(parts[2]))
            if parts[1] in ('groups', 'texts') or (parts[1] == 'pictures' and kind != 'pictures'):
                walk(item)
    walk(doc.get('body', {}))
    return seen


def r11(text, doc):
    """Figure and table titles that Docling put in the header (furniture), even though they stand right above an
    image or a table: the title is proposed inserted right before the image marker or the table. If
    the image or table cannot be found uniquely in the text, it becomes an item."""
    if not doc:
        return text, [], []
    edits, issues = [], []
    for item in doc.get('texts', []):
        title = (item.get('text') or '').strip()
        if item.get('content_layer') != 'furniture' or not TITLES.match(title) or not item.get('prov'):
            continue
        if _fold(title) in _fold(text):
            continue  # the title is already in the text
        box = item['prov'][0]['bbox']
        target = None
        for kind in ('pictures', 'tables'):
            for index, obj in enumerate(doc.get(kind, [])):
                if obj.get('content_layer', 'body') != 'body' or not obj.get('prov'):
                    continue
                o = obj['prov'][0]['bbox']
                gap = box['b'] - o['t'] if box.get('coord_origin', 'BOTTOMLEFT') == 'BOTTOMLEFT' else o['t'] - box['b']
                if -2 <= gap <= 40 and min(box['r'], o['r']) - max(box['l'], o['l']) > 0:
                    if target is None or gap < target[2]:
                        target = (kind, index, gap)
        if target is None:
            issues.append(NAMES.text('pdf_postprocess_r11_unplaced', title=title[:60]))
            continue
        kind, index, _ = target
        order = _order(doc, kind)
        starts, pos, previous = [], 0, ''
        for line in text.split('\n'):
            if (kind == 'pictures' and line.startswith('<!-- image -->')) or (
                    kind == 'tables' and line.startswith('|') and not previous.startswith('|')):
                starts.append(pos)
            pos += len(line) + 1
            previous = line
        if index not in order or len(starts) != len(order):
            issues.append(NAMES.text('pdf_postprocess_r11_above_picture' if kind == 'pictures' else 'pdf_postprocess_r11_above_table',
                                     title=title[:60]))
            continue
        at = starts[order.index(index)]
        edits.append((at, at, title + '\n\n'))
    text, changes = _emit(text, edits, 'R11', lambda g, l: NAMES.text('pdf_postprocess_r11'))
    return text, changes, issues


# Combined ----------------------------------------------------------------------------------
ORDER = ('R1', 'R12', 'R7', 'R2', 'R5', 'R6', 'R8', 'R15', 'R14', 'R9', 'R3', 'R11', 'R13')


def propose(raw, layer=None, rules=ORDER + ('R10', 'R4'), doc=None,
             evidence=None, level_map=None, page_part=None, repeated=None, headers=(), remove_headers=True):
    """Return (text after proposals, changes, items, count per rule).
    level_map: the page's proposals from heading_levels() (R10); page_part: Docling's page JSON (R11, R13);
    repeated: the page's repeated line at the page break from page_compare.repeated_lines() (R14);
    headers: the page's repeated header paragraphs from page_headers() (R15, R9); with remove_headers false R15 leaves
    them in the text, and R9 still does not join them with the body text."""
    text, changes, issues, count = raw, [], [], {}
    for rule in ORDER:
        if rule not in rules:
            continue
        if rule == 'R1':
            text, ch = r1(text)
        elif rule == 'R12':
            text, ch = r12(text, doc or layer, evidence)
        elif rule == 'R13':
            text, ch = r13(text, page_part)
        elif rule == 'R14':
            text, ch = r14(text, repeated)
        elif rule == 'R15':
            text, ch = r15(text, headers if remove_headers else ())
        elif rule == 'R7':
            text, ch = r7(text, layer)
        elif rule == 'R2':
            text, ch, iss = r2(text, layer, doc); issues += iss
        elif rule == 'R5':
            text, ch = r5(text, doc or layer, evidence)
        elif rule == 'R6':
            text, ch = r6(text, layer)
        elif rule == 'R8':
            text, ch = r8(text)
        elif rule == 'R9':
            text, ch = r9(text, page_part, headers)
        elif rule == 'R11':
            text, ch, iss = r11(text, page_part); issues += iss
        else:
            text, ch = r3(text)
        changes += ch; count[rule] = len(ch)
    if 'R10' in rules:
        iss = r10(text, level_map); issues += iss; count['R10'] = len(iss)
    if 'R4' in rules:
        issues += r4(text, layer, doc)
    count['items'] = len(issues)
    return text, changes, issues, count


EMAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')


def stamped_pages(texts):
    """Pages that carry an e-mail address repeated across the document: {address: [pages]} for every address on at least
    two pages and at least half of them. A buyer's or a recipient's stamp is printed on every page; an author's contact
    address stands once. texts: {page: text}."""
    seen = {}
    for page, text in texts.items():
        for address in {a.lower() for a in EMAIL.findall(text or '')}:
            seen.setdefault(address, []).append(page)
    need = max(2, (len(texts) + 1) // 2)
    return {a: sorted(pages) for a, pages in seen.items() if len(pages) >= need}


def check_results(raw, changes, text):
    """Same application as pdf_three_layers.apply_review: unique before and sequential replacement."""
    cur = raw
    for c in changes:
        b = c['before']
        if not b or cur.count(b) != 1:
            raise ValueError('Proposal is not unique: ' + b[:60])
        cur = cur.replace(b, c['after'], 1)
    if cur != text:
        raise ValueError('The proposals do not give the expected text')


def process_note(bundle, pages=None, pdf=None):
    """Proposals per page and the page comparison's findings.
    Without pdf, scans are reported only when the page has no text layer, and invisible text is not reported."""
    from page_compare import compare, entries, image_reason, pdf_pages, repeated_lines
    bundle = Path(bundle)
    template = json.loads((bundle / 'reviews-template.json').read_text(encoding='utf-8'))
    layer = {p['page']: p.get('text', '') for p in json.loads((bundle / 'raw-pdf.json').read_text(encoding='utf-8'))['pages']}
    doc = '\n'.join(layer[p] for p in sorted(layer))
    evidence = _word_evidence(doc)
    raws = {int(k): (bundle / r['raw_file']).read_text(encoding='utf-8') for k, r in template.items()}
    # R10 needs the PDF: font size and weight are in neither Docling's text, its JSON nor pypdf
    level_map = heading_levels(raws, pdf_fonts(pdf)) if pdf else {}
    # A stamp with someone's e-mail address on the pages is personal data about a third person, not part of the source.
    # The item names the pages and never the address, so the address is not copied into one more file.
    stamps = stamped_pages({k: layer.get(k, '') + '\n' + raws[k] for k in raws})
    stamp_pages = sorted({p for pages in stamps.values() for p in pages})
    # The PDF's pages are rendered once: the visibility decides both R14 and the comparison's invisible text.
    facts = pdf_pages(pdf) if pdf else {}
    repeated = repeated_lines(layer, facts)
    # A header on the document's first page may be its title, so R15 proposes nothing there.
    headers = page_headers(raws)
    out, total, proposed = {}, {}, {}
    for key, review in template.items():
        if pages and int(key) not in pages:
            continue
        raw = raws[int(key)]
        if digest(raw) != review['raw_text_sha256']:
            raise ValueError(f'The raw text for page {key} does not match the template')
        page_json = bundle / review['raw_file'].replace('-reading.txt', '.json')
        page_part = json.loads(page_json.read_text(encoding='utf-8')) if page_json.is_file() else None
        text, changes, issues, count = propose(raw, layer.get(int(key)), doc=doc, evidence=evidence,
                                                level_map=level_map.get(int(key)), page_part=page_part,
                                                repeated=repeated.get(int(key)), headers=headers.get(int(key), ()),
                                                remove_headers=int(key) != min(raws))
        check_results(raw, changes, text)
        proposed[key] = (text, changes, issues, count)
    # The comparison looks for joined and split words in the text after the proposals, so a word that a proposal on the
    # same page already restores is not reported once more. A template that already carries changes is left out:
    # the proposals then build on another text than the one the comparison reads.
    report = compare(bundle, pdf, suggested={int(k): v[0] for k, v in proposed.items() if not template[k].get('changes')},
                     facts=facts)
    for key, review in template.items():
        review = dict(review)
        if key not in proposed:
            out[key] = review
            continue
        text, changes, issues, count = proposed[key]
        found = report['pages'].get(key, {})
        review['changes'] = list(review.get('changes', [])) + changes
        removed = [h for h in headers.get(int(key), ()) if any(c['rule'] == 'R15' and h in c['before'] and h not in c['after']
                                                                for c in changes)]
        if removed:  # a removed header is print metadata: it is kept there, so the publication sees it mentioned
            review['preserved_metadata'] = list(dict.fromkeys(list(review.get('preserved_metadata') or []) + removed))
        review['issues'] = list(review.get('issues', [])) + issues + entries(found)
        reason_text = image_reason(found)
        if reason_text and not review.get('image_needed'):
            review['image_needed'] = reason_text
        if stamps and int(key) == stamp_pages[0]:
            review['issues'].append(NAMES.text('pdf_postprocess_personal_stamp', count=len(stamps), pages=len(stamp_pages)))
            count['items'] = count.get('items', 0) + 1
        if report['reading_order'] and key == '1':
            review['issues'].append(NAMES.text('pdf_postprocess_page_comparison_order', message=report['reading_order']['message']))
        count['page_compare'] = len(entries(found))
        review['reading_sha256'] = digest(text)
        review['postprocessing'] = dict(program='pdf_postprocess', version=VERSION, suggestions=count,
                                         page_compare=dict(version=report['version'], pdf=bool(pdf)))
        if found.get('solved_words'):
            # Kept for the trace: if the agent drops the proposal, the find is open again and is the agent's to settle.
            review['postprocessing']['page_compare']['solved_by_suggestions'] = found['solved_words']
        out[key] = review
        for k, v in count.items():
            total[k] = total.get(k, 0) + v
    return out, total


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('bundle', type=Path)
    parser.add_argument('--out', required=True, type=Path, help='new review file; an existing file is not overwritten')
    parser.add_argument('--pages', help='comma-separated page list; default is all')
    parser.add_argument('--pdf', type=Path, help='the preserved PDF original; gives scans and invisible text')
    args = parser.parse_args()
    pages = {int(x) for x in args.pages.split(',')} if args.pages else None
    reviews, total = process_note(args.bundle, pages, args.pdf)
    with args.out.open('x', encoding='utf-8') as stream:
        json.dump(reviews, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    print(json.dumps(dict(status=term('page-check-suggestions'), out=str(args.out), suggestions=total), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
