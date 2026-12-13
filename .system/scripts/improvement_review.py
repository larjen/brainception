#!/usr/bin/env python3
"""Assessment basis for the skill improve-bank.

Gathers the register in 00-Settings/Improvements.md and the machine signals nobody has to remember to write:

  register        occurrences after a completion (relapse or new gap), candidates over the threshold, proposals awaiting the owner, approved items not done,
                  done items without an assessment of whether they work, and gaps that have reappeared after they were found to work
  topic_proposals  how often the topics the agent chose with classify_notes.py --apply differ from the script's suggestions
  missing_citations  checked statements without a bound citation (the validator's citation_gaps), grouped per source
  validator       warnings that have grown since the last saved measurement
  old_statuses    notes that have long stood as unprocessed, unresolved, candidate or with unknown read depth
  dialogue        statements used as evidence in dialogue logs but not checked
  model_change    with --model: if the model differs from the last saved measurement, shows the done items
                  marked as a model rule, and older items by kind as a rough filter

The script changes nothing in the bank. Only --save writes one measurement of the validator's warnings to
00-Settings/curation/improvement-signals.json, so the next run can see what grows.

  python3 .system/scripts/local_env.py --run validate -- .system/scripts/validate.py > <scratch>/validation.json
  python3 .system/scripts/improvement_review.py --validation <scratch>/validation.json [--save] [--json] [--days 14] [--model <model-id>]

Topic suggestions are computed with classify_notes.py's current keywords, not those that applied when the decision was made.
"""
import argparse, datetime, json, re, string, sys
from collections import Counter, defaultdict
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
UNKNOWN = NAMES.field('marker', 'unknown')  # the marker for unknown in the bank's language
FOLDER_VALUE = NAMES.folder
import yaml
import improvement_register as imp
import source_paths

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT = Path(term('00-Settings/curation/improvement-signals.json'))
STATEMENT = {FOLDER_VALUE('claims'): 'claim', FOLDER_VALUE('first_principles'): 'first_principle', FOLDER_VALUE('opinions'): 'opinion'}
OLD = {'status': (NAMES.field('status', 'unprocessed', 'source'), NAMES.field('status', 'unresolved', 'claim'), NAMES.field('status', 'candidate', 'tension')), 'read_depth': (UNKNOWN,)}
# The fixed words classify_notes.py writes into the ai_history scope after the topics (the text classify_scope).
CLASSIFIED = [lit for lit, _, _, _ in string.Formatter().parse(NAMES.text('classify_scope'))][1].strip(' –')
WIKILINK = re.compile(r'\[\[([^\]|#\n]+)')
Loader = getattr(yaml, 'CSafeLoader', yaml.SafeLoader)


def front(path):
    """Frontmatter and body; (None, text) without frontmatter or on invalid YAML."""
    text = path.read_text(encoding='utf-8')
    if not text.startswith('---\n'):
        return None, text
    parts = text.split('\n---', 1)
    if len(parts) < 2:
        return None, text
    try:
        data = yaml.load(parts[0][4:], Loader=Loader)
    except yaml.YAMLError:
        return None, text
    return (data if isinstance(data, dict) else None), parts[1].split('\n', 1)[-1]


def date_text(v):
    try:
        return datetime.date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


# --- register --------------------------------------------------------------------------------------------

