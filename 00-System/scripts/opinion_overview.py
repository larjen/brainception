#!/usr/bin/env python3
"""The opinion overview: one entry point to all opinions and a generated section in each sender's note.

  python3 00-System/scripts/opinion_overview.py           # write the overview and the sections
  python3 00-System/scripts/opinion_overview.py --check   # write nothing; report the notes that are out of date (exit 1)

Browsing path: Start → opinion overview → person → opinion → source, without plugin, server or embeddings.
The overview is built only from the statements' explicit `by`; an article's author is not the sender unless
`by` says so. The count is what is recorded in the bank, not everything a person thinks.

Writes `02-Overviews/Opinion overview.md` and, in people and organisations with opinions, only the section
»## Opinions« that starts with the generated line (no visible markers). The rest of the notes and `updated` are untouched;
the section is navigation, not a change of substance. The owner's person note (`owner` in bank.json) also gets the owner's own words.
Python and PyYAML only.
"""
import argparse, collections, json, re, sys
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
T = NAMES.text  # sentences for the generated page and sections, in the content language
UNKNOWN = NAMES.field('marker', 'unknown')  # the unknown marker in the bank's language
FOLDER_VALUE = NAMES.folder

sys.path.insert(0, str(Path(__file__).resolve().parent))
from note_io import load

ROOT = Path(__file__).resolve().parents[2]
OVERVIEW_PATH = Path(FOLDER_VALUE('overviews')) / (NAMES.file('overview_opinions') + '.md')
ACTOR_FOLDERS = (FOLDER_VALUE('people'), FOLDER_VALUE('organizations'))
_KIND_LABELS = NAMES.labels('statement_kind')
KIND = {NAMES.field('kind', 'opinion', 'opinion'): _KIND_LABELS['opinion'].lower(), NAMES.field('kind', 'advice', 'opinion'): _KIND_LABELS['advice'].lower()}  # display words in the content language
ENDORSED = NAMES.labels('endorsement')
OPINIONS = '## ' + NAMES.heading('opinions')
GENERATED_BLOCK = T('generated_by', script='00-System/scripts/opinion_overview.py')
HEADER = """---
id: {id}
type: system
origin: {origin}
method: {method}
created: '{date_text}'
updated: '{date_text}'
---
# {title_text}

""" + T('opinion_overview_page_intro').replace('{', '{{').replace('}', '}}') + '\n\n'


def stem(ref):
    """The note name in a wikilink: '[[10-Sources/x/Title.md|Title]]' → 'Title'."""
    return str(ref).strip().strip('\'"').removeprefix('[[').removesuffix(']]').split('|')[0].split('/')[-1].removesuffix('.md')


def goal_value(ref):
    """The link target without display name and .md, so sources with the same title still point to the right place."""
    return str(ref).strip().strip('\'"').removeprefix('[[').removesuffix(']]').split('|')[0].removesuffix('.md')


def refs(v):
    return [stem(x) for x in (v if isinstance(v, list) else [v] if v else [])]


def wl(name):
    return '[[%s]]' % name


def note_list(root, folder, glob='*.md'):
    d = Path(root) / folder
    for p in sorted(d.glob(glob)) if d.exists() else []:
        yield p, load(p.read_bytes().decode('utf-8'))[0]


def topic_tree(root):
    """Subdomain → domain from the topics folder."""
    return {p.stem: (refs(d.get('parent')) or [T('opinion_overview_no_domain')])[0]
            for p, d in note_list(root, FOLDER_VALUE('topics')) if d.get('kind') == NAMES.field('kind', 'subdomain', 'topic')}


