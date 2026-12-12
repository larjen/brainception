#!/usr/bin/env python3
"""Derive the owner's career from the career branch and write the overview 02-Overviews/Career overview.md.

The program knows only `owner` in 03-Bank/bank.json and the type registry. The overview is
output that nobody edits, and it is rebuilt after each change to the career branch. It shows:

- positions in time order with organisation, roles, employment basis and seniority with rank;
- competences split into practised (shown in a result or a deliverable in one of the owner's positions, `demonstrated_in`)
  and studied only (only `acquired_in` through an education or certification);
- results by impact area;
- educations and certifications with validity;
- the career terms by kind (roles, seniorities, employment bases, industries, deliverable types, impact areas, competence areas,
  degrees) with how many notes point to each term, so the owner can see what the terms gather.

  python3 00-System/scripts/career_overview.py [--date YYYY-MM-DD] [--check]

Python and PyYAML only.
"""
import argparse, collections, datetime, json, re, sys
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
T = NAMES.text  # sentences for the generated page, in the content language
REL = NAMES.labels('relation')  # relation display words, e.g. REL['at_organization']
UNKNOWN = NAMES.field('marker', 'unknown')  # the unknown marker in the bank's language
FOLDER_VALUE = NAMES.folder

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / '00-System/scripts'))
from note_io import load as load_note
from validate import TERM_FOLDERS

OUT = FOLDER_VALUE('overviews') + '/' + NAMES.file('overview_career') + '.md'  # the overviews have their own folder
CAREER = ('position', 'deliverable', 'result', 'competence', 'education', 'certification', 'recommendation', 'record', 'career_term')
HEADER = """---
id: {id}
type: system
origin: {origin}
method: {method}
created: '{created}'
updated: '{date_text}'
---
# {title_text}

[[README|{start}]] · **{label}** · {number_map}

{intro}

"""


def stem(ref):
    return re.sub(r'^\[\[|\]\]$', '', str(ref)).split('|')[0].split('/')[-1].removesuffix('.md')


def as_list(v):
    return v if isinstance(v, list) else [v] if v else []


class Branch:
    def __init__(self, root):
        self.root = Path(root)
        self.owner_id = bank_schema.owner(root)
        self.nodes = {}
        self.owner_ref = None
        for folder in (FOLDER_VALUE('career'), FOLDER_VALUE('people'), FOLDER_VALUE('organizations'), FOLDER_VALUE('topics')):
            for p in sorted((root / folder).rglob('*.md') if folder == FOLDER_VALUE('career') else (root / folder).glob('*.md')):
                d = load_note(p.read_text(encoding='utf-8'))[0]
                if d.get('id') == self.owner_id:
                    self.owner_ref = p.stem
                if folder == FOLDER_VALUE('career') and d.get('type') not in CAREER:
                    continue
                self.nodes[p.stem] = d
        if not self.owner_ref:
            raise SystemExit("the owner's person note does not exist: " + self.owner_id)
        self.incoming = collections.defaultdict(lambda: collections.defaultdict(list))
        for s, d in self.nodes.items():
            for field_name, v in d.items():
                if isinstance(v, list) and v and all(isinstance(x, str) and x.startswith('[[') for x in v):
                    for x in v:
                        self.incoming[field_name][stem(x)].append(s)

    def of_kind(self, kind_name):
        return sorted((s for s, d in self.nodes.items() if d.get('type') == kind_name), key=lambda s: (str(self.nodes[s].get('date_start') or self.nodes[s].get('at_date') or ''), s))

    def owned_by_owner(self, kind_name):
        return [s for s in self.of_kind(kind_name) if self.owner_ref in [stem(x) for x in as_list(self.nodes[s].get('held_by'))]]

    def d(self, s):
        return self.nodes.get(s, {})

    def link(self, s):
        return '[[%s]]' % s

    def name_list(self, s, field_name):
        return [stem(x) for x in as_list(self.d(s).get(field_name)) if stem(x) in self.nodes]

    def period(self, s):
        d = self.d(s)
        start = str(d.get('date_start') or '')[:7]
        end_date = str(d.get('date_end') or '')[:7]
        return '%s–%s' % (start or '?', end_date or T('nav_now')) if start or end_date else T('career_overview_no_date')


def position_list(g):
    result_out = []
    for s in g.owned_by_owner('position'):
        part_list = [g.period(s)]
        org = g.name_list(s, 'at_organization')
        if org:
            part_list.append(REL['at_organization'] + ' ' + ', '.join(g.link(o) for o in org))
        role_map = g.name_list(s, 'holds_role')
        if role_map:
            part_list.append(REL['holds_role'] + ': ' + ', '.join(g.link(r) for r in role_map))
        for n in g.name_list(s, 'at_seniority'):
            rank = g.d(n).get('rank')
            part_list.append(REL['at_seniority'] + ': %s%s' % (g.link(n), ' (%s)' % T('career_overview_rank', rank=rank) if rank is not None else ''))
        for n in g.name_list(s, 'employment_basis'):
            part_list.append(g.link(n))
        if g.d(s).get('time_share'):
            part_list.append(T('career_overview_time_share', share=g.d(s)['time_share']))
        result_out.append('- %s · %s' % (g.link(s), ' · '.join(part_list)))
    return result_out


