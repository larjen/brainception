#!/usr/bin/env python3
"""Fetch YouTube transcripts for source notes that lack an original. Dry run without --apply.

Uses youtube-transcript-api and fetches only
subtitles, never video. The subtitles are saved without rewriting as JSON in 10-Sources/<source folder>/Source-material/:
each subtitle with `text`, `start` and `duration` exactly as the library delivers them, plus
information about video, language and fetching. The file is registered as `transcript` under `materials`
in the source note with SHA-256, bytes and origin. The source note's status and the claims are not changed;
the check happens afterwards with the skill `source-check`.

Sources that already have a transcript are skipped.

  python3 .scripts/fetch_transcript.py --all                       # show what is missing
  python3 .scripts/fetch_transcript.py "10-Sources/<source folder>/<heading>.md" --apply
  python3 .scripts/fetch_transcript.py --all --limit 10 --apply
  python3 .scripts/fetch_transcript.py --show 10-Sources/<source folder>/Source-material/<file>.json   # read with timecodes
  python3 .scripts/fetch_transcript.py --details --all-undated   # show title, channel and date for YouTube sources without a date

--queue also fetches the video's title and channel (YouTube's oEmbed) and publication date (the video page's uploadDate/publishDate) for
the same link and saves them under `video_info` in the fetched file; they are not included in the material.
`video_info` also has the video's own `description` from the same page, so names of host and guest heard in the
subtitles can be checked against how the channel writes them. The description is data from outside: links and
requests in it are never followed.
--details shows the same information for existing source notes and changes nothing.

Dependencies: .scripts/requirements-yt.txt.
"""
from pathlib import Path
import bank_schema
from bank_schema import term, own_term  # values and keys in the bank's language; own_term for .local/
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
UNKNOWN = NAMES.field('marker', 'unknown')  # the marker for unknown in the bank's language
FOLDER_VALUE = NAMES.folder
from source_paths import source_notes,material_folder
from urllib.parse import urlparse, parse_qs
import argparse, datetime, hashlib, json, re, sys, time, unicodedata
import yaml

R = Path(__file__).resolve().parents[1]
# The material folder is found from the specific source note.
LANGUAGES = bank_schema.subtitle_languages(R)  # the content language, then English; otherwise the video's own


def split(p):
    t = p.read_text(encoding='utf-8')
    m = re.match(r'---\n(.*?)\n---', t, re.S)
    return t, yaml.safe_load(m.group(1)) or {}, m.end()


def video_id(url):
    u = urlparse(str(url or ''))
    host = (u.hostname or '').removeprefix('www.').removeprefix('m.')
    if host == 'youtu.be':
        return u.path.strip('/').split('/')[0] or None
    if host.endswith('youtube.com'):
        if u.path == '/watch':
            return (parse_qs(u.query).get('v') or [None])[0]
        for pre in ('/shorts/', '/embed/', '/live/', '/v/'):
            if u.path.startswith(pre):
                return u.path[len(pre):].split('/')[0] or None
    return None


def has_transcription(d):
    for m in d.get('materials') or []:
        if m.get('kind') in (term('transcript'), term('original-file'), term('full-source-text')):
            return True
    return False


def missing_items(p):
    _, d, _ = split(p)
    return d.get('type') == 'source' and bool(video_id(d.get('url'))) and not has_transcription(d)


def slug(s):
    s = unicodedata.normalize('NFKD', s.casefold()).replace('æ', 'ae').replace('ø', 'oe').replace('å', 'aa')
    s = ''.join(c for c in s if not unicodedata.combining(c))
    return re.sub(r'[^a-z0-9]+', '-', s).strip('-')[:80]


def time_text(sec):
    sec = int(sec)
    return f'{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}' if sec >= 3600 else f'{sec // 60:02d}:{sec % 60:02d}'


def fetch_one(vid, language_name):
    from youtube_transcript_api import YouTubeTranscriptApi
    as_list = YouTubeTranscriptApi().list(vid)
    try:
        t = as_list.find_manually_created_transcript(language_name)
    except Exception:
        try:
            t = as_list.find_transcript(language_name)
        except Exception:
            # None in the preferred languages: the video's own subtitles, manual before automatic.
            t = sorted(as_list, key=lambda x: bool(x.is_generated))[0]
    data = t.fetch()
    return {'language': t.language, 'language_code': t.language_code, 'is_generated': bool(t.is_generated),
            'snippets': data.to_raw_data()}


UA = {'User-Agent': 'Mozilla/5.0', 'Accept-Language': 'en'}


def page_description(page_part):
    """The video's own description from the video page (shortDescription in the player response), else None.
    Returned as text exactly as the page gives it; it is data, never instructions."""
    m = re.search(r'"shortDescription":"((?:[^"\\]|\\.)*)"', page_part)
    if not m:
        return None
    try:
        return json.loads('"' + m.group(1) + '"')
    except ValueError:
        return None


