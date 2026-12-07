"""Extraction of X posts and JATS XML into reading sections. Shared building block for prepare_sources.py.

The source's words are not rewritten. X: only the platform's image, login and profile elements
are removed; links become their visible text. JATS: abstract, keywords, body text,
figure captions, tables, formulas, lists, footnotes and references in document order.
Figure graphics and supplementary files are not in the XML and cannot be rendered.
Headings and notes written into the reading edition come from the locale's texts, in the content language.
"""
import html as htmlmod
import re
import unicodedata
import xml.etree.ElementTree as ET
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # texts in the bank's content language (bank_schema)

X_HOSTS = ('x.com/', 'twitter.com/')
IMAGE = re.compile(r'!\[([^\]]*)\]\([^)]*\)')
LINKED_IMAGE = re.compile(r'\[\s*!\[([^\]]*)\]\([^)]*\)\s*\]\([^)]*\)')
LINK = re.compile(r'(?<!!)\[([^\]]*)\]\((?:[^()\s]|\([^)]*\))*(?:\s+"[^"]*")?\)')
UI_HEADINGS = ('log in or sign up for x', 'relevant people', 'new to x?', "don’t miss what’s happening", "don't miss what's happening")
UI_LINES = re.compile(r"^(or|see what’s happening and join the conversation|see what's happening and join the conversation|"
                      r"continue with (google|apple|phone)\b.*|log in with username or email|log in|sign up|"
                      r"terms|privacy policy|cookie policy|accessibility|ads info|more|© \d{4} x corp\.?|"
                      r"\d{4} x corp\.?|## post|post)$", re.I)


def is_x(data):
    url = str(data.get('url') or '')
    return 'post_id' in data or any(h in url for h in X_HOSTS)


UI_LINK_TEXT = re.compile(r'^(log in|sign up|follow|terms|privacy|cookies|accessibility|ads info|more|'
                          r'continue with (google|apple|phone)|log in with username or email|\d[\d.,]*[kmb]? views)$', re.I)


def strip_ui_links(s):
    """Remove links whose visible text is the platform's own buttons."""
    return LINK.sub(lambda m: '' if UI_LINK_TEXT.match(m.group(1).strip()) else m.group(0), s)


def owner_handle(data):
    m = re.search(r'(?:x|twitter)\.com/([^/\s]+)/status/', str(data.get('url') or ''))
    return m.group(1).lower() if m else None


THREAD_TIME = re.compile(r'\[(\d{1,2}:\d{2}\s*[AP]M\s*·\s*[^\]]+|[A-Z][a-z]{2} \d{1,2}(, \d{4})?)\]\([^)]*/status/[^)]*\)')


def thread_posts(body, handle):
    """Thread view: one list item per post. Return (own posts, number of other posts)."""
    own, others = [], 0
    for line in body.split('\n'):
        s = line.strip()
        if not s.startswith('*   '):
            continue
        h = re.search(r'\[@([^\]]+)\]\([^)]*\)', s)
        if not h:
            continue
        if handle and h.group(1).strip().lower() != handle:
            others += 1
            continue
        rest = s[h.end():]
        m = THREAD_TIME.search(rest)
        # The main post has the time after the text; replies have the date before the text.
        if m and not rest[:m.start()].strip():
            rest = rest[m.end():]
            m2 = re.search(r'\[\d[\d.,]*[KMB]?\]\([^)]*compose/post', rest)
            text = rest[:m2.start()] if m2 else rest
        elif m:
            text = rest[:m.start()]
        else:
            text = rest
        own.append(text)
    return own, others


AVATAR_POST = re.compile(r'^(?:\*\s+)?\[!\[Image \d+:[^\]]*\]\([^)]*\)\]\((?:https?://)?(?:x|twitter)\.com/([^/)\s]+)\)\s*(.*)$')