def collect(root=ROOT):
    root = Path(root)
    actors = {p.stem: (folder, p) for folder in ACTOR_FOLDERS for p, _ in note_list(root, folder)}
    owner = bank_schema.owner(root)
    owner_ref = next((p.stem for f in (FOLDER_VALUE('people'),) for p, d in note_list(root, f) if d.get('id') == owner), None)
    source_items = {p.stem: d for p, d in note_list(root, FOLDER_VALUE('sources'), '*/*.md') if d.get('type') == 'source'}
    opinion_list = []
    for p, d in note_list(root, FOLDER_VALUE('opinions')):
        if d.get('type') != 'opinion':
            continue
        src = refs(d.get('sources'))
        goal_note = [goal_value(x) for x in (d.get('sources') or [])]
        date_text = source_items.get(src[0], {}).get('published') if src else None
        opinion_list.append(dict(name=p.stem, kind=KIND.get(d.get('kind'), d.get('kind') or _KIND_LABELS['opinion'].lower()),
                               by=[b for b in refs(d.get('by')) if b in actors], topics=refs(d.get('topics')),
                               source=('[[%s|%s]]' % (goal_note[0], src[0]) if goal_note[0] != src[0] else wl(src[0])) if src else None, date=None if str(date_text) in ('None', UNKNOWN) else str(date_text),
                               endorsed=ENDORSED.get(d.get('endorsement'))))
    own_items = [p.stem for p, d in note_list(root, FOLDER_VALUE('own_words')) if d.get('type') == 'own_words']
    return actors, owner_ref, opinion_list, own_items, topic_tree(root)


def line_text(h, with_sender=True):
    part_list = [h['kind']]
    if h['endorsed']:
        part_list.append(T('nav_endorsed', endorsement=h['endorsed']))
    if with_sender and h['by']:
        part_list.append(', '.join(wl(b) for b in h['by']))
    if h['source']:
        part_list.append(T('nav_source', source=h['source'] + (' (%s)' % h['date'] if h['date'] else '')))
    return '- %s – %s' % (wl(h['name']), ' · '.join(part_list))


def by_topic(hs, tree, with_sender=True, level_number='###'):
    group_list = collections.defaultdict(list)
    for h in hs:
        group_list[(h['topics'] or [T('nav_no_topic')])[0]].append(h)
    result_out = []
    for topic_name in sorted(group_list, key=lambda e: (e not in tree, tree.get(e, ''), e)):  # topics without a domain last
        result_out += ['', '%s %s' % (level_number, wl(topic_name) if topic_name in tree else topic_name), '']
        result_out += [line_text(h, with_sender) for h in sorted(group_list[topic_name], key=lambda h: h['name'])]
    return result_out


def section_text(name_text, hs, tree, owner_ref, own_items):
    result_out = [OPINIONS, '', T('opinion_overview_section_intro', generated=GENERATED_BLOCK, n=len(hs))]
    if name_text == owner_ref:
        result_out += ['', '### ' + NAMES.labels('type')['own_words'], ''] + ([('- ' + wl(e)) for e in own_items] or [T('opinion_overview_none_yet')])
        result_out += ['', T('opinion_overview_reflections', folder=FOLDER_VALUE('own_words'), kind=NAMES.field('kind', 'reflection', 'own_words'))]
    result_out += by_topic(hs, tree, with_sender=False) if hs else ['', T('opinion_overview_no_opinions')]
    return '\n'.join(result_out)


def page_part(actors, owner_ref, opinion_list, own_items, tree, date_text=None):
    per_actor = collections.Counter(b for h in opinion_list for b in h['by'])
    mine = [h for h in opinion_list if owner_ref in h['by']]
    result_out = [T('opinion_overview_page_count', generated=GENERATED_BLOCK, n=len(opinion_list), senders=len(per_actor)), '']
    result_out += ['## ' + NAMES.heading('my_opinions'), '']
    result_out += [T('opinion_overview_mine_intro', owner=wl(owner_ref)) if owner_ref else T('opinion_overview_no_owner')]
    result_out += by_topic(mine, tree, with_sender=False) if mine else ['', T('opinion_overview_none_yet')]
    result_out += ['', '## ' + T('opinion_overview_top_senders'), '', T('opinion_overview_senders_table'), '| --- | --- | ---: |']
    category_name = {FOLDER_VALUE('people'): T('overviews_kind_person'), FOLDER_VALUE('organizations'): T('overviews_kind_organization')}
    result_out += ['| %s | %s | %d |' % (wl(n), category_name[actors[n][0]], c) for n, c in sorted(per_actor.items(), key=lambda x: (-x[1], x[0]))[:40]]
    if len(per_actor) > 40:
        result_out += ['', T('opinion_overview_more_senders', n=len(per_actor) - 40)]
    without_items = [h for h in opinion_list if not h['by']]
    result_out += ['', '## ' + T('opinion_overview_all_by_topic')]
    domain_groups = collections.defaultdict(list)
    without_domain = T('opinion_overview_no_domain')
    for h in opinion_list:
        domain_groups[tree.get((h['topics'] or [T('nav_no_topic')])[0], without_domain)].append(h)
    for dom in sorted(domain_groups, key=lambda d: (d == without_domain, d)):
        result_out += ['', '### ' + (wl(dom) if dom != without_domain else dom)] + by_topic(domain_groups[dom], tree, level_number='####')
    if without_items:
        result_out += ['', '## ' + T('opinion_overview_no_sender'), ''] + [line_text(h) for h in without_items]
    return '\n'.join(result_out)


