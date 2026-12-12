#!/usr/bin/env python3
"""Project overview: active and paused projects by kind with goal, next step, pieces, conversations and last change.

  python3 00-System/scripts/project_overview.py           # write 02-Overviews/Project overview.md
  python3 00-System/scripts/project_overview.py --check   # write nothing; report whether the page is up to date (exit 1)

The page is generated entirely from front matter (one project per folder in 36-Projects/; finished projects are
archived in 99-Archive/Projects/). browse_overviews.py writes it together with the other overviews, and validate.py warns when it is not
up to date. Conversations are counted from both homes, the project folder and 34-Conversations/, via part_of. See 00-System/Project folders.md.
Python and PyYAML only.
"""
import argparse, collections, json, re, sys
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
T = NAMES.text  # sentences for the generated page, in the content language
UNKNOWN = NAMES.field('marker', 'unknown')  # the unknown marker in the bank's language
FOLDER_VALUE = NAMES.folder

sys.path.insert(0, str(Path(__file__).resolve().parent))
import navigation as nav
from navigation import Bank

ROOT = nav.ROOT
SIDE = FOLDER_VALUE('overviews') + '/' + NAMES.file('overview_projects') + '.md'
KIND_LABELS = [(NAMES.field('kind', k, 'project'), T('project_overview_kind_' + k)) for k in ('text', 'dialogue', 'bank', 'experiment')] + [(None, T('project_overview_kind_none'))]
ACTIVE, PAUSED = NAMES.field('status', 'active', 'project'), NAMES.field('status', 'paused', 'project')
OPEN_STATUSES = (ACTIVE, PAUSED)


def field_name(d, k):
    v = re.sub(r'\s+', ' ', str(d.get(k) or '')).strip()
    return '' if v in ('', UNKNOWN, 'None') else v


def date_text(d):
    return str(d.get('updated') or d.get('created') or '')[:10]


def project_rows(bank):
    """The lines of the overview: a table by kind and a section per open project, most recently updated first."""
    ps = [s for s, (p, d) in bank.nodes.items() if d.get('type') == 'project' and p.is_relative_to(bank.root / FOLDER_VALUE('projects'))]
    open_items = [s for s in ps if bank.d(s).get('status') in OPEN_STATUSES]
    closed = sorted(s for s in ps if s not in open_items)
    active_items = sum(bank.d(s).get('status') == ACTIVE for s in open_items)
    result_out = [nav.START + ' · **' + T('overviews_overview_label') + '** · ' + T('project_overview_typeline', active=active_items, paused=len(open_items) - active_items),
          T('project_overview_intro', folder=FOLDER_VALUE('projects')), '']
    pr = collections.defaultdict(list)
    for s in open_items:
        pr[bank.d(s).get('kind')].append(s)
    result_out += [T('project_overview_table'), '| --- | ---: | ---: |']
    for k, name_text in KIND_LABELS:
        if pr.get(k):
            result_out.append('| %s | %d | %d |' % (name_text, sum(bank.d(s).get('status') == ACTIVE for s in pr[k]), sum(bank.d(s).get('status') == PAUSED for s in pr[k])))
    result_out.append('')
    for k, name_text in KIND_LABELS:
        if not pr.get(k):
            continue
        result_out += ['## %s (%d)' % (name_text, len(pr[k])), '']
        for s in sorted(pr[k], key=lambda s: (date_text(bank.d(s)), s), reverse=True):
            d = bank.d(s)
            result_out += ['### %s · %s · %s' % (bank.link(s), d.get('status'), T('project_overview_updated', date=date_text(d) or UNKNOWN)), '']
            for label, k2 in ((NAMES.heading('goal'), 'goal'), (NAMES.heading('next_step'), 'next_step'), (T('nav_where_it_stands'), 'paused_at')):
                if field_name(d, k2):
                    result_out.append('- **%s:** %s' % (label, field_name(d, k2)))
            writings = sorted(x for x in bank.incoming['part_of'].get(s, []) if bank.d(x).get('type') == 'piece')
            if writings:
                result_out.append('- **%s:** ' % T('nav_pieces') + ', '.join('%s (%s)' % (bank.link(x), nav.STATUS_TEXT.get(bank.d(x).get('status'), bank.d(x).get('status') or T('project_overview_no_status'))) for x in writings))
            logs = sorted((x for x in bank.incoming['part_of'].get(s, []) if bank.d(x).get('type') == 'conversation'), key=lambda x: (date_text(bank.d(x)), x), reverse=True)
            if logs:
                result_out.append('- **%s:** %s' % (T('nav_conversations'), T('project_overview_conversations', n=len(logs), link=bank.link(logs[0]), date=date_text(bank.d(logs[0])) or T('project_overview_unknown_date'))))
            result_out.append('')
    if closed:
        result_out += ['## ' + T('project_overview_closed', n=len(closed)), '',
               T('project_overview_closed_note', folder=FOLDER_VALUE('archive') + '/' + NAMES.sub('archived_projects')), '']
        result_out += ['- %s · %s · %s' % (bank.link(s), bank.d(s).get('status'), T('project_overview_updated', date=date_text(bank.d(s)) or UNKNOWN)) for s in closed] + ['']
    return result_out


def main():
    import browse_overviews  # the page is written by the shared overview block, so header and check are the same for all overviews
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    bank = Bank(ROOT)
    p = ROOT / SIDE
    text_value = browse_overviews.writings(ROOT, bank)[p]
    up_to_date = p.exists() and p.read_text(encoding='utf-8') == text_value
    if a.check:
        print(json.dumps({'not_up_to_date': [] if up_to_date else [SIDE]}, ensure_ascii=False))
        sys.exit(0 if up_to_date else 1)
    if not up_to_date:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text_value, encoding='utf-8')
    print(json.dumps({'written': 0 if up_to_date else 1}, ensure_ascii=False))


if __name__ == '__main__':
    main()