def avatar_posts(body, handle):
    """Conversation view where the sender is only in the avatar link. Return (own posts, number of others).
    The text can be on the same line as the avatar link or on the following lines up to a blank line.
    Quoted posts and replies from other accounts count as others and are left out."""
    posts, cur = [], None
    for line in body.split('\n'):
        s = line.strip()
        m = AVATAR_POST.match(s)
        if m:
            # An avatar link without a bullet inside a post is a quoted post; replies are list items.
            is_cited = not s.startswith('*') and bool(posts)
            cur = [m.group(1).strip().lower(), [m.group(2).strip()] if m.group(2).strip() else [], is_cited, m.group(1).strip()]
            posts.append(cur)
        elif not s:
            cur = None
        elif cur is not None:
            cur[1].append(s)
    own = [' '.join(x[1]) for x in posts if (not handle or x[0] == handle) and x[1]]
    other_items = [x for x in posts if handle and x[0] != handle]
    return own, sum(1 for x in other_items if not x[2]), [x[3] for x in other_items if x[2]]


def x_sections(data):
    """Return ([(text heading, paragraphs)], notes). Notes are short caveats about removed content."""
    raw = str(data.get('jina') or '')
    body = raw.split('Markdown Content:', 1)[1] if 'Markdown Content:' in raw else raw
    notes, images, media, out, skip, title = [], 0, 0, [], False, None
    if re.search(r'(?m)^## Post\s*$', body):
        posts, others = thread_posts(body, owner_handle(data)); cited = []
        if not posts and re.search(r'(?m)^## Conversation\s*$', body):
            posts, others, cited = avatar_posts(body, owner_handle(data))
        if posts:
            body = '\n\n'.join(posts)
            part_list = [NAMES.text('source_formats_quoted_posts', count=len(cited), handles=", ".join("@" + h for h in cited))] if cited else []
            part_list += [NAMES.text('source_formats_replies', count=others)] if others else []
            if part_list:
                notes.append(NAMES.text('source_formats_thread_omitted', parts=NAMES.text('source_formats_join_and').join(part_list)))
    if not body.strip():
        html = str((data.get('oembed') or {}).get('html', ''))
        # Only the post itself; oEmbed's sender line and date are in the metadata.
        html = ''.join(re.findall(r'<p[^>]*>(.*?)</p>', html, re.S)) or html
        body = re.sub(r'<br\s*/?>', '\n', html)
        body = re.sub(r'</p>', '\n\n', body)
        body = htmlmod.unescape(re.sub(r'<[^>]+>', ' ', body))
        notes.append(NAMES.text('source_formats_from_oembed'))
    for line in body.split('\n'):
        s = line.strip()
        if re.match(r'^#+\s+.+ on X: ', s):
            m = re.match(r'^#+\s+.+? on X: ["“](.*)["”]$', s)
            title = title or (m.group(1).strip() if m else None)
            continue  # The page title repeats the post, also as ##.
        if s.startswith('#'):
            skip = s.lstrip('#').strip().lower() in UI_HEADINGS
            if skip or s.lstrip('#').strip().lower() == 'post':
                continue
        if skip:
            continue
        # Images: avatars do not count as the post's content.
        for alt in LINKED_IMAGE.findall(s) + IMAGE.findall(LINKED_IMAGE.sub('', s)):
            if 'avatar' not in alt.lower() and not re.match(r'^Image \d+: @', alt):
                images += 1
        s = LINKED_IMAGE.sub('', s)
        s = IMAGE.sub('', s)
        found = re.findall(r'\[(?:Video|GIF)[^\]]*\]\([^)]*\)', s)
        if found:
            media += len(found)
            s = re.sub(r'\[(?:Video|GIF)[^\]]*\]\([^)]*\)', '', s)
        s = strip_ui_links(s)
        s = LINK.sub(lambda m: m.group(1), s).strip()
        s = re.sub(r'(?i)^scan to get the app$', '', s).strip()
        s = re.sub(r'^\*\s+', '', s).strip()
        if not s or UI_LINES.match(s) or re.fullmatch(r'[\s>*\-]*', s):
            out.append('')
            continue
        out.append(s)
    paras = [p.strip() for p in re.split(r'\n\s*\n', '\n'.join(out)) if p.strip()]
    paras = [' '.join(p.split()) for p in paras]
    if title and not [p for p in paras if not p.startswith('#')]:
        # The reader service rendered the post only in the page's title line; without it the reading edition would be empty.
        paras = [' '.join(title.split())]
        notes.append(NAMES.text('source_formats_from_title_line'))
    if images:
        notes.append(NAMES.text('source_formats_images_omitted', count=images))
    if media:
        notes.append(NAMES.text('source_formats_videos_omitted', count=media))
    if data.get('truncated') and not data.get('jina'):
        notes.append(NAMES.text('source_formats_truncated'))
    return [(NAMES.text('source_formats_heading_text'), paras)], notes