def register(items):
    """The register's items sorted by what needs an assessment now."""
    def row(it):
        f = it['fields']
        return dict(id=it['id'], title=it['title'], kind=f.get(imp.KIND_FIELD), region=f.get(imp.AREA, '').replace('`', ''),
                    consequence=f.get(imp.CONSEQUENCE), status=f.get(imp.STATUS_FIELD), occurrences=len(it['occurrences']),
                    latest=max((d for d, _ in it['occurrences']), default=None))
    out = defaultdict(list)
    for it in items:
        st = it['fields'].get(imp.STATUS_FIELD); r = row(it)
        if it in imp.ready_items(items):
            out['ready'].append(r)
        elif st == imp.PROPOSED:
            out['awaiting_owner'].append(r)
        elif st == imp.APPROVED:
            out['approved_not_completed'].append(r)
        elif st == imp.DONE:
            m = imp.DECISION_LINES[imp.DONE].findall(it['decisions'])
            r['done'] = max(m) if m else None
            after_value = imp.after_fix(it)
            if after_value:  # the fix may not have worked; assess before anything else
                r['after_fix'] = len(after_value)
                out['relapse'].append(r)
                continue
            f = re.findall('(?m)^- ' + imp.pattern('improvement_line_done', date_text=imp.DATE_PATTERN, commit='[0-9a-f]+')
                           + imp.pattern('improvement_line_expected', expected_text='(.+)') + '$', it['decisions'])
            if f:  # what a later run must show before the item can be said to work
                r['expected'] = f[-1]
            b = re.findall('(?m)^- ' + imp.pattern('improvement_line_keep', date_text=imp.DATE_PATTERN, needed='(.+)') + '$', it['decisions'])
            if b:  # what the skill could already do and the fix must not have broken
                r['must_not_break'] = b[-1]
            out['completed_without_assessment'].append(r)
        elif st == imp.WORKS:
            m = imp.DECISION_LINES[imp.WORKS].findall(it['decisions'])
            if m and imp.after_fix(it):  # an assessment (assessed) after the occurrence takes the item out again
                r['works_since'] = max(m)
                out['reappeared'].append(r)
        elif st == imp.CANDIDATE:
            out['candidates_below_threshold'].append(r)
    rank = list(imp.THRESHOLD)  # traceability and correctness first, ergonomics last
    for k in out:
        out[k].sort(key=lambda r: (rank.index(r['consequence']) if r['consequence'] in rank else 99, -r['occurrences']))
    return dict(out)


# --- topic proposals ----------------------------------------------------------------------------------------

def topic_proposals(root):
    """Compare the agent's decisions from classify_notes.py --apply with the script's suggestions for the same note.

    »overruled«: none of the chosen topics is among the three suggestions. »reprioritised«: a suggestion was chosen,
    but not the script's first as the note's first topic. Notes where the script suggests nothing are counted separately."""
    sys.path.insert(0, str(root / '.system/scripts'))
    import classify_notes
    result_out = classify_notes.subdomains(root)
    number_map = defaultdict(Counter); example_list = []
    for kind_name, folder in classify_notes.SUBJECT_FOLDERS.items():
        paths = classify_notes.source_notes(root) if folder == FOLDER_VALUE('sources') else sorted((root / folder).glob('*.md'))
        for p in paths:
            d, body = front(p)
            if not d or not any(CLASSIFIED in str(s) for ev in d.get('ai_history') or [] if isinstance(ev, dict)
                                for s in ev.get('scope') or []):
                continue
            chosen = [str(t).strip("[]'") for t in d.get('topics') or []]
            chosen = [t for t in chosen if t in result_out]
            if not chosen:
                continue
            fs = classify_notes.suggestion_list(p.stem, classify_notes.reading_text(p, body), result_out)
            if not fs:
                outcome = term('no_suggestion')
            elif not set(chosen) & set(fs):
                outcome = term('overruled')
            elif chosen[0] != fs[0]:
                outcome = term('reprioritised')
            else:
                outcome = term('followed')
            number_map[kind_name][outcome] += 1
            if outcome == term('overruled') and len(example_list) < 8:
                example_list.append(dict(note=p.stem, chosen=chosen, suggestions=fs))
    in_total = sum((c for c in number_map.values()), Counter())
    assessed_count = sum(in_total[k] for k in (term('followed'), term('reprioritised'), term('overruled')))
    return dict(in_total=dict(in_total), per_type={k: dict(v) for k, v in number_map.items()},
                share_rejected=round(in_total[term('overruled')] / assessed_count, 3) if assessed_count else None, examples=example_list)


# --- validator ------------------------------------------------------------------------------------------