def competence_notes(g):
    """Practised: shown in a result or a deliverable that belongs to one of the owner's positions or deliverables.
    Studied only: only learned through one of the owner's educations or certifications."""
    own_positions = set(g.owned_by_owner('position'))
    own_deliverables = set(g.owned_by_owner('deliverable')) | {s for s in g.of_kind('deliverable') if set(g.name_list(s, 'delivered_in')) & own_positions}
    own_results = {s for s in g.of_kind('result') if set(g.name_list(s, 'achieved_in')) & own_positions or set(g.name_list(s, 'outcome_of')) & own_deliverables}
    own_learning = set(g.owned_by_owner('education')) | set(g.owned_by_owner('certification'))
    practised_items, studied, without_items = {}, {}, []
    for k in g.of_kind('competence'):
        shown_items = [x for x in g.name_list(k, 'demonstrated_in') if x in own_results or x in own_deliverables]
        learned = [x for x in g.name_list(k, 'acquired_in') if x in own_learning]
        if shown_items:
            practised_items[k] = (shown_items, learned)
        elif learned:
            studied[k] = learned
        else:
            without_items.append(k)
    line_text = lambda k, xs, text_value: '- %s · %s %s' % (g.link(k), text_value, ', '.join(g.link(x) for x in xs))
    result_out = ['### ' + T('career_overview_practised', n=len(practised_items)), '', T('career_overview_practised_note'), '']
    result_out += [line_text(k, v[0], REL['demonstrated_in']) + (' · ' + T('career_overview_also_learned', relation=REL['acquired_in'], items=', '.join(g.link(x) for x in v[1])) if v[1] else '')
           for k, v in sorted(practised_items.items())] or [T('career_overview_none')]
    result_out += ['', '### ' + T('career_overview_studied', n=len(studied)), '', T('career_overview_studied_note'), '']
    result_out += [line_text(k, v, REL['acquired_in']) for k, v in sorted(studied.items())] or [T('career_overview_none')]
    if without_items:
        result_out += ['', '### ' + T('career_overview_unevidenced', n=len(without_items)), '', T('career_overview_unevidenced_note'), ''] + ['- ' + g.link(k) for k in without_items]
    return result_out, len(practised_items), len(studied)


def result_notes(g):
    own_items = set(g.owned_by_owner('position'))
    per_area = collections.defaultdict(list)
    for r in g.of_kind('result'):
        pos = [p for p in g.name_list(r, 'achieved_in') if p in own_items]
        if not pos:
            continue
        area_names = g.name_list(r, 'in_impact_area') or [T('career_overview_no_impact_area')]
        for o in area_names:
            per_area[o].append((r, pos))
    result_out = []
    for o in sorted(per_area, key=lambda x: (x == T('career_overview_no_impact_area'), x)):
        result_out += ['### %s (%d)' % (g.link(o) if o in g.nodes else o, len(per_area[o])), '']
        for r, pos in per_area[o]:
            d = g.d(r)
            part_list = [T('career_overview_in', items=', '.join(g.link(p) for p in pos))]
            if d.get('metric'):
                part_list.append(str(d['metric']))
            if d.get('evidence'):
                part_list.append(T('career_overview_known_as', evidence=str(d['evidence'])))
            result_out.append('- %s · %s' % (g.link(r), ' · '.join(part_list)))
        result_out.append('')
    return result_out, len({r for v in per_area.values() for r, _ in v})


def education_notes(g):
    result_out = []
    for s in g.owned_by_owner('education'):
        part_list = [g.period(s)] + [T('career_overview_at', link=g.link(o)) for o in g.name_list(s, 'studied_at')] + [REL['awarded_degree'] + ': ' + g.link(x) for x in g.name_list(s, 'awarded_degree')]
        result_out.append('- %s · %s' % (g.link(s), ' · '.join(part_list)))
    cert = []
    for s in g.owned_by_owner('certification'):
        d = g.d(s)
        valid_text = T('career_overview_valid_until', date=str(d['valid_until'])[:10]) if d.get('valid_until') else T('career_overview_no_expiry')
        part_list = [str(d.get('at_date') or T('career_overview_no_date'))[:10]] + [REL['issued_by'] + ' ' + g.link(o) for o in g.name_list(s, 'issued_by')] + [valid_text]
        cert.append('- %s · %s' % (g.link(s), ' · '.join(part_list)))
    return result_out, cert


# Singular and plural for the types that can point to a career term.
NUMBER = {k: tuple(v) for k, v in NAMES.labels('type_count').items()}
KIND_LABELS = NAMES.labels('career_term_plural')