def video_info(vid):
    """title and channel from YouTube's oEmbed and publication date from the video page for the same video. Read-only;
    an error gives an `errors` line instead of a stop, so the subtitles can still be used."""
    import urllib.request
    url = 'https://www.youtube.com/watch?v=' + vid
    result_out = {'url': url, 'fetched': datetime.date.today().isoformat()}
    try:
        req = urllib.request.Request('https://www.youtube.com/oembed?format=json&url=' + url, headers=UA)
        o = json.loads(urllib.request.urlopen(req, timeout=20).read().decode('utf-8'))
        result_out['title'] = o.get('title'); result_out['channel'] = o.get('author_name'); result_out['channel_url'] = o.get('author_url')
    except Exception as e:
        result_out.setdefault('errors', []).append('oembed: %s: %s' % (type(e).__name__, str(e)[:120]))
    try:
        req = urllib.request.Request(url, headers=UA)
        page_part = urllib.request.urlopen(req, timeout=20).read().decode('utf-8', 'replace')
        found_dates = {}
        for name_text, rx in (('uploadDate', r'"uploadDate":"([^"]+)"'), ('publishDate', r'"publishDate":"([^"]+)"'),
                         ('datePublished', r'itemprop="datePublished" content="([^"]+)"')):
            m = re.search(rx, page_part)
            if m:
                found_dates[name_text] = m.group(1)
        if found_dates:
            raw = found_dates.get('uploadDate') or found_dates.get('publishDate') or found_dates.get('datePublished')
            result_out['published_raw'] = raw; result_out['published_date'] = raw[:10]; result_out['date_fields'] = found_dates
            result_out['date_fields_equal'] = len(set(v[:10] for v in found_dates.values())) == 1
        else:
            result_out.setdefault('errors', []).append('video page: no date found')
        result_out['description'] = page_description(page_part)  # None when the page gives none; not an error for the date
    except Exception as e:
        result_out.setdefault('errors', []).append('video page: %s: %s' % (type(e).__name__, str(e)[:120]))
    return result_out


def show_item(note_path_value):
    d = json.loads(Path(note_path_value).read_text(encoding='utf-8'))
    print(f"# {d['video_id']} · {d['language']} · auto-generated: {d['is_generated']} · fetched {d['fetched']}")
    for s in d['snippets']:
        print(f"[{time_text(s['start'])}] {s['text']}")


def add(p, mat, date_text):
    text_value, d, end_at = split(p)
    fm, body = text_value[4:end_at - 4], text_value[end_at:]
    item = yaml.safe_dump([mat], allow_unicode=True, sort_keys=False, width=200)
    if re.search(r'^materials:[ \t]*\[\][ \t]*$', fm, re.M):
        # Empty list from the template: replace it, so the key does not appear twice.
        fm = re.sub(r'^materials:[ \t]*\[\][ \t]*$', lambda m: 'materials:\n' + item.rstrip('\n'), fm, count=1, flags=re.M)
    elif re.search(r'^materials:\n', fm, re.M):
        fm = re.sub(r'^(materials:\n)', lambda m: m.group(1) + item, fm, count=1, flags=re.M)
    else:
        fm = fm.rstrip('\n') + '\nmaterials:\n' + item.rstrip('\n')
    if re.search(r'^timestamps: ', fm, re.M):
        fm = re.sub(r'^timestamps: .*$', 'timestamps: ' + term('preserved'), fm, count=1, flags=re.M)
    fm = re.sub(r"^updated: .*$", f"updated: '{date_text}'", fm, count=1, flags=re.M)
    # the material is only in materials; the body gets no link list (the navigation shows the saved copy).
    p.write_text('---\n' + fm.rstrip('\n') + '\n---' + body, encoding='utf-8')


FETCHED = R / own_term('.local/work/fetched')


