#!/usr/bin/env python3
"""Add a domain with its first subdomains, or a subdomain under an existing domain, on the owner's yes.

  python3 00-System/scripts/add_domain.py --key <key> --title "<Domain>" --definition "<one sentence>" \\
      --subdomain "<Title>|<one sentence>|<search word>, <search word>, …" [--subdomain …] \\
      --yes "<the owner's words, verbatim>" [--date <YYYY-MM-DD>] [--apply]
  python3 00-System/scripts/add_domain.py --key <existing key> --subdomain "<Title>|<one sentence>|<search words>" --yes "…" [--apply]

A domain is four things that must agree, so the tool writes them together: the key in `domains` in the type registry,
a line on the bank's domains page, a topic note of the kind domain, and one topic note per subdomain with `parent`,
`domains` and `keywords` (search words in the content language and in English). It then rebuilds the topic overview and
the notes' navigation. Without --apply it only shows the plan. Everything is checked before anything is written.
Why: a new bank starts without domains, and a source or a statement cannot be created before the first one exists.

The agent proposes domains and subdomains; only the owner approves them, and the owner's words are kept in the notes.
The result lists `without_domain`: notes written before the first domain existed, which now need one (assign-topics).
"""
import argparse
import datetime
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bank_schema
import yaml
from note_io import slug
from source_paths import bank_files

ROOT = Path(__file__).resolve().parents[2]
NO_DOMAIN_TYPES = ('system', 'inbox', 'person', 'organization', 'product')


def front(path):
    text = Path(path).read_text(encoding='utf-8')
    if not text.startswith('---\n') or '\n---\n' not in text[4:]:
        return None
    try:
        d = yaml.safe_load(text[4:text.index('\n---\n', 4)])
    except yaml.YAMLError:
        return None
    return d if isinstance(d, dict) else None


def note(meta, body):
    return '---\n' + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, width=110) + '---\n' + body


def parse_subdomain(text):
    parts = [x.strip() for x in text.split('|')]
    if len(parts) != 3 or not all(parts):
        raise ValueError('a subdomain is written "<Title>|<one sentence>|<search words separated by commas>": %r' % text)
    words = list(dict.fromkeys(w.strip() for w in parts[2].split(',') if w.strip()))
    if not words:
        raise ValueError('a subdomain needs at least one search word: %r' % text)
    return {'title': parts[0], 'definition': parts[1], 'keywords': words}