def concept_list(g):
    """The career terms by kind with the number of notes that point to each term. Terms without references are marked
    as having none yet, so the owner can see what is still unused."""
    per_kind = collections.defaultdict(list)
    for s in g.of_kind('career_term'):
        per_kind[g.d(s).get('kind') or UNKNOWN].append(s)
    result_out, how_many = [], 0
    for kind, folder_value in TERM_FOLDERS.items():
        xs = per_kind.pop(kind, [])
        if not xs:
            continue
        how_many += len(xs)
        result_out += ['### %s (%d) · `%s/%s`' % (folder_value, len(xs), NAMES.career_folder('career_term'), folder_value), '']
        for s in sorted(xs):
            pointers = collections.Counter()
            for field_name in g.incoming:
                for source_item in g.incoming[field_name].get(s, []):
                    t = g.d(source_item).get('type')
                    if t in NUMBER:
                        pointers[t] += 1
            part_list = ['%d %s' % (n, NUMBER[t][0] if n == 1 else NUMBER[t][1]) for t, n in sorted(pointers.items(), key=lambda x: (-x[1], x[0]))] or [T('career_overview_no_references')]
            d = g.d(s)
            if d.get('rank') is not None:
                part_list.insert(0, T('career_overview_rank', rank=d['rank']))
            topic_names = [e for e in g.name_list(s, 'topics')]
            if topic_names:
                part_list.append(T('career_overview_topics', links=', '.join(g.link(e) for e in topic_names)))
            result_out.append('- %s · %s' % (g.link(s), ' · '.join(part_list)))
        result_out.append('')
    empty = [KIND_LABELS.get(k, k) for k in TERM_FOLDERS if k not in {g.d(s).get('kind') for s in g.of_kind('career_term')}]
    if empty:
        result_out += [T('career_overview_empty_kinds', kinds=', '.join(empty)), '']
    for kind, xs in per_kind.items():
        result_out += ['### ' + T('career_overview_unknown_kind', kind=kind, n=len(xs)), ''] + ['- ' + g.link(s) for s in sorted(xs)] + ['']
    return result_out, how_many


def text_value(root, date_text):
    g = Branch(Path(root))
    st = position_list(g)
    competences, n_practised, n_stud = competence_notes(g)
    res, n_results = result_notes(g)
    edu, cert = education_notes(g)
    terms_list, n_terms = concept_list(g)
    number_map = T('career_overview_counts', positions=len(st), practised=n_practised, studied=n_stud, results=n_results, educations=len(edu),
            certifications=len(cert), terms=n_terms)
    from browse_overviews import created_value  # the page keeps its creation date; a new page is created today
    header_text = HEADER.format(id=bank_schema.page_id(NAMES.file('overview_career')), date_text=date_text, number_map=number_map, title_text=NAMES.file('overview_career'), created=created_value(Path(root) / OUT), origin=NAMES.value('values', 'agent', 'origin'),
                         method=NAMES.value('values', 'generated', 'method'), start=T('nav_start_label'), label=T('overviews_overview_label'), intro=T('career_overview_intro', owner=g.owner_ref))
    result_out = [header_text.rstrip('\n'), '',
          '## ' + T('career_overview_my_positions'), '', T('career_overview_positions_note'), ''] + (st or [T('career_overview_no_positions')]) + ['',
          '## ' + T('career_overview_my_competences'), ''] + competences + ['',
          '## ' + T('career_overview_my_results'), '', T('career_overview_results_note'), ''] + (res or [T('career_overview_no_results'), '']) + [
          '## ' + T('career_overview_education_cert'), '', '### ' + T('career_overview_educations', n=len(edu)), ''] + (edu or [T('career_overview_none')]) + [
          '', '### ' + T('career_overview_certifications', n=len(cert)), ''] + (cert or [T('career_overview_none')]) + ['',
          '## ' + T('career_overview_my_terms'), '', T('career_overview_terms_note', folder=NAMES.career_folder('career_term')), ''] + (terms_list or [T('career_overview_no_terms'), ''])
    return '\n'.join(result_out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--date', default=datetime.date.today().isoformat()); ap.add_argument('--check', action='store_true')
    ap.add_argument('--root', default=str(ROOT))
    a = ap.parse_args(); root = Path(a.root); p = root / OUT
    new_item = text_value(root, a.date)
    if a.check:
        old_text = p.read_text(encoding='utf-8') if p.exists() else ''
        # the updated line does not count in the check
        strip = lambda t: re.sub(r"(?m)^updated: '.*'$", '', t)
        same_text = strip(old_text) == strip(new_item)
        print(json.dumps({'up_to_date': same_text, 'path': OUT}, ensure_ascii=False)); sys.exit(0 if same_text else 1)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(new_item, encoding='utf-8')
    print(json.dumps({'written': OUT, 'characters': len(new_item)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