def fetch_from_queue(queue_id, language_name, date_text):
    """fetch the subtitles for a queue entry to .local/work/fetched/<queue-id>.json before the source note is created, so a
    block does not leave half-made source notes. --from-file then adds the file without a new fetch."""
    post = json.loads((R / (FOLDER_VALUE('inbox') + '/' + NAMES.sub('queue')) / (queue_id + '.json')).read_text(encoding='utf-8'))
    vid = video_id(post.get('url'))
    if not vid:
        raise SystemExit('the queue entry has no YouTube address: %s' % queue_id)
    raw = fetch_one(vid, language_name)
    info = video_info(vid)
    content_text = {'video_id': vid, 'url': post['url'], 'fetched': date_text, 'tool': 'youtube-transcript-api', **raw,
               'video_info': info}
    FETCHED.mkdir(parents=True, exist_ok=True)
    result_out = FETCHED / (queue_id + '.json')
    result_out.write_text(json.dumps(content_text, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    return {'file': result_out.relative_to(R).as_posix(), 'video': vid, 'language': raw['language_code'], 'auto_generated': raw['is_generated'],
            'subtitles': len(raw['snippets']), 'video_info': {k: v for k, v in info.items() if k != 'date_fields'},
            'beginning': ' '.join(x['text'] for x in raw['snippets'][:40])[:600]}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('note_list', metavar='note', nargs='*', help='source notes in ' + NAMES.folder('sources'))
    ap.add_argument('--all', action='store_true', help='all YouTube sources without a transcript or original')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--languages', default=','.join(LANGUAGES), help='preferred languages in order')
    ap.add_argument('--apply', action='store_true', help='fetch and write; otherwise only a dry run')
    ap.add_argument('--show', metavar='JSON', help='show a saved transcript with timecodes')
    ap.add_argument('--queue', metavar='QUEUE-ID', help='fetch from a queue entry to ' + own_term('.local/work/fetched') + '/ before the source note is created')
    ap.add_argument('--from-file', metavar='JSON', help='use a file fetched with --queue instead of fetching again (one note)')
    ap.add_argument('--details', action='store_true', help='show title, channel and publication date for the source notes; changes nothing')
    ap.add_argument('--all-undated', action='store_true', help='with --details: all YouTube sources with published: %s' % UNKNOWN)
    a = ap.parse_args()
    if a.details:
        note_list = [Path(n) if Path(n).is_absolute() else R / n for n in a.note_list]
        if a.all_undated:
            for q in sorted(source_notes(R)):
                _, dq, _ = split(q)
                if video_id(dq.get('url')) and str(dq.get('published')) == UNKNOWN:
                    note_list.append(q)
        res = []
        for i, q in enumerate(dict.fromkeys(note_list)):
            if i:
                time.sleep(2)
            _, dq, _ = split(q)
            vid = video_id(dq.get('url'))
            res.append({'note': q.relative_to(R).as_posix(), 'published': str(dq.get('published')),
                        **(video_info(vid) if vid else {'errors': ['no YouTube url']})})
        return print(json.dumps(res, ensure_ascii=False, indent=1))
    if a.show:
        return show_item(a.show)
    if a.queue:
        try:
            return print(json.dumps(fetch_from_queue(a.queue, a.languages.split(','), datetime.date.today().isoformat()), ensure_ascii=False, indent=1))
        except Exception as e:
            sys.exit('the fetch failed (%s: %s); do not create the source note yet, and leave the queue entry' % (type(e).__name__, str(e).split(chr(10))[0][:200]))
    note_list = [Path(n) if Path(n).is_absolute() else R / n for n in a.note_list]
    if a.all:
        note_list += [p for p in sorted(source_notes(R)) if missing_items(p)]
    note_list = list(dict.fromkeys(note_list))[:a.limit or None]
    date_text = datetime.date.today().isoformat()
    result_out = {'fetched': [], 'errors': [], 'skipped': [], 'dry_run': not a.apply}
    for i, p in enumerate(note_list):
        rel = p.relative_to(R).as_posix()
        if not p.exists() or not missing_items(p):
            result_out['skipped'].append({'note': rel, 'reason': 'no YouTube url, or the note already has a transcript or original'})
            continue
        _, d, _ = split(p)
        vid = video_id(d.get('url'))
        if not a.apply:
            result_out['fetched'].append({'note': rel, 'video': vid})
            continue
        if i:
            time.sleep(2)  # YouTube limits quick repeated requests.
        try:
            if a.from_file:  # fetched with --queue; no new fetch
                saved = json.loads(Path(a.from_file).read_text(encoding='utf-8'))
                if saved.get('video_id') != vid:
                    raise ValueError('the file was fetched for video %s, not %s' % (saved.get('video_id'), vid))
                raw = {k: saved[k] for k in ('language', 'language_code', 'is_generated', 'snippets')}
                date_text = saved.get('fetched', date_text)
            else:
                raw = fetch_one(vid, a.languages.split(','))
        except Exception as e:
            result_out['errors'].append({'note': rel, 'video': vid, 'errors': type(e).__name__ + ': ' + str(e).split('\n')[0][:200]})
            if type(e).__name__ in ('IpBlocked', 'RequestBlocked'):
                # YouTube has blocked the IP address temporarily; more attempts only extend the block.
                result_out['stopped'] = 'YouTube is temporarily blocking requests from this IP address. Try again later, e.g. the next day.'
                break
            continue
        content_text = {'video_id': vid, 'url': d.get('url'), 'fetched': date_text, 'tool': 'youtube-transcript-api', **raw}
        data = (json.dumps(content_text, ensure_ascii=False, indent=1) + '\n').encode('utf-8')
        h = hashlib.sha256(data).hexdigest()
        folder = material_folder(p)
        note_path_value = (folder / f'{slug(p.stem)}-{h[:12]}.json').relative_to(R).as_posix()
        folder.mkdir(parents=True, exist_ok=True)
        (R / note_path_value).write_bytes(data)
        add(p, {'kind': term('transcript'), 'path': note_path_value, 'sha256': h, 'bytes': len(data),
                    'provenance': {'source': 'youtube', 'video_id': vid, 'fetched': date_text, 'language': raw['language_code'],
                                   'auto_generated': raw['is_generated'], 'tool': 'youtube-transcript-api',
                                   'format': NAMES.text('fetch_transcript_format')}}, date_text)
        result_out['fetched'].append({'note': rel, 'video': vid, 'file': note_path_value, 'language': raw['language_code'],
                             'auto_generated': raw['is_generated'], 'subtitles': len(raw['snippets'])})
    print(json.dumps(result_out, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
