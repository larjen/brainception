#!/usr/bin/env python3
"""Fetch a public web page without rewriting for source notes that lack an original. Dry run without --apply.

Uses the reader service r.jina.ai (Jina AI), which fetches the public page and renders it as markdown.
A response that is an error page is refused and listed under errors, and nothing is saved: the reader's own
warning that the page answered with an HTTP error, a title that only says access was denied, or almost no text.
The response is saved unchanged as JSON in 10-Sources/<source folder>/Source-material/ together with URL, fetch date and tool, and registered as
`full-source-text` with SHA-256. The source note's status and the claims are not changed; the check happens afterwards
with the skill `source-check`. Pages behind a login or paywall cannot be fetched and must be saved by the owner.

  python3 00-System/scripts/fetch_webpage.py "10-Sources/<source folder>/<heading>.md"            # dry run
  python3 00-System/scripts/fetch_webpage.py "10-Sources/<source folder>/<heading>.md" --apply
  python3 00-System/scripts/fetch_webpage.py --show 10-Sources/<source folder>/Source-material/<file>.json    # read the page

A link from the source queue has no source note yet, and the note needs the page's title and sender:
  python3 00-System/scripts/fetch_webpage.py --queue <queue id>            # fetches to .local/work/fetched/<queue id>.json, shows title and text
  python3 00-System/scripts/fetch_webpage.py "<source note>" --from-file .local/work/fetched/<queue id>.json --apply    # adds it without a new fetch

The reader's response has title, address and date, but often no author. `author_line` in the result is the first line
near the top that looks like a byline, or null with `author_note`: then the authors are not in the saved text and must
come from another place that the source note names. The line is a hint to read, never a parsed name.

A queued link that points to a PDF is not a web page: the PDF is the original and is fetched unchanged:
  python3 00-System/scripts/fetch_webpage.py --queue <queue id> --pdf      # fetches the PDF to .local/work/fetched/<queue id>/, queues it as a
                                                                  # file entry with the link's address and the fetch date, removes the link entry
The response must be a PDF of at most 50 MiB; otherwise nothing is queued and the link entry stays. The source is then
created from the file entry like any other PDF.
"""
from pathlib import Path
import bank_schema
from bank_schema import term, own_term  # values and keys in the bank's language; own_term for .local/
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
from source_paths import material_folder
from urllib.error import HTTPError
from urllib.parse import unquote, urlparse
from urllib.request import Request, urlopen
import argparse, datetime, hashlib, json, re, sys, time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_x_post import R, UA, split, slug, add, WHOLE_READING  # the same registration as X posts

# The material folder is found from the specific source note.


def fetch_one(url):
    with urlopen(Request('https://r.jina.ai/' + url, headers=UA), timeout=90) as r:
        return r.read().decode('utf-8')


MIN_CHARACTERS = 200  # shorter than this is a block page or an empty shell, not a source text
BLOCK_TITLES = re.compile(r'(?i)^(access denied|403 forbidden|forbidden|404 not found|page not found|not found|just a moment\.*|'
                          r'attention required.*|are you a robot.*|robot check|error \d{3}.*|\d{3} [a-z ]*error.*|service unavailable|bad gateway)$')


def rejection(raw):
    """Why the reader's response is not the page's text, or None when it can be saved.
    r.jina.ai answers 200 also when the page itself refused, and then delivers the error page as if it were the text."""
    m = re.search(r'(?m)^Warning: Target URL returned error (\d{3})[^\n]*', raw)
    if m and m[1][0] in '45':
        return 'the page answered HTTP %s (%s)' % (m[1], m[0].strip())
    title = re.search(r'(?m)^Title: *(.*)$', raw)
    if title and BLOCK_TITLES.match(title[1].strip()):
        return 'the title is an error page: %s' % title[1].strip()
    content = raw.split('Markdown Content:', 1)[-1].strip()
    if len(content) < MIN_CHARACTERS:
        return 'the response has only %d characters of text; read it and save the page by hand if it really is that short' % len(content)
    return None


# The author words of every locale file (patterns.byline_word), and two from languages without one (av, von).
BYLINE = re.compile(r'(?i)^[\W_]{0,6}(?:%s|av|von)\b[\s:*_\[]+(?-i:[A-ZÆØÅÄÖÜ])' % NAMES.pattern('byline_word', every_language=True).pattern)
AUTHOR_NOTE = ('no author line found in the response: the authors are not in the saved text. Take them from another place '
               'and name it in the source note (the page as the owner sees it, or the search result that gave the address); '
               'never from memory')


