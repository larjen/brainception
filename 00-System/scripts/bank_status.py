#!/usr/bin/env python3
"""What is the bank missing now? One combined status for the owner's question. Changes nothing.

The answer has five parts, so active queues are not mixed with decisions and known leftovers:

  queues         work the agent can take now: the source queue, source check by check depth, the check-depth queue
                 (used statements below context), duplicates, candidate tensions and the inbox.
                 Read depth and check depth are shown next to source_check, which alone
                 does not say how thoroughly something was checked.
  for_owner      what only the owner can decide: agent-confirmed tensions, proposals in the improvement
                 register, the owner's own and endorsed notes and the monthly clean-up (empty-trash),
                 which is reported as due after 30 days
  leftovers      the known leftovers listed on the curation status page
  improvements   open items in the improvement register (candidates, proposed and approved items)
  purpose        the purpose's layers (the status table in Purpose) with numbers from the notes, ideas
                 and pieces, and the sources' metadata gaps: without URL, without date and with a URL that several
                 sources share. Bad PDF pages are only in the full check.

  python3 00-System/scripts/bank_status.py           # quick status (about 20 s) with the latest full check
  python3 00-System/scripts/bank_status.py --full    # also run validate.py and the preparation check (about 40 s)

`--full` runs the two checks with the role validate from 00-System/scripts/local_env.py, because the PDF check without
that environment reports false unreadable sources. The result is saved in
.local/cache/bank-status-full.json with commit and time. The quick status shows it as
`latest_checks` and marks it as stale when the bank has new commits or uncommitted changes since.
Only Python and PyYAML.
"""
import argparse, collections, datetime, functools, json, re, subprocess, sys
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
UNKNOWN = NAMES.field('marker', 'unknown')  # the marker for unknown in the bank's language
FOLDER_VALUE = NAMES.folder

sys.path.insert(0, str(Path(__file__).resolve().parent))
from note_io import load
from improvement_register import APPROVED, CANDIDATE, PROPOSED, STATUS_FIELD, parse as parse_register


def trash_status(root):
    """The clean-up's status, or None in a bank without the housekeeping module."""
    try:
        from empty_trash import status
    except ImportError:
        return None
    return status(root)

ROOT = Path(__file__).resolve().parents[2]
LOCALES = [bank_schema.locale(bank_schema.SYSTEM_ROOT, x) for x in bank_schema.available_locales(bank_schema.SYSTEM_ROOT)]
STATUS_PAGE = Path(bank_schema.BANK, NAMES.file('curation_status') + '.md')
PURPOSE = Path(bank_schema.BANK, 'Purpose.md')
REGISTER = Path(bank_schema.BANK, NAMES.file('improvements') + '.md')
OWNER_FOLDERS = [FOLDER_VALUE('claims'), FOLDER_VALUE('opinions'), FOLDER_VALUE('first_principles'), FOLDER_VALUE('own_words')]
OPEN_STATUSES = (CANDIDATE, PROPOSED, APPROVED)
# validate.py's warning lists with names that say what is missing. Broken wikilinks are errors, not warnings.
WARNINGS = {
    'relation_gaps': 'relations_without_reason_line',
    'citation_gaps': 'statements_without_bound_quote',
    'text_reference_warnings': 'text_citations_awaiting_recheck',
    'queue_warnings': 'source_queue_problems',
    'overview_warnings': 'opinion_overview_outdated',
    'project_warnings': 'projects_outside_project_folders',
}


def run_json(args, root=ROOT):
    """Run one of the bank's scripts and return its JSON from standard output. Exit code ≠ 0 is allowed
    (validate.py and queue_source.py --verify report problems that way), but the output must be JSON."""
    r = subprocess.run([sys.executable, *args], cwd=root, capture_output=True, text=True, encoding='utf-8')
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        raise SystemExit('%s did not return JSON (exit code %d): %s' % (' '.join(args), r.returncode, r.stderr.strip()[-500:]))