def warning_counts(v):
    """Count per warning group in a result from validate.py."""
    number_map = {k: len(v.get(k) or []) for k in ('errors', 'text_reference_warnings', 'citation_gaps', 'relation_gaps',
                                             'relation_gaps_older', 'block_reference_warnings',
                                             'premise_link_warnings', 'connection_section_warnings',
                                             'repeated_field_warnings',
                                             'queue_warnings', 'overview_warnings', 'topic_warnings', 'skill_warnings')}
    for k, n in (v.get('depth_warnings') or {}).items():
        number_map['depth: ' + k] = n
    return number_map


def validator_trend(current_value, history_rows):
    """Groups that have grown since the last measurement, and for how many measurements in a row."""
    if not history_rows:
        return dict(previous=None, grown=[], remark='no earlier measurement; run with --save to start')
    previous = history_rows[-1]
    grown = []
    for k, n in sorted(current_value.items()):
        f = previous['numbers'].get(k, 0)
        if n > f:
            streak = 1
            for a, b in zip(reversed(history_rows[:-1]), reversed(history_rows)):
                if b['numbers'].get(k, 0) > a['numbers'].get(k, 0):
                    streak += 1
                else:
                    break
            grown.append(dict(group=k, before=f, now=n, consecutive_measurements=streak))
    return dict(previous=previous['date'], grown=grown)


def missing_citations(root, v):
    """The validator's checked statements without text_citations, grouped per source."""
    per_source = Counter()
    for g in v.get('citation_gaps') or []:
        rel = g.split(': ', 1)[0]
        d, _ = front(root / rel) if (root / rel).exists() else (None, '')
        srcs = [str(s).strip('[]').split('|')[0] for s in (d or {}).get('sources') or []] or ['unknown source']
        for s in srcs:
            per_source[s] += 1
    return dict(in_total=len(v.get('citation_gaps') or []), per_source=per_source.most_common(10))


# --- old statuses -----------------------------------------------------------------------------------------

def old_statuses(root, today, days_value):
    """Subject notes not touched for at least `days_value` days that still carry a provisional value."""
    cutoff = today - datetime.timedelta(days=days_value)
    number_map = Counter(); oldest = defaultdict(list)
    for folder in [FOLDER_VALUE('sources'), FOLDER_VALUE('claims'), FOLDER_VALUE('tensions'), FOLDER_VALUE('opinions'), FOLDER_VALUE('first_principles'), FOLDER_VALUE('inbox')]:
        for p in (root / folder).rglob('*.md'):
            if ('/' + NAMES.sub('historic_notes') + '/') in p.as_posix() or source_paths.reading_path(p):  # every reading edition
                continue
            d, _ = front(p)
            if not d:
                continue
            for field_name, old_values in OLD.items():
                if str(d.get(field_name)) in old_values:
                    touched = date_text(d.get('updated')) or date_text(d.get('created'))
                    if touched and touched <= cutoff:
                        k = '%s %s: %s' % (d.get('type'), field_name, d.get(field_name))
                        number_map[k] += 1
                        oldest[k].append((touched.isoformat(), p.relative_to(root).as_posix()))
    return dict(cutoff=cutoff.isoformat(), numbers=dict(number_map.most_common()),
                oldest={k: [dict(touched=a, note=b) for a, b in sorted(v)[:3]] for k, v in oldest.items()})


# --- dialogue -------------------------------------------------------------------------------------------

def sparring_evidence(root):
    """Statements linked from dialogue logs (kind: dialogue or »dialogue« in the title) without source_check: checked."""
    statement_list = {}
    for folder, kind_name in STATEMENT.items():
        for p in (root / folder).glob('*.md'):
            statement_list[p.stem] = p
    logs = []
    for p in sorted(list((root / FOLDER_VALUE('conversations')).rglob('*.md')) + list((root / FOLDER_VALUE('projects')).rglob('*.md'))):  # dialogue logs have two homes (Project folders)
        d, body = front(p)
        if d and d.get('type') == 'conversation' and (d.get('kind') == NAMES.field('kind', 'dialogue', 'conversation') or NAMES.field('kind', 'dialogue', 'conversation') in p.stem.casefold()):
            logs.append((p, body))
    used_names = Counter(); source_items = defaultdict(set)
    for p, body in logs:
        for name_text in set(WIKILINK.findall(body)):
            name_text = name_text.strip()
            if name_text in statement_list:
                used_names[name_text] += 1; source_items[name_text].add(p.stem)
    unchecked = []
    for name_text, n in used_names.most_common():
        d, _ = front(statement_list[name_text])
        sc = (d or {}).get('source_check')
        if sc != NAMES.field('source_check', 'checked'):
            unchecked.append(dict(statement_list=name_text, source_check=sc, used_in=n, logs=sorted(source_items[name_text])[:3]))
    return dict(sparring_logs=len(logs), statements_used=len(used_names), unchecked_statements=unchecked[:15])