def author_line(raw):
    """The first line near the top of the reader's response that looks like a byline, else None. A hint for
    the agent to read; nothing is parsed from it, and the text stays data."""
    head, _, content = raw.partition('Markdown Content:')
    lines = [x.strip() for x in head.splitlines() + content.splitlines()[:200] if x.strip()]
    for line in lines[:90]:
        if len(line) <= 200 and BYLINE.match(line):
            return line
    return None


def authors_shown(raw):
    line = author_line(raw)
    return {'author_line': line} if line else {'author_line': None, 'author_note': AUTHOR_NOTE}


def queued_link(queue_id):
    entry = R / (NAMES.folder('inbox') + '/' + NAMES.sub('queue')) / (queue_id + '.json')
    if not entry.is_file():
        raise SystemExit('not in the queue: %s' % queue_id)
    post = json.loads(entry.read_text(encoding='utf-8'))
    url = str(post.get('url') or '').strip()
    if post.get('kind') != 'link' or not url.startswith('http'):
        raise SystemExit('the queue entry is not a link: %s' % queue_id)
    return url


def fetch_bytes(url, limit):
    """The address's bytes unchanged, at most limit + 1 of them, and the address that answered after redirects."""
    with urlopen(Request(url, headers=UA), timeout=120) as r:
        return r.read(limit + 1), r.geturl(), r.headers.get('Content-Type', '')


def pdf_name(url, queue_id):
    """A file name for the fetched PDF from the address's last part; the queue's own name rule cleans it further."""
    name = re.sub(r'[^\w.\- ]+', '-', unquote(urlparse(url).path.rstrip('/').rsplit('/', 1)[-1])).strip('-. ')
    if name.lower().endswith('.pdf'):
        name = name[:-4]
    return (name[:80] or queue_id) + '.pdf'


def fetch_pdf_from_queue(queue_id, date_text):
    """fetch the PDF a queued link points to, unchanged, queue it as a file entry that keeps the link's address
    and the fetch date, and remove the link entry, so the PDF chain continues from the file. Nothing is queued and the
    link entry stays when the address does not answer with a PDF or the file is over the size limit."""
    import queue_source
    url = queued_link(queue_id)
    leave = '; nothing is queued, and the link entry stays'
    try:
        data, final_url, content_type = fetch_bytes(url, queue_source.LIMIT_BYTES)
    except HTTPError as e:
        raise SystemExit('not fetched: HTTP %s%s' % (e.code, leave))
    except Exception as e:
        raise SystemExit('not fetched: %s: %s%s' % (type(e).__name__, str(e)[:200], leave))
    if len(data) > queue_source.LIMIT_BYTES:
        raise SystemExit('not saved: the file is over the limit of 50 MiB per file; tell the owner%s' % leave)
    if not data[:1024].lstrip().startswith(b'%PDF-'):
        raise SystemExit('not saved: the address did not answer with a PDF (content type %s); a web page is fetched with '
                         '--queue without --pdf%s' % (content_type or 'not stated', leave))
    folder = R / own_term('.local/work/fetched') / queue_id
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / pdf_name(final_url or url, queue_id)
    out.write_bytes(data)
    fetched = dict(url=url, date=date_text, tool='fetch_webpage.py --pdf (urllib)')
    if final_url and final_url != url:
        fetched['final_url'] = final_url
    result = queue_source.file_for_link(R, queue_id, out, date_text, fetched=fetched)
    return dict(result, sha256=hashlib.sha256(data).hexdigest(), bytes=len(data), fetched=fetched,
                next='create the source from the file entry %s like any other PDF; its url is the link\'s address' % result['id'])


