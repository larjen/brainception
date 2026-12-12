#!/usr/bin/env python3
"""Put files and links in the source queue, so the actual ingestion can happen later. Standard library only.

A file is copied unchanged to 01-Inbox/Queue/. A link is saved without fetching the page. Each entry gets a
JSON file with origin and date. The content is not read and there is no duplicate check; that happens at ingestion.

  python3 00-System/scripts/queue_source.py --file <path> [--file <path>] [--message "<text>"]
  python3 00-System/scripts/queue_source.py --url <url> [--url <url>] [--message "<text>"]
  python3 00-System/scripts/queue_source.py --list                 # oldest first, with the file's state
  python3 00-System/scripts/queue_source.py --verify            # exit 1 if a queue file is missing or changed
  python3 00-System/scripts/queue_source.py --remove <id>            # after the ingestion: the source note must be processed
  python3 00-System/scripts/queue_source.py --remove <id> --reason "<the owner's words, or why no source came of it>"
  python3 00-System/scripts/queue_source.py --file <path> --for-link <link id>   # the file takes the place of a queued link

--remove of an entry with a processed source note first runs `validate.py --changed` itself and refuses while it gives
errors, so the entry cannot leave the queue after a failed validation, however the commands were run.
--remove refuses an entry whose source note is not yet processed, so an entry cannot leave the queue before its
source is in. An entry no source note was created from, e.g. a dead link the owner drops, a rejected
source or a duplicate, is removed only with --reason; the reason is shown in the result and belongs in the log.

--for-link is for a file that is the source behind a link already in the queue: the owner sent a PDF of the page, or
`fetch_webpage.py --queue <link id> --pdf` fetched the PDF the link points to. The file is queued as usual, its entry
keeps the link's id, address, date and message under `link`, and the link entry is removed, so the source is ingested
once, from the file, with the link's address as its url.
"""
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
from urllib.parse import urlparse
import argparse, datetime, hashlib, json, re, shutil, subprocess, sys, unicodedata

ROOT = Path(__file__).resolve().parents[2]
FOLDER_VALUE = NAMES.folder('inbox') + '/' + NAMES.sub('queue')  # the source queue, e.g. 01-Inbox/Queue


def sha(data):
    return hashlib.sha256(data).hexdigest()


def slug(name_text):
    s = unicodedata.normalize('NFKD', name_text.lower()).encode('ascii', 'ignore').decode()
    return re.sub(r'[^a-z0-9]+', '-', s).strip('-')[:60] or term('file')


def entries(root):
    return sorted((json.loads(p.read_text(encoding='utf-8')) for p in (root / FOLDER_VALUE).glob('*.json')), key=lambda x: (x['received'], x['id']))


def file_state(root, item, git=False):
    """Is the queue's file present and unchanged? Read-only; recreates or removes nothing."""
    if item.get('kind') == 'link':
        return dict(state='link')
    f = root / item.get('file', '')
    if not item.get('file') or not f.is_file():
        out = dict(state=term('missing-locally'))
        if git:
            out.update(git_trace(root, item))
        return out
    data = f.read_bytes()
    if sha(data) != item.get('sha256'):
        return dict(state=term('hash-differs'))
    if item.get('bytes') is not None and len(data) != item['bytes']:
        return dict(state=term('size-differs'))
    return dict(state='ok')


