#!/usr/bin/env python3
"""Overview pages for sources, people and organisations, tensions and projects – entry points for browsing the bank.

  python3 00-System/scripts/browse_overviews.py           # write the four pages
  python3 00-System/scripts/browse_overviews.py --check   # write nothing; report pages that are out of date (exit 1)

The pages are generated entirely from front matter and use the same lines and rules as the navigation
(00-System/scripts/navigation.py): each link says what it leads to, and lists with more than 15 items are folded.
See 00-System/Navigation in body text.md. Python and PyYAML only.
"""
import argparse, collections, json, re, sys
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
T = NAMES.text  # sentences for the generated pages, in the content language
UNKNOWN = NAMES.field('marker', 'unknown')  # the unknown marker in the bank's language
FOLDER_VALUE = NAMES.folder

sys.path.insert(0, str(Path(__file__).resolve().parent))
import navigation as nav
import project_overview
from navigation import Bank, block_text, as_list, stem, SOURCE_KIND, STATUS, STATEMENT

ROOT = nav.ROOT
TITLES = {'sources': NAMES.file('overview_sources'), 'people': NAMES.file('overview_people'), term('tensions'): NAMES.file('overview_tensions'),
         'projects': NAMES.file('overview_projects')}  # page names in the bank's language
PAGE_PATTERN = {'sources': FOLDER_VALUE('overviews') + '/' + TITLES['sources'] + '.md', 'people': FOLDER_VALUE('overviews') + '/' + TITLES['people'] + '.md',
         term('tensions'): FOLDER_VALUE('overviews') + '/' + TITLES[term('tensions')] + '.md',
         'projects': project_overview.SIDE}
def created_value(path):
    """The page's own creation date when it exists, else today (a new bank)."""
    import datetime
    m = re.search(r"(?m)^created: '?(\d{4}-\d{2}-\d{2})", path.read_text(encoding='utf-8')) if path.exists() else None
    return m.group(1) if m else datetime.date.today().isoformat()


ORGANIZATION_KIND = NAMES.labels('organization_kind_plural')
HEADER = """---
id: {id}
type: system
origin: {origin}
method: {method}
created: '{created}'
updated: '{created}'
---
# {title_text}

"""


def domain_of(bank, s):
    """The first topic's domain – the same as the breadcrumb."""
    topic_names = [stem(x) for x in as_list(bank.d(s).get('topics'))]
    if topic_names and topic_names[0] in bank.parents:
        return bank.parents[topic_names[0]], topic_names[0]
    return (topic_names[0], None) if topic_names else (T('nav_no_topic'), None)


def grouped_by_domain(bank, nodes, line_text, heading_value='###'):
    """Group by domain and subdomain; each subdomain list is folded when it is long."""
    tree_map = collections.defaultdict(lambda: collections.defaultdict(list))
    for s in nodes:
        d, u = domain_of(bank, s)
        tree_map[d][u or ''].append(s)
    result_out = []
    for d in sorted(tree_map, key=lambda x: (x == T('nav_no_topic'), x)):
        n = sum(len(v) for v in tree_map[d].values())
        result_out += ['%s %s (%d)' % (heading_value, bank.link(d) if d in bank.nodes else d, n), '']
        for u in sorted(tree_map[d]):
            line_list = ['- ' + line_text(s) for s in tree_map[d][u]]
            result_out += [x.replace('### ', '#### ', 1) for x in block_text(bank.link(u) if u else T('overviews_no_subdomain'), line_list, 'fold')]
    return result_out


def type_line(text_value):
    return nav.START + ' · **' + T('overviews_overview_label') + '** · ' + text_value + '\n'


def source_items(bank):
    ks = [s for s, (_, d) in bank.nodes.items() if d.get('type') == 'source']
    sort_key = lambda s: (bank.date_text(s) or '', s)
    source_kinds = collections.Counter(SOURCE_KIND.get(bank.d(s).get('kind'), bank.d(s).get('kind') or T('nav_unknown_kind')) for s in ks)
    result_out = [type_line(T('overviews_sources_typeline', n=len(ks))), T('overviews_sources_intro'), '']
    result_out += ['## ' + T('overviews_kinds'), '', T('overviews_kinds_table'), '| --- | ---: |'] + ['| %s | %d |' % (a, n) for a, n in source_kinds.most_common()] + ['']
    newest = sorted((s for s in ks if bank.date_text(s)), key=sort_key, reverse=True)[:15]
    result_out += ['## ' + T('overviews_newest_sources'), ''] + ['- ' + bank.source_line(s) for s in newest] + ['']
    # Career sources are evidence behind career notes and are shown on their own, not under the topics.
    from source_paths import career_source
    career_sources = [s for s in ks if career_source(bank.d(s))]
    if career_sources:
        line_text = lambda s: bank.source_line(s) + ''.join(' · ' + T('overviews_evidence_for', link=bank.link(x)) for x in sorted(bank.incoming['sources'].get(s, []))[:3])
        career_sources_title = T('overviews_career_sources')
        result_out += block_text(career_sources_title, ['- ' + line_text(s) for s in sorted(career_sources, key=sort_key, reverse=True)], 'fold', how_many=len(career_sources))
        result_out = [x.replace('### ' + career_sources_title, '## ' + career_sources_title, 1) for x in result_out]
    result_out += ['## ' + T('overviews_sources_by_topic'), '']
    result_out += grouped_by_domain(bank, sorted((s for s in ks if s not in career_sources), key=sort_key, reverse=True), bank.source_line)
    return result_out