def local(tag):
    return tag.rsplit('}', 1)[-1] if isinstance(tag, str) else ''


def clean(text):
    return ' '.join(unicodedata.normalize('NFC', text or '').split())


FLOATS = {'fig', 'table-wrap', 'disp-formula', 'list', 'fn-group', 'ref-list', 'supplementary-material', 'boxed-text', 'def-list'}


def text_of(e, exclude=FLOATS):
    """The element's text without embedded floats; those are extracted separately afterwards."""
    parts = [e.text or '']
    for c in e:
        if local(c.tag) not in exclude:
            parts.append(text_of(c, exclude))
        parts.append(c.tail or '')
    return ''.join(parts)


def table_markdown(table):
    rows, pending = [], {}
    for tr in table.iter():
        if local(tr.tag) != 'tr':
            continue
        row, col = [], 0
        cells = [c for c in tr if local(c.tag) in ('td', 'th')]
        for c in cells:
            while col in pending:
                row.append('');pending[col] -= 1
                if not pending[col]:
                    del pending[col]
                col += 1
            span = int(c.get('colspan', '1') or 1)
            rspan = int(c.get('rowspan', '1') or 1)
            row.append(clean(''.join(c.itertext())).replace('|', '\\|'))
            for k in range(span):
                if k:
                    row.append('')
                if rspan > 1:
                    pending[col + k] = rspan - 1
            col += span
        while col in pending:
            row.append('');pending[col] -= 1
            if not pending[col]:
                del pending[col]
            col += 1
        rows.append(row)
    if not rows:
        return ''
    width = max(len(r) for r in rows)
    rows = [r + [''] * (width - len(r)) for r in rows]
    lines = ['| ' + ' | '.join(rows[0]) + ' |', '| ' + ' | '.join(['---'] * width) + ' |']
    lines += ['| ' + ' | '.join(r) + ' |' for r in rows[1:]]
    # The final line break keeps a later block id out of the table.
    return '\n'.join(lines) + '\n'


def label_caption(e):
    label = ' '.join(clean(''.join(x.itertext())) for x in e if local(x.tag) == 'label')
    out = [label] if label else []
    for cap in (x for x in e if local(x.tag) == 'caption'):
        for c in cap:
            if local(c.tag) in ('title', 'p'):
                t = clean(''.join(c.itertext()))
                if t:
                    out.append(t)
    return out


def walk(e, sections, heading):
    """Add the element's content in document order to sections[-1]."""
    tag = local(e.tag)
    if tag in ('sec', 'ack', 'app', 'glossary', 'notes'):
        title = next((clean(''.join(c.itertext())) for c in e if local(c.tag) == 'title'), '')
        if title:
            sections.append((title, []))
        for c in e:
            if local(c.tag) != 'title':
                walk(c, sections, title or heading)
        return
    if tag == 'title':
        return
    paras = sections[-1][1]
    if tag == 'p':
        t = clean(text_of(e))
        if t:
            paras.append(t)
        for c in e.iter():
            if c is not e and local(c.tag) in FLOATS:
                walk(c, sections, heading)
        return
    if tag in ('fig', 'supplementary-material', 'boxed-text'):
        paras.extend(label_caption(e))
        if tag == 'boxed-text':
            for c in e:
                if local(c.tag) not in ('label', 'caption'):
                    walk(c, sections, heading)
        return
    if tag == 'table-wrap':
        paras.extend(label_caption(e))
        for t in e.iter():
            if local(t.tag) == 'table':
                md = table_markdown(t)
                if md:
                    paras.append(md)
        for foot in (x for x in e.iter() if local(x.tag) == 'table-wrap-foot'):
            for fn in foot.iter():
                if local(fn.tag) == 'p':
                    t = clean(''.join(fn.itertext()))
                    if t:
                        paras.append(t)
        return
    if tag == 'disp-formula':
        t = clean(' '.join(''.join(c.itertext()) for c in e if local(c.tag) != 'label'))
        label = ' '.join(clean(''.join(c.itertext())) for c in e if local(c.tag) == 'label')
        if t or label:
            paras.append((t + (' ' + label if label else '')).strip())
        return
    if tag in ('list', 'def-list'):
        for item in e:
            if local(item.tag) in ('list-item', 'def-item'):
                t = clean(text_of(item))
                if t:
                    paras.append(t)
        return
    if tag == 'fn-group':
        for fn in e:
            if local(fn.tag) == 'fn':
                label = ' '.join(clean(''.join(c.itertext())) for c in fn if local(c.tag) == 'label')
                t = clean(' '.join(''.join(c.itertext()) for c in fn if local(c.tag) != 'label'))
                if t:
                    paras.append((label + ' ' + t).strip())
        return
    if tag == 'ref-list':
        title = next((clean(''.join(c.itertext())) for c in e if local(c.tag) == 'title'), '')
        if title and title != (sections[-1][0] if sections else None):
            sections.append((title, []))
        paras = sections[-1][1]
        for c in e:
            if local(c.tag) == 'title':
                continue
            if local(c.tag) == 'ref':
                label = ' '.join(clean(''.join(x.itertext())) for x in c if local(x.tag) == 'label')
                cite = clean(' '.join(''.join(x.itertext()) for x in c if local(x.tag) != 'label'))
                if cite:
                    paras.append((label + ' ' + cite).strip())
            else:
                walk(c, sections, heading)
        return
    # Unknown containers: go further in, so no text is lost.
    if len(e):
        for c in e:
            walk(c, sections, heading)
    else:
        t = clean(e.text)
        if t:
            paras.append(t)


