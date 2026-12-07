#!/usr/bin/env python3
"""Fetch X posts (formerly Twitter) through X's public oEmbed for source notes that lack an original.
Dry run without --apply.

Uses only X's own oEmbed address (publish.twitter.com/oembed), which X provides for
embedding public posts. It requires no login, and no access control is bypassed. The response is saved
without rewriting as JSON in 10-Sources/<source folder>/Source-material/ together with the post's id, URL, fetch date and tool.

oEmbed truncates long posts after about 280 characters and then ends the text with "…". If the post is truncated,
it is also fetched through the reader service r.jina.ai (Jina AI), which renders the whole post as markdown.
Jina's response is saved unchanged next to the oEmbed response, and it is used only if it contains
the oEmbed excerpt word for word (cross-check). Then the file is registered as `full-source-text`; otherwise as
`excerpt`. The source note's status and the claims are not changed; the check happens afterwards with the skill
`source-check`.

A source that only has a truncated excerpt from oEmbed is fetched again, so it can get the full text.

  python3 .scripts/fetch_x_post.py --all                      # show what is missing
  python3 .scripts/fetch_x_post.py "10-Sources/<source folder>/<heading>.md" --apply
  python3 .scripts/fetch_x_post.py --all --limit 5 --apply
  python3 .scripts/fetch_x_post.py --show 10-Sources/<source folder>/Source-material/<file>.json   # read the post's text

No dependencies besides PyYAML.
"""
from html import unescape
from pathlib import Path
import bank_schema
from bank_schema import term, own_term  # values and keys in the bank's language; own_term for .local/
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
FOLDER_VALUE = NAMES.folder
from source_paths import source_notes,material_folder
from urllib.error import HTTPError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen
import argparse, datetime, hashlib, json, re, time
import yaml

R = Path(__file__).resolve().parents[1]
# The material folder is found from the specific source note.
OEMBED = 'https://publish.twitter.com/oembed?url={}&omit_script=1&dnt=true'
JINA = 'https://r.jina.ai/{}'
WHOLE_READING = (term('original-file'), term('full-source-text'), term('transcript'))
UA = {'User-Agent': 'knowledge-bank/1.0 (personal knowledge bank)'}


def split(p):
    t = p.read_text(encoding='utf-8')
    m = re.match(r'---\n(.*?)\n---', t, re.S)
    return t, yaml.safe_load(m.group(1)) or {}, m.end()


def post_id(url):
    u = urlparse(str(url or '').strip())
    host = (u.hostname or '').removeprefix('www.').removeprefix('mobile.')
    if host not in ('x.com', 'twitter.com'):
        return None
    m = re.match(r'/[^/]+/status(?:es)?/(\d+)', u.path)
    return m.group(1) if m else None


def has_original(d):
    """Does the note have the whole text? An excerpt from oEmbed does not count, so it can be fetched again."""
    for m in d.get('materials') or []:
        if m.get('kind') in WHOLE_READING:
            return True
        if m.get('kind') == term('excerpt') and (m.get('provenance') or {}).get('tool') != 'x-oembed':
            return True
    return False


def has_excerpt(d):
    return any(m.get('kind') == term('excerpt') and (m.get('provenance') or {}).get('tool') == 'x-oembed'
               for m in d.get('materials') or [])


def missing_items(p):
    _, d, _ = split(p)
    return d.get('type') == 'source' and bool(post_id(d.get('url'))) and not has_original(d)


def slug(s):
    import unicodedata
    s = unicodedata.normalize('NFKD', s.casefold()).replace('æ', 'ae').replace('ø', 'oe').replace('å', 'aa')
    s = ''.join(c for c in s if not unicodedata.combining(c))
    return re.sub(r'[^a-z0-9]+', '-', s).strip('-')[:80]


def text_value(html):
    """The post's text from the oEmbed html, only for display and to see whether it is truncated."""
    m = re.search(r'<p[^>]*>(.*?)</p>', html or '', re.S)
    t = re.sub(r'<br\s*/?>', '\n', m.group(1) if m else '')
    return unescape(re.sub(r'<[^>]+>', '', t)).strip()


def fetch_one(url):
    req = Request(OEMBED.format(quote(url, safe='')), headers=UA)
    with urlopen(req, timeout=30) as r:  # follows the redirect to publish.x.com
        return json.loads(r.read().decode('utf-8'))


def fetch_jina(url):
    with urlopen(Request(JINA.format(url), headers=UA), timeout=60) as r:
        return r.read().decode('utf-8')


def norm(s):
    return re.sub(r'\s+', ' ', unescape(s)).strip()