# --- combined -------------------------------------------------------------------------------------------

MODEL_KINDS = tuple(imp.CATEGORY[k] for k in ('wrong-instruction', 'bad-suggestion', 'quality-error', 'owner-correction'))


def model_change(items, history_rows, model):
    """special rules against one model's errors must be reviewed when the model changes. Marked items
    (the model rule line) are sure candidates; older items are found only by kind and must be read."""
    if not model:
        return dict(changed=False, remark='not checked; give --model <model-id>')
    previous = [m for m in history_rows if m.get('model')]
    if not previous:
        return dict(changed=False, model=model, remark='no earlier measurement with a model; save one with --save')
    from_value = previous[-1]
    if from_value['model'] == model:
        return dict(changed=False, model=model, previous=from_value['date'])
    marked, by_category = [], []
    for it in items:
        f = it['fields']
        if f.get(imp.STATUS_FIELD) not in (imp.DONE, imp.WORKS):
            continue
        r = dict(id=it['id'], title=it['title'], kind=f.get(imp.KIND_FIELD), region=f.get(imp.AREA, '').replace('`', ''))
        m = imp.MODEL_RULE.findall(it['decisions'])
        if m:
            if m[-1][1] != model:
                marked.append(dict(r, model=m[-1][1]))
        elif f.get(imp.KIND_FIELD) in MODEL_KINDS:
            by_category.append(r)
    return dict(changed=True, **{'from': from_value['model']}, to=model, previous=from_value['date'], marked=marked, by_category=by_category)


def assess(root=ROOT, validation_path=None, today=None, days_value=14, model=None):
    root = Path(root); today = today or datetime.date.today()
    items = imp.parse((root / imp.REGISTER).read_text(encoding='utf-8'))
    snap = root / SNAPSHOT
    history_rows = json.loads(snap.read_text(encoding='utf-8'))['measurements'] if snap.exists() else []
    history_rows = [m for m in history_rows if m['date'] < today.isoformat()]  # a measurement from today is replaced by --save
    out = dict(date=today.isoformat(), register=register(items), topic_proposals=topic_proposals(root),
               old_statuses=old_statuses(root, today, days_value), dialogue=sparring_evidence(root),
               model_change=model_change(items, history_rows, model))
    if validation_path is not None:
        number_map = warning_counts(validation_path)
        out['validator'] = dict(numbers=number_map, **validator_trend(number_map, history_rows))
        out['missing_citations'] = missing_citations(root, validation_path)
    else:
        out['validator'] = out['missing_citations'] = 'not measured; give --validation with a result from validate.py'
    return out