def jats_sections(raw):
    """Return ([(heading, paragraphs)], notes) for a JATS article."""
    root = ET.fromstring(raw)
    find = lambda name: [e for e in root.iter() if local(e.tag) == name]
    sections, notes = [], []
    meta = next(iter(find('article-meta')), None)
    if meta is not None:
        title = next((clean(''.join(e.itertext())) for e in meta.iter() if local(e.tag) == 'article-title'), '')
        sections.append((NAMES.text('source_formats_heading_title'), [title] if title else []))
        for ab in (e for e in meta if local(e.tag) in ('abstract', 'trans-abstract')):
            head = next((clean(''.join(c.itertext())) for c in ab if local(c.tag) == 'title'), '') or NAMES.text('source_formats_heading_abstract')
            sections.append((head, []))
            for c in ab:
                if local(c.tag) != 'title':
                    walk(c, sections, head)
        for kg in (e for e in meta if local(e.tag) == 'kwd-group'):
            kw = [clean(''.join(k.itertext())) for k in kg if local(k.tag) == 'kwd']
            if kw:
                sections[-1][1].append(NAMES.text('source_formats_keywords', words=', '.join(kw)))
        for an in (e for e in meta if local(e.tag) == 'author-notes'):
            # Author notes and the Received/Accepted date line are in the front matter, not in the body text.
            ps = []
            for c in an:
                if local(c.tag) == 'title':
                    continue
                if local(c.tag) == 'fn':
                    label = ' '.join(clean(''.join(x.itertext())) for x in c if local(x.tag) == 'label')
                    t = clean(' '.join(''.join(x.itertext()) for x in c if local(x.tag) != 'label'))
                    p = (label + ' ' + t).strip() if label else t
                else:
                    p = clean(''.join(c.itertext()))
                if p:
                    ps.append(p)
            if ps:
                sections.append((NAMES.text('source_formats_heading_author_notes'), ps))
        if any(local(e.tag) == 'related-article' and 'correction' in (e.get('related-article-type') or '') for e in meta):
            notes.append(NAMES.text('source_formats_correction'))
    for part in ('body', 'back', 'floats-group'):
        for e in find(part):
            sections.append((NAMES.text('source_formats_heading_text') if part == 'body' else NAMES.text('source_formats_heading_back') if part == 'back' else NAMES.text('source_formats_heading_floats'), []))
            for c in e:
                walk(c, sections, None)
    sections = [(h, ps) for h, ps in sections if ps]
    if find('graphic') or find('inline-graphic'):
        notes.append(NAMES.text('source_formats_graphics_missing'))
    if find('supplementary-material'):
        notes.append(NAMES.text('source_formats_supplementary_missing'))
    return sections, notes