def owner_notes(root=ROOT):
    """Own and endorsed notes by type – the same rule traces.py uses to protect them."""
    c = collections.Counter()
    for folder in OWNER_FOLDERS:
        for d in frontmatter(root, folder):
            if d.get('origin') == NAMES.field('origin', 'own') or d.get('endorsement') or d.get('type') == 'own_words':
                c[d.get('type', UNKNOWN)] += 1
    return dict(sorted(c.items()))


def known_leftovers(root=ROOT):
    """The items under the heading for known leftovers on the status page, and when the page was counted."""
    p = Path(root) / STATUS_PAGE
    if not p.exists():
        return None, []
    text = p.read_text(encoding='utf-8')
    date_text = re.search(re.escape(NAMES.text('status_page_counted', date='@')).replace('@', r'(\d{4}-\d{2}-\d{2})'), text)
    sec = re.search(r'(?ms)^## ' + re.escape(NAMES.heading('known_leftovers')) + r'\n(.*?)(?=^## |\Z)', text)
    leftover_items = [re.sub(r'\s+', ' ', x).strip() for x in re.findall(r'(?ms)^- (.*?)(?=^- |\Z)', sec.group(1))] if sec else []
    return date_text.group(1) if date_text else None, leftover_items


def improvements(root=ROOT):
    """Open items in the improvement register, grouped by status."""
    p = Path(root) / REGISTER
    if not p.exists():
        return {}
    result_out = collections.defaultdict(list)
    for it in parse_register(p.read_text(encoding='utf-8')):
        s = it['fields'].get(STATUS_FIELD)
        if s in OPEN_STATUSES:
            result_out[s].append(dict(id=it['id'], title=it['title'], occurrences=len(it['occurrences'])))
    return {s: result_out[s] for s in OPEN_STATUSES if result_out[s]}


@functools.lru_cache(maxsize=None)
def _frontmatter(root, folder, glob):
    d = Path(root) / folder
    return tuple(load(p.read_bytes().decode('utf-8'))[0] for p in sorted(d.glob(glob))) if d.exists() else ()


def frontmatter(root, folder, glob='*.md'):
    """Front matter for the notes in a folder; each folder is read once per run."""
    return list(_frontmatter(str(root), folder, glob))


def is_own(d):
    return d.get('origin') == NAMES.field('origin', 'own') or bool(d.get('endorsement'))


def project_rows(root=ROOT):
    """The projects in 36-Projects/ (Project folders): status, open ones by kind, and closed ones not archived yet."""
    ps = [d for d in frontmatter(root, FOLDER_VALUE('projects'), '**/*.md') if d.get('type') == 'project']
    tally = lambda xs: dict(sorted(collections.Counter(xs).items()))
    return dict(by_status=tally(d.get('status') or term('none') for d in ps),
                open_by_kind=tally(d.get('kind') or 'no kind' for d in ps if d.get('status') in (NAMES.field('status', 'active', 'project'), NAMES.field('status', 'paused', 'project'))),
                finished_not_archived=[d.get('id') for d in ps if d.get('status') in (NAMES.field('status', 'completed', 'project'), NAMES.field('status', 'abandoned', 'project'))])


def purpose_layer(root=ROOT):
    """The layers in the status table in Purpose: layer and where it is found today.
    The table is read in every schema locale, because Purpose can be written in another language than the bank's names."""
    p = Path(root) / PURPOSE
    if not p.exists():
        return []
    sec = re.search(r'(?ms)^## (?:' + '|'.join(re.escape(x['headings']['purpose_status']) for x in LOCALES) + r')\n(.*?)(?=^## |\Z)', p.read_text(encoding='utf-8'))
    rows = re.findall(r'(?m)^\| *([^|]+?) *\| *([^|]+?) *\|$', sec.group(1)) if sec else []
    return [(a, b) for a, b in rows if not set(a) <= set('- ') and a.casefold() not in {x['texts']['purpose_layer_column'] for x in LOCALES}]