def fetch_from_queue(queue_id, date_text):
    """Fetch the page behind a queued link to the local work folder and show its title and text, so the source note can be
    created with title and sender afterwards. --from-file then adds the file without a new fetch. Nothing in the
    bank is changed; an error page is refused as in the ordinary fetch."""
    url = queued_link(queue_id)
    if urlparse(url).path.lower().endswith('.pdf'):
        raise SystemExit('the link points to a PDF, which is the original and not a web page; fetch it unchanged with '
                         '--queue %s --pdf' % queue_id)
    leave = '; do not create the source note yet, and leave the queue entry'
    try:
        raw = fetch_one(url)
    except HTTPError as e:
        raise SystemExit('not fetched: HTTP %s%s' % (e.code, leave))
    except Exception as e:
        raise SystemExit('not fetched: %s: %s%s' % (type(e).__name__, str(e)[:200], leave))
    reason = rejection(raw)
    if reason:
        raise SystemExit('not saved: %s%s' % (reason, leave))
    folder = R / own_term('.local/work/fetched')
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / (queue_id + '.json')
    out.write_text(json.dumps({'url': url, 'fetched': date_text, 'tool': 'r.jina.ai', 'jina': raw}, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    title = re.search(r'(?m)^Title: *(.*)$', raw)
    return {'file': out.relative_to(R).as_posix(), 'url': url, 'title': title[1].strip() if title else None, 'characters': len(raw),
            **authors_shown(raw), 'text': raw.split('Markdown Content:', 1)[-1].strip()}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('note_list', metavar='note', nargs='*')
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--show', metavar='JSON')
    ap.add_argument('--queue', metavar='QUEUE-ID', help='fetch a queued link to ' + own_term('.local/work/fetched') + '/ and show title and text; the source note is created afterwards')
    ap.add_argument('--pdf', action='store_true', help='with --queue: the link points to a PDF; fetch it unchanged and queue it as a file entry in place of the link')
    ap.add_argument('--from-file', metavar='JSON', help='use a file fetched with --queue instead of fetching again (one note)')
    a = ap.parse_args()
    if a.show:
        d = json.loads(Path(a.show).read_text(encoding='utf-8'))
        print(f"# {d['url']} · fetched {d['fetched']}")
        return print(d['jina'].split('Markdown Content:', 1)[-1])
    if a.pdf and not a.queue:
        sys.exit('--pdf is used with --queue <queue id>')
    if a.queue and a.pdf:
        return print(json.dumps(fetch_pdf_from_queue(a.queue, datetime.date.today().isoformat()), ensure_ascii=False, indent=1))
    if a.queue:
        return print(json.dumps(fetch_from_queue(a.queue, datetime.date.today().isoformat()), ensure_ascii=False, indent=1))
    saved = None
    if a.from_file:
        if len(a.note_list) != 1:
            sys.exit('--from-file takes exactly one source note')
        saved = json.loads(Path(a.from_file).read_text(encoding='utf-8'))
        if not saved.get('jina') or not saved.get('url') or not saved.get('fetched'):
            sys.exit('--from-file is not a file fetched with --queue')
    date_text = datetime.date.today().isoformat()
    result_out = {'fetched': [], 'errors': [], 'skipped': [], 'dry_run': not a.apply}
    for i, n in enumerate(a.note_list):
        p = Path(n) if Path(n).is_absolute() else R / n
        rel = p.relative_to(R).as_posix()
        _, d, _ = split(p)
        url = str(d.get('url') or '').strip()
        if not url.startswith('http') or any(m.get('kind') in WHOLE_READING for m in d.get('materials') or []):
            result_out['skipped'].append({'note': rel, 'reason': 'no URL, or the note already has an original'})
            continue
        if saved and saved['url'].strip() != url:
            result_out['errors'].append({'note': rel, 'errors': 'the fetched file is for another address: %s' % saved['url']})
            continue
        if not a.apply:
            result_out['fetched'].append({'note': rel, 'url': url})
            continue
        if i:
            time.sleep(3)
        try:
            raw = saved['jina'] if saved else fetch_one(url)
        except HTTPError as e:
            result_out['errors'].append({'note': rel, 'errors': f'HTTP {e.code}'})
            continue
        except Exception as e:
            result_out['errors'].append({'note': rel, 'errors': type(e).__name__ + ': ' + str(e)[:200]})
            continue
        reason = rejection(raw)
        if reason:  # nothing is saved or registered
            result_out['errors'].append({'note': rel, 'errors': 'not saved: ' + reason})
            continue
        fetched_date = saved['fetched'] if saved else date_text  # the day the page was actually fetched
        content_text = {'url': url, 'fetched': fetched_date, 'tool': 'r.jina.ai', 'jina': raw}
        data = (json.dumps(content_text, ensure_ascii=False, indent=1) + '\n').encode('utf-8')
        h = hashlib.sha256(data).hexdigest()
        folder = material_folder(p)
        note_path_value = (folder / f'{slug(p.stem)}-{h[:12]}.json').relative_to(R).as_posix()
        folder.mkdir(parents=True, exist_ok=True)
        (R / note_path_value).write_bytes(data)
        mat = {'kind': term('full-source-text'), 'path': note_path_value, 'sha256': h, 'bytes': len(data),
               'provenance': {'source': 'web', 'url': url, 'fetched': fetched_date, 'tool': 'r.jina.ai',
                              'format': NAMES.text('fetch_webpage_format')}}
        add(p, mat, date_text)
        result_out['fetched'].append({'note': rel, 'file': note_path_value, 'characters': len(raw), **authors_shown(raw)})
    print(json.dumps(result_out, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