def _section_re():
    """Regexes for the generated section and page lines, built from the same texts that write them."""
    before_value, after_value = T('generated_by', script='\x00').split('\x00')
    gen = re.escape(before_value) + r'00-System/scripts/opinion_overview\.py' + re.escape(after_value)
    a, rest = T('opinion_overview_page_count', generated='\x00', n='\x01', senders='\x02').split('\x00')
    b, c = rest.split('\x01')
    return (re.compile(r'(?m)^' + re.escape(OPINIONS) + r'\n\n' + gen),
            re.compile(r'(?m)^' + re.escape(a) + gen + re.escape(b) + r'\d+ ' + re.escape(c.split()[0])))


PERSON_SECTION, PAGE_SECTION = _section_re()


def inserted(text, body):
    """Write the section without visible markers. The person section runs from »## Opinions« with the
    generated line to the next »## «; on the overview page it runs from the generated line to the end."""
    body = body.strip()
    if body.startswith(OPINIONS):
        m = PERSON_SECTION.search(text)
        if not m:
            return text.rstrip() + '\n\n' + body + '\n'
        rest = text[m.end():]
        n = re.search(r'(?m)^## ', rest)
        return text[:m.start()] + body + '\n' + ('\n' + rest[n.start():] if n else '')
    m = PAGE_SECTION.search(text)
    return (text[:m.start()] if m else text.rstrip() + '\n\n') + body + '\n'


def removed_items(text):
    m = PERSON_SECTION.search(text)
    if not m:
        return text
    rest = text[m.end():]
    n = re.search(r'(?m)^## ', rest)
    return (text[:m.start()].rstrip() + '\n' + ('\n' + rest[n.start():] if n else '')).rstrip() + '\n'


def plan(root=ROOT, date_text=None):
    """What each file should contain: {path: new text} for the files that must change."""
    import datetime
    root = Path(root)
    actors, owner_ref, opinion_list, own_items, tree = collect(root)
    pr = collections.defaultdict(list)
    for h in opinion_list:
        for b in h['by']:
            pr[b].append(h)
    change_map = {}
    for name_text, (_, p) in actors.items():
        text = p.read_text(encoding='utf-8')
        if re.search(r'(?m)^' + re.escape('## ' + NAMES.heading('navigation')) + '$', text):
            continue  # notes with navigation (navigation.py) show the opinions in their Statements section
        if pr.get(name_text) or name_text == owner_ref:
            new_item = inserted(text, section_text(name_text, pr.get(name_text, []), tree, owner_ref, own_items))
        elif PERSON_SECTION.search(text):
            new_item = removed_items(text)
        else:
            continue
        if new_item != text:
            change_map[p] = new_item
    op = root / OVERVIEW_PATH
    old_text = op.read_text(encoding='utf-8') if op.exists() else HEADER.format(id=bank_schema.page_id(NAMES.file('overview_opinions')), date_text=date_text or datetime.date.today().isoformat(), title_text=NAMES.file('overview_opinions'), origin=NAMES.value('values', 'agent', 'origin'),
                                                               method=NAMES.value('values', 'generated', 'method'))
    new_item = inserted(old_text, page_part(actors, owner_ref, opinion_list, own_items, tree, date_text))
    if new_item != (op.read_text(encoding='utf-8') if op.exists() else None):
        change_map[op] = new_item
    return change_map


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--check', action='store_true', help='write nothing; exit 1 if anything is out of date')
    a = ap.parse_args()
    change_map = plan(ROOT)
    if a.check:
        print(json.dumps({'not_up_to_date': sorted(p.relative_to(ROOT).as_posix() for p in change_map)}, ensure_ascii=False, indent=1))
        sys.exit(1 if change_map else 0)
    for p, text in change_map.items():
        p.parent.mkdir(parents=True, exist_ok=True)  # the overviews folder does not exist in a new bank or a test bank
        p.write_text(text, encoding='utf-8')
    print(json.dumps({'written': len(change_map)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