def source_metadata(source_items):
    """Sources without URL, without publication date and with a URL that several sources share (e.g. a general feed link)."""
    is_empty = lambda v: str(v) in (UNKNOWN, 'None', '')
    urls = collections.Counter(str(k['url']).strip().rstrip('/').lower() for k in source_items if not is_empty(k.get('url')))
    shared_urls = {u: n for u, n in urls.items() if n > 1}
    return dict(sources_without_url=sum(is_empty(k.get('url')) for k in source_items),
                sources_without_date=sum(is_empty(k.get('published')) for k in source_items),
                sources_with_shared_url=dict(count=sum(shared_urls.values()), urls=dict(sorted(shared_urls.items(), key=lambda x: -x[1]))))


def purpose(root=ROOT):
    """The purpose's layers with numbers from the notes. The numbers show how thinly a layer is covered; the text is Purpose's own."""
    # The source note lies at the top of the source's folder (Source folders); source_paths.source_notes is too slow here.
    source_items = [d for d in frontmatter(root, FOLDER_VALUE('sources'), '*/*.md') + frontmatter(root, FOLDER_VALUE('sources')) if d.get('type') == 'source']
    statement_list = [d for f in (FOLDER_VALUE('claims'), FOLDER_VALUE('opinions'), FOLDER_VALUE('first_principles')) for d in frontmatter(root, f)]
    status = lambda ds: dict(sorted(collections.Counter(d.get('status') or term('none') for d in ds).items()))
    own_items = owner_notes(root)
    number_map = {
        'reads': dict(sources=len(source_items), statements_from_sources=sum(not is_own(d) for d in statement_list)),
        'thinks': dict(own_and_endorsed_statements=sum(n for k, n in own_items.items() if k != 'own_words'),
                      own_words=own_items.get('own_words', 0)),
        'does': dict(projects=project_rows(root),
                    journal_entries=sum(d.get('kind') == NAMES.field('kind', 'journal', 'conversation') for d in frontmatter(root, FOLDER_VALUE('conversations') + '/' + NAMES.sub('journal')))),
    }
    layer_keys = {name: key for x in LOCALES for key, name in x['values']['purpose_layer'].items()}
    layer_rows = [dict(layer=a, today=b, numbers=number_map.get(layer_keys.get(a.casefold()), {})) for a, b in purpose_layer(root)]
    return dict(layer=layer_rows,
                ideas_and_pieces=dict(ideas=status(frontmatter(root, FOLDER_VALUE('ideas'), '**/*.md')),
                                      writings=status(frontmatter(root, FOLDER_VALUE('pieces'), '**/*.md'))),
                sources_metadata=source_metadata(source_items))


def queues(root=ROOT):
    k = run_json(['00-System/scripts/curation_queue.py'], root)
    candidate_next = run_json(['00-System/scripts/curation_queue.py', '--next', term('tensions'), '--limit', '20'], root) \
        if k[term('tensions')].get(NAMES.field('status', 'candidate', 'tension')) else []
    queue_rows = run_json(['00-System/scripts/queue_source.py', '--verify'], root)
    used_items = run_json(['00-System/scripts/curation_queue.py', '--next', term('check-depth'), '--limit', '5'], root) \
        if k.get(term('check-depth')) else []
    return dict(
        source_queue=dict(entries=queue_rows['in_queue'], problems=queue_rows['problems']),
        sources_awaiting_source_check=k[term('source-check')]['sources_waiting'],
        sources_by_read_depth=k[term('source-check')].get('sources_by_read_depth', {}),
        statements_by_check_depth=k[term('source-check')].get(term('check-depth'), {}),
        used_statements_in_context=dict(count=k.get(term('check-depth'), 0), first=[x['note'] for x in used_items]),
        statements_by_source_check=k[term('source-check')]['claims'],
        duplicate_candidates=k[term('duplicates')]['candidate_groups'],
        candidate_tensions=dict(count=k[term('tensions')].get(NAMES.field('status', 'candidate', 'tension'), 0), notes=[x['note'] for x in candidate_next]),
        inbox_without_source=k[term('inbox')],
    ), k[term('tensions')]