def plan(root, key, title, definition, subdomains, yes, date):
    """Returns (problems, writes, result); writes is a list of (path, text) and nothing is written here."""
    root = Path(root)
    N = bank_schema.names(root)
    T = N.text
    problems = []
    types_path = root / bank_schema.TYPES
    registry = json.loads(types_path.read_text(encoding='utf-8'))
    known = registry.get('domains') or []
    topics = root / N.folder('topics')
    domain_kind, sub_kind = N.field('kind', 'domain', 'topic'), N.field('kind', 'subdomain', 'topic')
    career = N.field('domain', 'career')
    new = key not in known
    if not re.fullmatch(r'[a-z][a-z0-9-]{1,30}', key or ''):
        problems.append('the key is 2–31 characters: lowercase a–z, digits and hyphens, starting with a letter')
    if not (yes or '').strip():
        problems.append("the owner's yes is missing: give the owner's words with --yes")
    if '»' in (yes or '') or '«' in (yes or '') or '\n' in (yes or ''):
        problems.append("write the owner's words on one line without » and «")
    try:
        subs = [parse_subdomain(s) for s in subdomains]
    except ValueError as e:
        return [str(e)], [], {}
    domain_note = None
    if new:
        if not (title or '').strip() or not (definition or '').strip():
            problems.append('a new domain needs --title and --definition')
        if not subs and key != career:
            problems.append('a new domain needs at least one --subdomain, because notes are classified by subdomain')
        domain_note = topics / ((title or '').strip() + '.md')
    else:
        if title or definition:
            problems.append('the domain %s exists; leave out --title and --definition to add a subdomain to it' % key)
        if not subs:
            problems.append('nothing to add: give at least one --subdomain')
        for p in sorted(topics.glob('*.md')) if topics.is_dir() else []:
            d = front(p) or {}
            if d.get('kind') == domain_kind and (d.get('domains') or [None])[0] == key:
                domain_note = p
        if domain_note is None:
            problems.append('the domain %s has no topic note of the kind %s in %s' % (key, domain_kind, N.folder('topics')))
    if key == career and subs:
        problems.append('the career domain has no subdomains')
    titles = ([title.strip()] if new and title else []) + [s['title'] for s in subs]
    taken = {p.name.casefold() for p in bank_files(root, '*.md')}
    for name in titles:
        if any(c in '<>:"/\\|?*[]#^' for c in name) or name.startswith('.'):
            problems.append('invalid title: %s' % name)
        if (name + '.md').casefold() in taken:
            problems.append('the title is already used by another note: %s' % name)
    if len({t.casefold() for t in titles}) != len(titles):
        problems.append('the same title is given twice')
    page = root / bank_schema.BANK / (N.file('domains') + '.md')
    if not page.is_file():
        problems.append('the domains page is missing: %s' % page.relative_to(root))
    if problems:
        return problems, [], {}

    writes = []
    base = {'type': 'topic', 'origin': N.value('values', 'agent', 'origin'), 'method': N.value('values', 'generated', 'method'),
            'created': date, 'updated': date}
    heading = '## ' + T('nav_subdomains')
    sub_lines = ['- [[%s]] – %s' % (s['title'], s['definition']) for s in subs]
    if new:
        registry['domains'] = known + [key]
        writes.append((types_path, json.dumps(registry, ensure_ascii=False, indent=2) + '\n'))
        text = page.read_text(encoding='utf-8')
        line = '- [[%s]] (`%s`) – %s' % (title.strip(), key, definition.strip())
        none = T('domains_none')
        if none in text:
            text = text.replace(none, line, 1)
        else:
            rows = [m for m in re.finditer(r'(?m)^- \[\[.*\]\] \(`[a-z0-9-]+`\).*$', text)]
            at = rows[-1].end() if rows else len(text.rstrip('\n'))
            text = text[:at] + '\n' + line + text[at:]
        writes.append((page, re.sub(r"(?m)^updated: .*$", "updated: '%s'" % date, text, count=1)))
        meta = dict(id='topic-%s-%s' % (slug(domain_kind), slug(title)), **base, kind=domain_kind, domains=[key])
        body = '# %s\n\n%s\n\n%s\n' % (title.strip(), definition.strip(), T('domain_approved', date=date, quote=yes.strip()))
        if sub_lines:
            body += '\n%s\n\n%s\n' % (heading, '\n'.join(sub_lines))
        writes.append((domain_note, note(meta, body)))
    else:
        text = domain_note.read_text(encoding='utf-8')
        m = re.search(r'(?m)^' + re.escape(heading) + r'\n\n(?:- .*\n)*', text)
        if m:
            text = text[:m.end()] + '\n'.join(sub_lines) + '\n' + text[m.end():]
        else:
            nav = re.search(r'(?m)^## ', text[text.index('\n---\n', 4):])
            at = text.index('\n---\n', 4) + nav.start() if nav else len(text)
            text = text[:at].rstrip('\n') + '\n\n%s\n\n%s\n' % (heading, '\n'.join(sub_lines)) + ('\n' + text[at:] if nav else '')
        writes.append((domain_note, re.sub(r"(?m)^updated: .*$", "updated: '%s'" % date, text, count=1)))
    parent = '[[%s]]' % domain_note.stem
    for s in subs:
        meta = dict(id='topic-' + slug(s['title']), **base, kind=sub_kind, domains=[key], parent=[parent], keywords=s['keywords'])
        body = '# %s\n\n%s\n\n%s\n' % (s['title'], s['definition'], T('subdomain_approved', date=date, quote=yes.strip()))
        writes.append((topics / (s['title'] + '.md'), note(meta, body)))
    ids = {}
    for p in bank_files(root, '*.md'):
        d = front(p)
        if d and d.get('id'):
            ids[d['id']] = p
    for path, text in writes:
        if path.suffix == '.md' and path not in (page, domain_note if not new else None):
            i = yaml.safe_load(text[4:text.index('\n---\n', 4)])['id']
            if i in ids:
                return ['the id %s is already used by %s' % (i, ids[i].relative_to(root))], [], {}
    without = []
    if new and not known:
        for p in bank_files(root, '*.md'):
            if bank_schema.is_template(p):
                continue
            d = front(p)
            if d and d.get('type') not in NO_DOMAIN_TYPES and d.get('domains') == []:
                without.append(p.relative_to(root).as_posix())
    result = {'domain': key, 'new_domain': new, 'writes': [p.relative_to(root).as_posix() for p, _ in writes],
              'subdomains': [s['title'] for s in subs], 'without_domain': sorted(without)}
    return [], writes, result


def apply(root, writes):
    root = Path(root)
    for path, text in writes:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    ran = []
    notes = [str(p) for p, _ in writes if p.suffix == '.md' and p.parent != root / bank_schema.BANK]
    if (root / 'README.md').is_file():
        notes.append('README.md')  # the front page lists the domains
    # The overview first: the front page's navigation reads what it writes.
    for cmd in (['topic_overview.py'], ['navigation.py', *notes, '--apply']):
        r = subprocess.run([sys.executable, str(root / '00-System/scripts' / cmd[0]), *cmd[1:]], cwd=root, capture_output=True, text=True, encoding='utf-8')
        if r.returncode:
            raise SystemExit('%s failed: %s' % (cmd[0], (r.stderr or r.stdout).strip()[-500:]))
        ran.append(cmd[0])
    return ran


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--key', required=True, help='the domain key written in `domains`, e.g. learning')
    ap.add_argument('--title', help="the domain note's title (new domain only)")
    ap.add_argument('--definition', help='one sentence on what the domain covers (new domain only)')
    ap.add_argument('--subdomain', action='append', default=[], help='"<Title>|<one sentence>|<search words separated by commas>"')
    ap.add_argument('--yes', required=True, help="the owner's words approving the domain or subdomain, verbatim")
    ap.add_argument('--date', default=datetime.date.today().isoformat())
    ap.add_argument('--root', type=Path, default=ROOT)
    ap.add_argument('--apply', action='store_true')
    a = ap.parse_args()
    problems, writes, result = plan(a.root, a.key, a.title, a.definition, a.subdomain, a.yes, a.date)
    if problems:
        print(json.dumps({'errors': problems}, ensure_ascii=False, indent=1))
        sys.exit(1)
    result['applied'] = a.apply
    if a.apply:
        result['generated'] = apply(a.root, writes)
    print(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