def excerpt_without_tail(t):
    """The oEmbed text without "…" and the links X puts after it."""
    return re.sub(r'…(\s+(https://t\.co/\S+|pic\.(twitter|x)\.com/\S+))*\s*$', '', t).strip()


def jina_text(raw, start):
    """The paragraph in Jina's markdown that begins with the oEmbed excerpt; None if it is not found."""
    content_text = raw.split('Markdown Content:', 1)[-1]
    for section_text in re.split(r'\n\s*\n', content_text):
        if norm(start)[:200] and norm(start)[:200] in norm(section_text):
            return section_text.strip()
    return None


def show_item(note_path_value):
    d = json.loads(Path(note_path_value).read_text(encoding='utf-8'))
    o = d['oembed']
    print(f"# {o.get('author_name')} · {d['url']} · fetched {d['fetched']} · truncated: {d['truncated']} · full text: {bool(d.get('jina'))}")
    t = text_value(o.get('html'))
    print(jina_text(d['jina'], excerpt_without_tail(t)) if d.get('jina') else t)


def add(p, mat, date_text):
    text_, d, end_at = split(p)
    fm, body = text_[4:end_at - 4], text_[end_at:]
    item = yaml.safe_dump([mat], allow_unicode=True, sort_keys=False, width=200)
    if re.search(r'^materials:[ \t]*\[\][ \t]*$', fm, re.M):
        # Empty list from the template: replace it, so the key does not appear twice.
        fm = re.sub(r'^materials:[ \t]*\[\][ \t]*$', lambda m: 'materials:\n' + item.rstrip('\n'), fm, count=1, flags=re.M)
    elif re.search(r'^materials:\n', fm, re.M):
        fm = re.sub(r'^(materials:\n)', lambda m: m.group(1) + item, fm, count=1, flags=re.M)
    else:
        fm = fm.rstrip('\n') + '\nmaterials:\n' + item.rstrip('\n')
    fm = re.sub(r"^updated: .*$", f"updated: '{date_text}'", fm, count=1, flags=re.M)
    # the material is only in materials; the body gets no link list (the navigation shows the saved copy).
    p.write_text('---\n' + fm.rstrip('\n') + '\n---' + body, encoding='utf-8')


def fetch_all(url, o):
    """The oEmbed response o and, if it is truncated, Jina's full text with a cross-check. Returns (t, truncated, jina, jina_error)."""
    t = text_value(o.get('html'))
    # oEmbed puts a link to an image or full view after "…" when the post is truncated.
    truncated = bool(re.search(r'…(\s+(https://t\.co/\S+|pic\.(twitter|x)\.com/\S+))*\s*$', t))
    jina, jina_error = None, None
    if truncated:
        time.sleep(3)  # Jina limits the number of requests per minute without a key
        try:
            raw = fetch_jina(url)
            if jina_text(raw, excerpt_without_tail(t)):
                jina = raw
            else:
                jina_error = "Jina's text does not contain the oEmbed excerpt"
        except HTTPError as e:
            jina_error = f'Jina: HTTP {e.code}'
        except Exception as e:
            jina_error = 'Jina: ' + type(e).__name__ + ': ' + str(e)[:200]
    return t, truncated, jina, jina_error


FETCHED = R / own_term('.local/work/fetched')