def full_check(root=ROOT):
    """validate.py and the preparation check with the PDF environment (00-System/scripts/local_env.py --run validate), at the same time."""
    from concurrent.futures import ThreadPoolExecutor
    via = ['00-System/scripts/local_env.py', '--run', 'validate', '--']
    with ThreadPoolExecutor(2) as ex:
        fv = ex.submit(run_json, via + ['00-System/scripts/validate.py'], root)
        fk = ex.submit(run_json, via + ['00-System/scripts/prepare_sources.py', '--check', '--all'], root)
        v, kl = fv.result(), fk.result()
    warning_list = {WARNINGS.get(k, k): len(x) for k, x in v.items() if isinstance(x, list) and k != 'errors' and x}
    broken = [e for e in v.get('errors', []) if 'broken wikilink' in e]
    return dict(validate=dict(errors=v.get('errors', []), broken_wikilinks=len(broken), warnings=warning_list),
                preparation=dict(sources=kl['sources'], result=kl['result'], items=kl['issues']))


def git(root, *args):
    import vcs
    return vcs.output(root, *args)


def full_cache(root=ROOT):
    from local_env import local_dir
    return local_dir(root) / 'cache' / term('bank-status-full.json')


def save_checks(root, check_results):
    """Save a full check with the commit and time it applies to."""
    f = full_cache(root); f.parent.mkdir(parents=True, exist_ok=True)
    data = dict(commit=git(root, 'rev-parse', 'HEAD'), clean=not git(root, 'status', '--porcelain'),
                timestamp=datetime.datetime.now().isoformat(timespec='seconds'), check_results=check_results)
    f.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')


def latest_checks(root=ROOT):
    """The latest saved full check, and whether the bank has changed since."""
    try:
        data = json.loads(full_cache(root).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return dict(exists=False, note='No full check saved; run with --full.')
    import vcs
    if not vcs.repository(root):
        # Without Git there is no commit to compare with, so a saved check cannot be shown to be current.
        return dict(exists=True, timestamp=data.get('timestamp'), commit=None, outdated=True, new_commits_since=None,
                    uncommitted_changes=None, check_results=data.get('check_results'),
                    note='The bank is not under Git, so whether it changed since the check is unknown; run with --full.')
    head = git(root, 'rev-parse', 'HEAD')
    new_items = git(root, 'rev-list', '--count', '%s..HEAD' % data['commit']) if data.get('commit') else None
    changed_paths = bool(git(root, 'status', '--porcelain'))
    outdated = data.get('commit') != head or changed_paths or not data.get('clean', True)
    return dict(exists=True, timestamp=data.get('timestamp'), commit=(data.get('commit') or '')[:9],
                outdated=outdated, new_commits_since=int(new_items) if new_items and new_items.isdigit() else None,
                uncommitted_changes=changed_paths, check_results=data.get('check_results'))


def status(root=ROOT, with_full=False):
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(2) as ex:
        check_text = ex.submit(full_check, root) if with_full else None  # the heavy checks run while the queues are counted
        purpose_result = ex.submit(purpose, root)  # the notes are read while the queue scripts run
        q, tension_queue = queues(root)
        check_results = check_text.result() if check_text else None
        purpose_result = purpose_result.result()
    date_text, leftover_items = known_leftovers(root)
    fb = improvements(root)
    result_out = dict(
        queues=q,
        for_owner=dict(
            agent_confirmed_tensions=tension_queue.get(NAMES.field('status', 'confirmed-by-agent', 'tension'), 0),
            proposed_rulings=[x['id'] for x in fb.get(PROPOSED, [])],
            own_and_endorsed_notes=owner_notes(root),
            cleanup=trash_status(root)),
        leftovers=dict(status_page_settled=date_text, known=leftover_items),
        improvements=fb,
        purpose=purpose_result)
    if with_full:
        result_out['check_results'] = check_results
        save_checks(root, result_out['check_results'])
    else:
        result_out['latest_checks'] = latest_checks(root)
    return result_out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--full', action='store_true', help='also run validate.py and the preparation check in the PDF environment')
    a = ap.parse_args()
    print(json.dumps(status(ROOT, a.full), ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