def people_rows(bank):
    number_map = {}
    for s, (_, d) in bank.nodes.items():
        if d.get('type') not in ('person', 'organization'):
            continue
        statement_list = [x for x in bank.incoming['by'].get(s, []) if bank.d(x).get('type') in STATEMENT]
        opinion_count = sum(1 for x in statement_list if bank.d(x).get('type') == 'opinion')
        source_items = {x for f in ('authors', 'publisher') for x in bank.incoming[f].get(s, []) if bank.d(x).get('type') == 'source'}
        number_map[s] = (len(statement_list), opinion_count, len(source_items))
    line_text = lambda s: '%s · %s' % (bank.link(s), ', '.join(x for x in (
        T('overviews_n_statements', n=number_map[s][0]) if number_map[s][0] else '', T('overviews_n_opinions', n=number_map[s][1]) if number_map[s][1] else '',
        T('overviews_n_sources', n=number_map[s][2]) if number_map[s][2] else '') if x) or T('overviews_mentioned'))
    pers = [s for s in number_map if bank.d(s).get('type') == 'person']
    orgs = [s for s in number_map if bank.d(s).get('type') == 'organization']
    result_out = [type_line(T('overviews_people_typeline', people=len(pers), orgs=len(orgs))),
          T('overviews_people_intro'), '']
    if bank.owner_ref:
        result_out += [T('overviews_owner_line', owner=bank.link(bank.owner_ref)), '']
    top = sorted(number_map, key=lambda s: (-(number_map[s][0] + number_map[s][2]), s))[:30]
    result_out += ['## ' + T('overviews_most_present'), '', T('overviews_people_table'), '| --- | --- | ---: | ---: | ---: |']
    result_out += ['| %s | %s | %d | %d | %d |' % (bank.link(s), T('overviews_kind_person') if s in pers else T('overviews_kind_organization'), *number_map[s]) for s in top] + ['']
    result_out += ['## ' + T('overviews_people_by_letter'), '']
    by_letter = collections.defaultdict(list)
    for s in sorted(pers, key=str.casefold):
        b = s[0].upper()
        by_letter[b if b.isalpha() else '#'].append(s)
    for b in sorted(by_letter):
        result_out += block_text(b, ['- ' + line_text(s) for s in by_letter[b]], 'fold')
    result_out += ['## ' + T('overviews_orgs_by_kind'), '']
    source_kinds = collections.defaultdict(list)
    for s in sorted(orgs, key=str.casefold):
        source_kinds[bank.d(s).get('kind') or UNKNOWN].append(s)
    for a in sorted(source_kinds, key=lambda a: (a == UNKNOWN, ORGANIZATION_KIND.get(a, a))):
        result_out += block_text(ORGANIZATION_KIND.get(a, a), ['- ' + line_text(s) for s in source_kinds[a]], 'fold')
    return result_out


def tension_list(bank):
    ts = [s for s, (_, d) in bank.nodes.items() if d.get('type') == 'tension']
    pr = collections.defaultdict(list)
    for s in ts:
        pr[bank.d(s).get('status')].append(s)
    result_out = [type_line(T('overviews_tensions_typeline', n=len(ts))),
          T('overviews_tensions_intro'), '']
    result_out += [T('overviews_tensions_table'), '| --- | ---: |'] + ['| %s | %d |' % (STATUS[st], len(pr[st])) for st in STATUS if pr.get(st)] + ['']
    S = lambda k: NAMES.field('status', k, 'tension')
    for st, text_value in ((S('confirmed'), T('overviews_confirmed_by_owner')), (S('confirmed-by-agent'), T('overviews_confirmed_by_agent')),
                      (S('candidate'), T('overviews_candidates')), (S('rejected'), T('overviews_rejected'))):
        if pr.get(st):
            result_out += ['## %s (%d)' % (text_value, len(pr[st])), ''] + grouped_by_domain(bank, sorted(pr[st]), bank.tension_line)
    return result_out


BUILDERS = {'sources': source_items, 'people': people_rows, term('tensions'): tension_list, 'projects': project_overview.project_rows}


def writings(root=ROOT, bank=None):
    bank = bank or Bank(root)
    result_out = {}
    for name_text, file_path in PAGE_PATTERN.items():
        line_list = BUILDERS[name_text](bank)
        while line_list and not line_list[-1]:
            line_list.pop()
        result_out[Path(root) / file_path] = HEADER.format(id=bank_schema.page_id(Path(file_path).stem), title_text=TITLES[name_text], created=created_value(Path(root) / file_path), origin=NAMES.value('values', 'agent', 'origin'),
                                            method=NAMES.value('values', 'generated', 'method')) + '\n'.join(line_list) + '\n'
    return result_out


def not_up_to_date(root=ROOT, bank=None):
    return [p.relative_to(root).as_posix() for p, t in writings(root, bank).items()
            if not p.exists() or p.read_text(encoding='utf-8') != t]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    if a.check:
        not_list = not_up_to_date(ROOT)
        print(json.dumps({'not_up_to_date': not_list}, ensure_ascii=False, indent=1))
        sys.exit(1 if not_list else 0)
    written_paths = 0
    for p, t in writings(ROOT).items():
        if not p.exists() or p.read_text(encoding='utf-8') != t:
            p.parent.mkdir(parents=True, exist_ok=True); p.write_text(t, encoding='utf-8'); written_paths += 1
    print(json.dumps({'written': written_paths}, ensure_ascii=False))


if __name__ == '__main__':
    main()