def git_trace(root, item):
    """Find the latest commit where the queue file existed and check its hash. Read-only."""
    try:
        log = subprocess.run(['git', '-C', str(root), 'log', '--all', '--diff-filter=D', '--format=%h', '-1', '--', item['file']],
                             capture_output=True, text=True, encoding='utf-8', check=True).stdout.split()
        if not log:
            return dict(git='not found')
        blob = subprocess.run(['git', '-C', str(root), 'show', '%s^:%s' % (log[0], item['file'])], capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return dict(git='not available')
    return dict(git='deleted in %s' % log[0], git_hash_ok=sha(blob) == item.get('sha256'))


def save_entry(root, item):
    folder_value = root / FOLDER_VALUE
    folder_value.mkdir(parents=True, exist_ok=True)
    (folder_value / (item['id'] + '.json')).write_text(json.dumps(item, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


LIMIT_BYTES = 50 * 1024 * 1024  # the size limit per file in Workflows, »Ingest«; the queue folder is tracked by Git


def too_large(source_item):
    """Error text when the file is over the limit, else None. Checked before anything is copied."""
    n = source_item.stat().st_size if source_item.is_file() else 0
    if n > LIMIT_BYTES:
        return ('The file is %.1f MiB; the limit is 50 MiB per file. Nothing was queued: tell the owner, who decides whether '
                'it is shrunk or split outside the bank first: %s' % (n / 1024 / 1024, source_item))
    return None


def queue_file(root, source_item, message_text, date_text):
    if not source_item.is_file():
        sys.exit('The file does not exist: %s' % source_item)
    if too_large(source_item):
        sys.exit(too_large(source_item))
    data = source_item.read_bytes()
    digest = sha(data)
    id = term('queue-file-') + digest[:12]
    if (root / FOLDER_VALUE / (id + '.json')).exists():
        return dict(id=id, status='already in the queue')
    # The validator requires unique file names across the bank, so the hash is part of the name.
    name_text = '%s-%s%s' % (digest[:12], slug(source_item.stem), source_item.suffix.lower())
    result_out = root / FOLDER_VALUE / name_text
    result_out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source_item, result_out)
    if sha(result_out.read_bytes()) != digest:
        result_out.unlink()
        sys.exit('The copy does not match the original: %s' % source_item)
    save_entry(root, dict(id=id, kind=term('file'), file=result_out.relative_to(root).as_posix(), original_name=unicodedata.normalize('NFC', source_item.name), sha256=digest, bytes=len(data), received=date_text, message=message_text))
    return dict(id=id, status='queued', file=result_out.relative_to(root).as_posix())


def queue_url(root, url, message_text, date_text):
    url = url.strip()
    p = urlparse(url)
    if p.scheme not in ('http', 'https') or not p.netloc:
        sys.exit('Not a valid URL: %s' % url)
    id = term('queue-link-') + sha(url.encode('utf-8'))[:12]
    if (root / FOLDER_VALUE / (id + '.json')).exists():
        return dict(id=id, status='already in the queue')
    save_entry(root, dict(id=id, kind='link', url=url, received=date_text, message=message_text))
    return dict(id=id, status='queued', url=url)


def file_for_link(root, link_id, source_item, date_text, fetched=None):
    """Queue a file that takes the place of a queued link, and remove the link entry. The file entry keeps the
    link under `link`, and under `fetched` how the file was fetched when a tool fetched it; create_source_note.py writes
    both in the material's provenance. Everything is checked before anything is written."""
    link_file = root / FOLDER_VALUE / (link_id + '.json')
    if not re.fullmatch(re.escape(term('queue-link-')) + '[0-9a-f]{12}', link_id) or not link_file.is_file():
        sys.exit('Not a link in the queue: %s' % link_id)
    link = json.loads(link_file.read_text(encoding='utf-8'))
    if link.get('kind') != 'link':
        sys.exit('The queue entry is not a link: %s' % link_id)
    source_item = Path(source_item)
    if not source_item.is_file():
        sys.exit('The file does not exist: %s' % source_item)
    if too_large(source_item):
        sys.exit(too_large(source_item))
    queued = queue_file(root, source_item, link.get('message', ''), date_text)
    entry = root / FOLDER_VALUE / (queued['id'] + '.json')
    item = json.loads(entry.read_text(encoding='utf-8'))
    if item.get('link') and item['link'].get('id') != link_id:
        sys.exit('The file is already in the queue for another link: %s' % item['link'].get('id'))
    item['link'] = dict(id=link_id, url=link.get('url'), received=link.get('received'), message=link.get('message', ''))
    if fetched:
        item['fetched'] = dict(fetched)
    save_entry(root, item)
    remove(root, link_id, registered=True)
    return dict(id=queued['id'], status='queued for the link', file=item['file'], replaces=link_id, url=link.get('url'))


def source_of(root, id):
    """(path, status) of the source note created from the queue entry, else None. Read-only."""
    folder = root / NAMES.folder('sources')
    for p in sorted(folder.glob('*/*.md')) if folder.is_dir() else []:
        text = p.read_text(encoding='utf-8')
        head = text.split('\n---', 1)[0]
        if re.search(r'(?m)^\s*queue_id: %s\s*$' % re.escape(id), head):
            m = re.search(r'(?m)^status: *(\S+)', head)
            return p, (m.group(1).strip('\'"') if m else None)
    return None


def remove(root, id, reason='', registered=False):
    """Remove a queue entry and the queue's copy of the file. Refused while the entry's source note is not processed,
    and, when no source note was created from the entry, without a reason. `registered` is for the tools
    that have just registered the entry on an existing source (a duplicate or an added file)."""
    if not re.fullmatch('(?:%s|%s)[0-9a-f]{12}' % (re.escape(term('queue-file-')), re.escape(term('queue-link-'))), id):
        sys.exit('Invalid id: %s' % id)
    item = root / FOLDER_VALUE / (id + '.json')
    if not item.is_file():
        sys.exit('Not in the queue: %s' % id)
    reason = ' '.join((reason or '').split())
    result = dict(id=id, status='removed from the queue')
    if not registered:
        found = source_of(root, id)
        done = NAMES.field('status', 'processed', 'source')
        if found and found[1] != done:
            sys.exit('Not removed: the source note %s has status %s, not %s. Finish the ingestion and run the validation '
                     'first; the entry is removed in the last step of ingest-source.' % (found[0].relative_to(root).as_posix(), found[1], done))
        if not found and not reason:
            sys.exit('Not removed: no source note was created from %s. Give --reason with the owner\'s words or why no '
                     'source came of it (a dead link, a rejected source, a duplicate), and write it in the log.' % id)
        if found:
            result['source'] = found[0].relative_to(root).as_posix()
        if reason:
            result['reason'] = reason
    d = json.loads(item.read_text(encoding='utf-8'))
    if d.get('file'):
        (root / d['file']).unlink(missing_ok=True)
    item.unlink()
    return result


def validation_errors(root):
    """The errors of `validate.py --changed` in the bank, without the PDF check that needs the local environment."""
    import subprocess
    r = subprocess.run([sys.executable, str(Path(__file__).resolve().parent / 'validate.py'), '--changed', '--root', str(root)],
                       capture_output=True, text=True, encoding='utf-8')
    try:
        out = json.loads(r.stdout[r.stdout.index('{'):])
    except ValueError:
        return ['validate.py gave no result: %s' % (r.stderr.strip().splitlines() or ['no output'])[-1]]
    return [e for e in out.get('errors', []) if not e.startswith('Environment')]


def removal_gate(root, ids, reason='', errors_of=validation_errors):
    """Refuse to remove ingested entries while the validation gives errors. Only an entry whose source note
    exists is checked; an entry removed with a reason has no ingestion to validate. Runs the validation once for all ids."""
    if reason or not any(source_of(root, i) for i in ids):
        return
    errors = errors_of(root)
    if errors:
        sys.exit('Not removed: validate.py --changed gives %d error(s); fix them and run --remove again.\n%s'
                 % (len(errors), '\n'.join(errors[:5])))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--file', action='append', default=[], type=Path)
    ap.add_argument('--url', action='append', default=[])
    ap.add_argument('--message', default='', help='what the owner wrote together with the file or link')
    ap.add_argument('--list', action='store_true')
    ap.add_argument('--verify', action='store_true', help='check the queue files and trace missing files in Git')
    ap.add_argument('--remove', action='append', default=[])
    ap.add_argument('--reason', default='', help="with --remove, for an entry no source note was created from: the owner's words or why")
    ap.add_argument('--for-link', metavar='LINK-ID', help='with one --file: the file is the source behind this queued link; the link entry is removed')
    ap.add_argument('--root', type=Path, default=ROOT)
    a = ap.parse_args()
    if a.for_link:
        if len(a.file) != 1 or a.url or a.remove or a.list or a.verify:
            ap.error('--for-link takes exactly one --file and nothing else')
        result_out = [file_for_link(a.root, a.for_link, a.file[0], datetime.date.today().isoformat())]
        return print(json.dumps(dict(result=result_out, in_queue=len(entries(a.root)), items=None), ensure_ascii=False, indent=1))
    if not (a.file or a.url or a.list or a.remove or a.verify):
        ap.error('give --file, --url, --list, --verify or --remove')
    if a.verify:
        rows = [dict(id=x['id'], name=x.get('original_name') or x.get('url'), **file_state(a.root, x, git=True)) for x in entries(a.root)]
        bad = [r for r in rows if r['state'] not in ('ok', 'link')]
        print(json.dumps(dict(in_queue=len(rows), problems=len(bad), items=rows), ensure_ascii=False, indent=1))
        raise SystemExit(1 if bad else 0)
    date_text = datetime.date.today().isoformat()
    removal_gate(a.root, a.remove, a.reason)
    for f in a.file:  # all files are checked before the first is copied, so a refusal leaves nothing half-queued
        if too_large(f):
            sys.exit(too_large(f))
    result_out = [queue_file(a.root, f, a.message, date_text) for f in a.file] + [queue_url(a.root, u, a.message, date_text) for u in a.url] + [remove(a.root, i, a.reason) for i in a.remove]
    as_list = [dict(x, **file_state(a.root, x)) for x in entries(a.root)] if a.list else None
    print(json.dumps(dict(result=result_out, in_queue=len(entries(a.root)), items=as_list), ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