def save_measurement(root, today, number_map, keep_count=30, model=None):
    """Add today's measurement (replacing one from the same day) and keep the latest `keep_count`."""
    snap = Path(root) / SNAPSHOT
    data = json.loads(snap.read_text(encoding='utf-8')) if snap.exists() else {
        'description': 'Validator warnings per group, saved by .system/scripts/improvement_review.py --save.',
        'measurements': []}
    data['measurements'] = [m for m in data['measurements'] if m['date'] != today.isoformat()]
    data['measurements'].append(dict(date=today.isoformat(), numbers=number_map, **({'model': model} if model else {})))
    data['measurements'] = data['measurements'][-keep_count:]
    snap.parent.mkdir(parents=True, exist_ok=True)
    snap.write_text(json.dumps(data, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')


def text_value(r):
    """Short overview for the agent; the skill writes the recommendations themselves."""
    L = ['# Improvement signals %s' % r['date'], '', '## Register']
    name_list = dict(relapse='Occurrence after done (relapse or new gap)', ready='Ready to propose', reappeared='Reappeared after »%s«' % imp.WORKS,
                 awaiting_owner='Awaiting the owner', approved_not_completed='Approved, not done',
                 completed_without_assessment='Done, not assessed', candidates_below_threshold='Below the threshold')
    for k, name_text in name_list.items():
        rows = r['register'].get(k, [])
        L.append('- %s: %d' % (name_text, len(rows)))
        if k != 'candidates_below_threshold':
            L += ['  - %s %s (%s, %s, %d occurrences)' % (x['id'], x['title'], x['region'], x['consequence'], x['occurrences'])
                  for x in rows]
    e = r['topic_proposals']
    L += ['', '## Topic suggestions', '- %s; share overruled: %s' % (e['in_total'], e['share_rejected'])]
    L += ['  - %s: chosen %s, suggested %s' % (x['note'], x['chosen'], x['suggestions']) for x in e['examples'][:5]]
    L += ['', '## Validator']
    v = r['validator']
    if isinstance(v, str):
        L.append('- ' + v)
    else:
        L.append('- previous measurement: %s' % (v['previous'] or 'none'))
        L += ['  - %s: %d → %d (%d in a row)' % (x['group'], x['before'], x['now'], x['consecutive_measurements']) for x in v['grown']]
        if not v['grown']:
            L.append('  - nothing has grown' if v['previous'] else '  - ' + v['remark'])
        c = r['missing_citations']
        L.append('- citation gaps: %d' % c['in_total'])
        L += ['  - %s: %d' % (k, n) for k, n in c['per_source'][:5]]
    g = r['old_statuses']
    L += ['', '## Old statuses (not touched since %s)' % g['cutoff']]
    L += ['- %s: %d' % (k, n) for k, n in g['numbers'].items()] or ['- none']
    s = r['dialogue']
    L += ['', '## Sparring', '- %d sparring logs, %d statements used, %d unchecked'
          % (s['sparring_logs'], s['statements_used'], len(s['unchecked_statements']))]
    L += ['  - %s (%s, used %d times)' % (x['statement_list'], x['source_check'], x['used_in']) for x in s['unchecked_statements'][:5]]
    ms = r['model_change']
    L += ['', '## Model change']
    if not ms['changed']:
        L.append('- ' + (ms.get('remark') or 'same model as at the measurement %s (%s)' % (ms['previous'], ms['model'])))
    else:
        L.append('- %s → %s since the measurement %s' % (ms['from'], ms['to'], ms['previous']))
        L.append('- marked as model rule: %d' % len(ms['marked']))
        L += ['  - %s %s (%s, marked %s)' % (x['id'], x['title'], x['region'], x['model']) for x in ms['marked']]
        L.append('- older items by kind (rough filter, must be read): %d' % len(ms['by_category']))
        L += ['  - %s %s (%s, %s)' % (x['id'], x['title'], x['region'], x['kind']) for x in ms['by_category']]
    return '\n'.join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--root', type=Path, default=ROOT)
    ap.add_argument('--validation', type=Path, help='JSON result from validate.py')
    ap.add_argument('--days', type=int, default=14, help='how long a provisional value may stand (default 14)')
    ap.add_argument('--date', help="today's date (for tests)")
    ap.add_argument('--save', action='store_true', help="save the validator's warnings as a new measurement")
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--model', help='model id of the agent running the assessment; saved with --save')
    a = ap.parse_args()
    today = datetime.date.fromisoformat(a.date) if a.date else datetime.date.today()
    val = json.loads(a.validation.read_text(encoding='utf-8')) if a.validation else None
    if a.save and val is None:
        ap.error('--save requires --validation')
    r = assess(a.root, val, today, a.days, a.model)
    if a.save:
        save_measurement(a.root, today, r['validator']['numbers'], model=a.model)
    print(json.dumps(r, ensure_ascii=False, indent=1) if a.json else text_value(r))


if __name__ == '__main__':
    main()