def fetch_from_queue(queue_id, date_text):
    """fetch a post from a queue entry to .local/work/fetched/<queue-id>.json and show text and date, so the source note
    can be created with title and date afterwards. --from-file then adds the file without a new fetch."""
    post = json.loads((R / (FOLDER_VALUE('inbox') + '/' + NAMES.sub('queue')) / (queue_id + '.json')).read_text(encoding='utf-8'))
    url = post.get('url') or ''
    if not post_id(url):
        raise SystemExit('the queue entry has no X address: %s' % queue_id)
    o = fetch_one(url)
    t, truncated, jina, jina_error = fetch_all(url, o)
    content_text = {'post_id': post_id(url), 'url': url, 'fetched': date_text, 'tool': 'x-oembed', 'truncated': truncated, 'oembed': o}
    if jina:
        content_text.update({'tool': 'x-oembed+r.jina.ai', 'jina': jina})
    FETCHED.mkdir(parents=True, exist_ok=True)
    result_out = FETCHED / (queue_id + '.json')
    result_out.write_text(json.dumps(content_text, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    date_html = re.findall(r'>([A-Z][a-z]+ \d{1,2}, \d{4})</a>', str(o.get('html', '')))
    return {'file': result_out.relative_to(R).as_posix(), 'author': o.get('author_name'), 'date': date_html[-1] if date_html else None,
            'truncated': truncated, 'jina': jina_error or ('full text' if jina else None),
            'text': jina_text(jina, excerpt_without_tail(t)) if jina else t}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('note_list', metavar='note', nargs='*', help='source notes in ' + NAMES.folder('sources'))
    ap.add_argument('--all', action='store_true', help='all X sources without an original')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--apply', action='store_true', help='fetch and write; otherwise only a dry run')
    ap.add_argument('--show', metavar='JSON', help='show the text of a saved post')
    ap.add_argument('--queue', metavar='QUEUE-ID', help='fetch from a queue entry to ' + own_term('.local/work/fetched') + '/ and show text and date')
    ap.add_argument('--from-file', metavar='JSON', help='use a file fetched with --queue instead of fetching again (one note)')
    a = ap.parse_args()
    if a.show:
        return show_item(a.show)
    if a.queue:
        return print(json.dumps(fetch_from_queue(a.queue, datetime.date.today().isoformat()), ensure_ascii=False, indent=1))
    note_list = [Path(n) if Path(n).is_absolute() else R / n for n in a.note_list]
    if a.all:
        note_list += [p for p in sorted(source_notes(R)) if missing_items(p)]
    note_list = list(dict.fromkeys(note_list))[:a.limit or None]
    date_text = datetime.date.today().isoformat()
    result_out = {'fetched': [], 'errors': [], 'skipped': [], 'dry_run': not a.apply}
    for i, p in enumerate(note_list):
        rel = p.relative_to(R).as_posix()
        if not p.exists() or not missing_items(p):
            result_out['skipped'].append({'note': rel, 'reason': 'no X url, or the note already has the whole text'})
            continue
        _, d, _ = split(p)
        url = str(d.get('url')).strip()
        oid = post_id(url)
        if not a.apply:
            result_out['fetched'].append({'note': rel, 'post_id': oid, 'has_excerpt': has_excerpt(d)})
            continue
        if i:
            time.sleep(2)  # spare the service
        try:
            if a.from_file:  # fetched with --queue; no new fetch
                saved = json.loads(Path(a.from_file).read_text(encoding='utf-8'))
                if saved.get('post_id') != oid:
                    raise ValueError('the file was fetched for post %s, not %s' % (saved.get('post_id'), oid))
                o = saved['oembed']
            else:
                o = fetch_one(url)
        except HTTPError as e:
            result_out['errors'].append({'note': rel, 'post_id': oid, 'errors': f'HTTP {e.code}'})
            if e.code == 429:
                result_out['stopped'] = 'X is limiting requests from this IP address (HTTP 429). Try again later.'
                break
            continue
        except Exception as e:
            result_out['errors'].append({'note': rel, 'post_id': oid, 'errors': type(e).__name__ + ': ' + str(e)[:200]})
            continue
        if a.from_file:
            t = text_value(o.get('html')); truncated = saved.get('truncated', False); jina = saved.get('jina'); jina_error = None
            date_text = saved.get('fetched', date_text)
        else:
            t, truncated, jina, jina_error = fetch_all(url, o)
        if truncated and not jina and has_excerpt(d):
            result_out['errors'].append({'note': rel, 'post_id': oid, 'errors': (jina_error or 'no full text in the saved file') + '; the earlier excerpt is kept'})
            continue
        content_text = {'post_id': oid, 'url': url, 'fetched': date_text, 'tool': 'x-oembed', 'truncated': truncated, 'oembed': o}
        if jina:
            content_text.update({'tool': 'x-oembed+r.jina.ai', 'jina': jina})
        data = (json.dumps(content_text, ensure_ascii=False, indent=1) + '\n').encode('utf-8')
        h = hashlib.sha256(data).hexdigest()
        folder = material_folder(p)
        note_path_value = (folder / f'{slug(p.stem)}-{h[:12]}.json').relative_to(R).as_posix()
        folder.mkdir(parents=True, exist_ok=True)
        (R / note_path_value).write_bytes(data)
        kind = term('excerpt') if truncated and not jina else term('full-source-text')
        prov = {'source': 'x', 'post_id': oid, 'fetched': date_text, 'tool': content_text['tool'],
                'truncated': truncated, 'author': o.get('author_name'),
                'format': NAMES.text('fetch_x_post_format') + (NAMES.text('fetch_x_post_format_jina') if jina else '')}
        add(p, {'kind': kind, 'path': note_path_value, 'sha256': h, 'bytes': len(data), 'provenance': prov}, date_text)
        r_ = {'note': rel, 'post_id': oid, 'file': note_path_value, 'kind': kind,
              'characters': len(jina_text(jina, excerpt_without_tail(t))) if jina else len(t)}
        if jina_error:
            r_['jina'] = jina_error
        result_out['fetched'].append(r_)
    print(json.dumps(result_out, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
