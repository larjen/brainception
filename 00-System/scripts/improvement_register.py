#!/usr/bin/env python3
"""The improvement register: one register for gaps and errors, which every skill reports through the
block log-improvement. The register never changes the bank; only the owner approves, and the validator checks
that no change is marked done without a quoted yes.

  python3 00-System/scripts/improvement_register.py new --category '<rule-gap>' --area prepare-source --consequence '<traceability>' \
      --title "…" --what "…" --proposal "…" --date 2026-11-05 --log "[[Log]]" [--text "…"]
  python3 00-System/scripts/improvement_register.py occurrence --id <id> --date 2026-11-06 --log "[[Log]]" --text "…"
  python3 00-System/scripts/improvement_register.py decision --id <id> --status '<approved>' --date 2026-11-06 --quote "…"
  python3 00-System/scripts/improvement_register.py decision --id <id> --status '<done>' --date 2026-11-06 --commit abc1234 \
      --expectation "what a later run must show for the fix to work" [--model-rule <model-id>] \
      [--keep "yes/no requirements about what the skill could already do; required when the area is a skill"]
  python3 00-System/scripts/improvement_register.py decision --id <id> --status '<works>' --date 2026-11-07 --log "[[Log]]" \
      --seen "what was actually seen in the later run"
  python3 00-System/scripts/improvement_register.py decision --id <id> --status '<reopened>' --date 2026-11-08 --quote "…"
  python3 00-System/scripts/improvement_register.py decision --id <id> --status '<assessed>' --date 2026-11-08 --seen "new gap, see <id>"
  python3 00-System/scripts/improvement_register.py list [--ready] [--area <skill or script>]

Every command checks the item it writes before anything is written. Text given on the command line is put on one
line; the owner's words in --quote keep their own quotation marks. <proposed> is set only on a candidate: an approved,
done or working item keeps its status (use <reopened> or <assessed> on a done or working item).

<reopened> sets a done item back to <candidate> on the owner's word when the fix did not work.
<assessed> changes no status: it says that the occurrences after the fix have been seen, and what they were.

Column names, section headings and decision lines of the register page come from `texts` in the locale files,
and the parser builds its patterns from the same texts.

Values in <…> are written in the bank's language; the keys and the words are under `values` in the locale file.
"""
import argparse, datetime, json, re, string, sys
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder, value and text names in the bank's language (bank_schema)
T = NAMES.text

ROOT = Path(__file__).resolve().parents[2]
REGISTER = Path(bank_schema.BANK, NAMES.file('improvements') + '.md')  # the page's name in the bank's language
# Kinds, consequences and statuses are values in the register and CLI choices, in the bank's language (bank_schema).
S = lambda key: NAMES.field('register_status', key)
CANDIDATE, PROPOSED, APPROVED, REJECTED = S('candidate'), S('proposed'), S('approved'), S('rejected')
DONE, WORKS, REOPENED_STATUS, ASSESSED_STATUS = S('done'), S('works'), S('reopened'), S('assessed')
CATEGORY = NAMES.data['values']['register_category']  # {key: name}
PREFIX = term('IMP')  # the register's id prefix in the bank's language
CATEGORIES = list(CATEGORY.values())
THRESHOLD = {NAMES.field('register_consequence', k): n for k, n in (
    ('traceability', 1), ('correctness', 1), ('owner-data', 1), ('owner-time', 2), ('agent-time', 2), ('ergonomics', 3))}
STATUS = [CANDIDATE, PROPOSED, APPROVED, REJECTED, DONE, WORKS]
# Column names and section headings of the register page.
KIND_FIELD, AREA, CONSEQUENCE, STATUS_FIELD = (T('improvement_col_' + k) for k in ('kind', 'area', 'consequence', 'status'))
OCCURRENCES, IMPROVEMENT_DECISIONS = T('improvement_occurrences'), NAMES.heading('decisions')
WIKI = r'\[\[[^\[\]\n]+\]\]'
DATE_PATTERN = r'\d{4}-\d{2}-\d{2}'
D = '(%s)' % DATE_PATTERN


def pattern(key, **rx):
    """Regex for a register line from its text: the literal parts escaped, each {field} replaced by rx[field]."""
    return ''.join(re.escape(lit) + (rx[f] if f else '') for lit, f, _, _ in string.Formatter().parse(T(key)))


def line_start(key):
    """The fixed start of a register line: the text before its first placeholder, e.g. the model rule line's."""
    return '- ' + T(key).split('{')[0].rstrip()


QUOTE = r'[^\n]+'  # the owner's words on one line; quotation marks inside them are the owner's and are kept
DECISION_LINES = {  # decision lines each status requires
    PROPOSED: re.compile('^- ' + pattern('improvement_line_proposed', date_text=D), re.M),
    APPROVED: re.compile('^- ' + pattern('improvement_line_approved', date_text=D, quote_text=QUOTE), re.M),
    REJECTED: re.compile('^- ' + pattern('improvement_line_rejected', date_text=D, quote_text=QUOTE), re.M),
    DONE: re.compile('^- ' + pattern('improvement_line_done', date_text=D, commit=r'[0-9a-f]{7,40}\b'), re.M),
    WORKS: re.compile('^- ' + pattern('improvement_line_works', date_text=D, log=WIKI), re.M),
}
# a completion says in advance what a later run must show, and the line that it works says what was seen.
# The requirement applies to decisions from the bank's rule_start 'improvement_expectation'; older lines are left untouched.
EXPECTED_PATTERN = re.compile('^- ' + pattern('improvement_line_done', date_text=D, commit='[0-9a-f]{7,40}') + pattern('improvement_line_expected', expected_text=r'\S'))
SET = re.compile('^- ' + pattern('improvement_line_works', date_text=D, log=WIKI) + pattern('improvement_line_seen', set=r'\S'))
# a fix that is a special rule against one model's behaviour is marked with the model's id,
# so improvement_review.py can show it when the model changes.
MODEL_RULE = re.compile('^- ' + pattern('improvement_line_model_rule', date_text=D, model=r'(\S+)') + '$', re.M)
# an item whose fix did not work is reopened only on the owner's word. The status requirements
# apply to the decisions after the latest reopening; the history before it stays.
REOPENED = re.compile('^- ' + pattern('improvement_line_reopened', date_text=D, quote_text=QUOTE), re.M)
ASSESSED = re.compile('^- ' + pattern('improvement_line_assessed', date_text=D, set=r'\S'), re.M)
# a fix to a skill says what it must not break: one to three yes/no requirements about what
# the skill could already do. Required for completions from rule_start 'improvement_keep' on items whose area is a skill.
PRESERVE = re.compile('^- ' + pattern('improvement_line_keep', date_text=D, needed=r'\S'), re.M)
REQUIREMENTS = {CANDIDATE: [], PROPOSED: [PROPOSED], APPROVED: [APPROVED], REJECTED: [REJECTED],
         DONE: [APPROVED, DONE], WORKS: [APPROVED, DONE, WORKS]}


def parse(text):
    """Return the register's items as dicts with id, title, fields, body, occurrences and decisions."""
    items = []
    for m in re.finditer(r'(?ms)^## (%s-\d{3}) – (.+?)\n(.*?)(?=^## %s-|\Z)' % (re.escape(PREFIX), re.escape(PREFIX)), text):
        body = m.group(3)
        fields = dict(re.findall(r'(?m)^\| ([^|]+?) \| (.*?) \|$', body))
        occ = re.search(r'(?ms)^### ' + re.escape(OCCURRENCES) + r'\n(.*?)(?=^### |\Z)', body)
        dec = re.search(r'(?ms)^### ' + re.escape(IMPROVEMENT_DECISIONS) + r'\n(.*?)(?=^### |\Z)', body)
        items.append(dict(id=m.group(1), title=m.group(2).strip(), fields=fields, body=body,
                          occurrences=re.findall(r'(?m)^- (%s): (.*)$' % DATE_PATTERN, occ.group(1)) if occ else [],
                          decisions=dec.group(1) if dec else ''))
    return items


def skill_names(root=None):
    return {p.parent.name for p in (Path(root or ROOT) / '.claude/skills').glob('*/SKILL.md')}


def validate_register(root=ROOT):
    """Errors in the improvement register. A missing register is no error."""
    p = Path(root) / REGISTER
    return validate_text(p.read_text(encoding='utf-8'), skill_names(root), root) if p.exists() else []


def validate_text(text, skills=(), root=ROOT):
    """Errors in the register's text."""
    errors = []; seen = set()
    require_from, preserve_from = bank_schema.rule_start(root, 'improvement_expectation'), bank_schema.rule_start(root, 'improvement_keep')
    for it in parse(text):
        pre = '%s %s: ' % (REGISTER.stem, it['id']); f = it['fields']
        if it['id'] in seen:
            errors.append(pre + 'the number appears twice')
        seen.add(it['id'])
        if f.get(KIND_FIELD) not in CATEGORIES:
            errors.append(pre + 'unknown kind %r' % f.get(KIND_FIELD))
        if f.get(CONSEQUENCE) not in THRESHOLD:
            errors.append(pre + 'unknown consequence %r' % f.get(CONSEQUENCE))
        if not f.get(AREA, '').strip():
            errors.append(pre + 'missing area')
        status = f.get(STATUS_FIELD)
        if status not in STATUS:
            errors.append(pre + 'unknown status %r' % status); continue
        if not it['occurrences']:
            errors.append(pre + 'missing dated occurrences')
        for date_text, text_value in it['occurrences']:
            if not re.search(WIKI, text_value):
                errors.append(pre + 'occurrence %s lacks a wikilink to a log' % date_text)
        all_decisions = it['decisions']; g = list(REOPENED.finditer(all_decisions))
        it = dict(it, decisions=all_decisions[g[-1].end():] if g else all_decisions)  # only the decisions after the latest reopening
        if g and not any(DECISION_LINES[DONE].search(all_decisions[:x.start()]) for x in g):
            errors.append(pre + 'is reopened without a completion before the reopening')
        for needed in REQUIREMENTS[status]:
            if not DECISION_LINES[needed].search(it['decisions']):
                errors.append(pre + 'status %s requires the line for %s under ### %s' % (status, needed, IMPROVEMENT_DECISIONS))
        if status != REJECTED and DECISION_LINES[REJECTED].search(it['decisions']) and status != CANDIDATE:
            errors.append(pre + 'is rejected by the owner but has status %s' % status)
        for needed, rx in DECISION_LINES.items():  # lines that do not fit the status are a sign of a skipped approval
            if needed in (DONE, WORKS) and rx.search(it['decisions']) and needed not in REQUIREMENTS[status]:
                errors.append(pre + 'has the line for %s, but status is %s' % (needed, status))
        for line_text in all_decisions.splitlines():  # expectation and observed outcome from require_from
            for name_text, rx, missing_items in ((DONE, EXPECTED_PATTERN, '»%s« (what a later run must show)' % T('improvement_line_expected', expected_text='…')),
                                      (WORKS, SET, '»%s« (what was seen)' % T('improvement_line_seen', set='…'))):
                m = DECISION_LINES[name_text].match(line_text)
                if m and m.group(1) >= require_from and not rx.match(line_text):
                    errors.append(pre + 'the line for %s %s lacks %s' % (name_text, m.group(1), missing_items))
            if line_text.startswith(line_start('improvement_line_model_rule')) and not MODEL_RULE.match(line_text):
                errors.append(pre + 'the model rule line must be »- %s«' % T('improvement_line_model_rule', date_text='<date>', model='<model-id>'))
        last = max((d for d in DECISION_LINES[DONE].findall(all_decisions)), default='')
        if (last >= preserve_from and set(re.findall(r'`([^`]+)`', f.get(AREA, ''))) & set(skills)
                and not any(d >= last for d in PRESERVE.findall(all_decisions))):
            errors.append(pre + 'the completion %s changes a skill and lacks the line »- %s«' % (last, T('improvement_line_keep', date_text='<date>', needed='…')))
        if MODEL_RULE.search(all_decisions) and not DECISION_LINES[DONE].search(all_decisions):
            errors.append(pre + 'has a model rule but no completion')
    for n in re.findall(r'(?m)^## (%s-\S*)' % re.escape(PREFIX), text):
        if not re.fullmatch(r'%s-\d{3}' % re.escape(PREFIX), n):
            errors.append('%s: invalid number %s' % (REGISTER.stem, n))
    return errors


def ready_items(items):
    """Candidates that have reached the threshold for their consequence and must be shown to the owner."""
    return [it for it in items if it['fields'].get(STATUS_FIELD) == CANDIDATE
            and len(it['occurrences']) >= THRESHOLD.get(it['fields'].get(CONSEQUENCE), 99)]


def _load():
    p = ROOT / REGISTER
    return p, p.read_text(encoding='utf-8')


def _find(text, nid):
    m = re.search(r'(?ms)^## %s – .*?(?=^## %s-|\Z)' % (re.escape(nid), re.escape(PREFIX)), text)
    if not m:
        sys.exit('%s does not exist' % nid)
    return m


def _touch(text, date_text):
    return re.sub(r"(?m)^updated: .*$", "updated: '%s'" % date_text, text, count=1)


def single_line(s):
    return ' '.join((s or '').split())


def _checked(text, nid):
    """Stop before writing when the item would not validate: the register is never left invalid for the next task."""
    errs = [e for e in validate_text(text, skill_names()) if nid in e]
    if errs:
        print('\n'.join(errs)); sys.exit(1)
    return text


def cmd_new(a):
    p, text = _load()
    if a.category not in CATEGORIES:
        sys.exit('unknown kind %r; one of: %s' % (a.category, ', '.join(CATEGORIES)))
    if a.consequence not in THRESHOLD:
        sys.exit('unknown consequence %r; one of: %s' % (a.consequence, ', '.join(THRESHOLD)))
    if not re.fullmatch(WIKI, a.log):
        sys.exit('--log must be a wikilink to the task\'s log, e.g. "[[Log]]"')
    for f in ('title', 'what', 'proposal', 'text'):
        setattr(a, f, single_line(getattr(a, f)))
    if not (a.title and a.what and a.proposal):
        sys.exit('--title, --what and --proposal must have text')
    nums = [int(x) for x in re.findall(r'(?m)^## %s-(\d{3})' % re.escape(PREFIX), text)]
    nid = '%s-%03d' % (PREFIX, max(nums, default=0) + 1)
    area_names = ', '.join('`%s`' % x.strip() for x in a.area.split(','))
    entry = ('\n## %s – %s\n\n| | |\n| --- | --- |\n| %s | %s |\n| %s | %s |\n| %s | %s |\n| %s | %s |\n\n'
             '**%s** %s\n\n**%s** %s\n\n### %s\n\n- %s: %s %s\n\n### %s\n\n'
             % (nid, a.title, KIND_FIELD, a.category, AREA, area_names, CONSEQUENCE, a.consequence, STATUS_FIELD, CANDIDATE, T('improvement_what_happened'), a.what,
                T('improvement_proposal'), a.proposal, OCCURRENCES, a.date, a.text or T('improvement_registered'), a.log, IMPROVEMENT_DECISIONS))
    p.write_text(_checked(_touch(text.rstrip() + '\n' + entry, a.date), nid), encoding='utf-8')
    print(nid)


def cmd_occurrence(a):
    p, text = _load(); m = _find(text, a.id)
    if not re.fullmatch(WIKI, a.log):
        sys.exit('--log must be a wikilink to the task\'s log, e.g. "[[Log]]"')
    a.text = single_line(a.text)
    if not a.text:
        sys.exit('--text must say what happened this time')
    block = m.group(0)
    new = re.sub(r'(?ms)(^### ' + re.escape(OCCURRENCES) + r'\n.*?)(\n*)(?=^### ' + re.escape(IMPROVEMENT_DECISIONS) + ')', lambda x: x.group(1).rstrip() + '\n- %s: %s %s\n\n' % (a.date, a.text, a.log), block, count=1)
    if new == block:
        sys.exit('%s has no section »### %s« before »### %s«; the occurrence cannot be placed' % (a.id, OCCURRENCES, IMPROVEMENT_DECISIONS))
    p.write_text(_checked(_touch(text[:m.start()] + new + text[m.end():], a.date), a.id), encoding='utf-8')
    print(a.id, 'occurrence', a.date)


def cmd_decision(a):
    p, text = _load(); m = _find(text, a.id)
    a.quote = single_line(a.quote)  # a line break in the owner's words becomes a space; nothing else is changed
    line = '- ' + {PROPOSED: lambda: T('improvement_line_proposed', date_text=a.date),
                   APPROVED: lambda: T('improvement_line_approved', date_text=a.date, quote_text=a.quote or ''),
                   REJECTED: lambda: T('improvement_line_rejected', date_text=a.date, quote_text=a.quote or ''),
                   DONE: lambda: T('improvement_line_done', date_text=a.date, commit=a.commit or '')
                   + (T('improvement_line_expected', expected_text=single_line(a.expectation)) if a.expectation else ''),
                   WORKS: lambda: T('improvement_line_works', date_text=a.date, log=a.log or '')
                   + (T('improvement_line_seen', set=single_line(a.seen)) if a.seen else ''),
                   REOPENED_STATUS: lambda: T('improvement_line_reopened', date_text=a.date, quote_text=a.quote or ''),
                   ASSESSED_STATUS: lambda: T('improvement_line_assessed', date_text=a.date, set=single_line(a.seen or ''))}[a.status]()
    current_value = dict(re.findall(r'(?m)^\| ([^|]+?) \| (.*?) \|$', m.group(0))).get(STATUS_FIELD)
    if a.status == PROPOSED and current_value not in (CANDIDATE, PROPOSED):
        # an approval or a completion must never be downgraded by showing the item to the owner again.
        sys.exit('%s is only set on a %s (status is %s); a %s or %s item is assessed with %s or reopened with %s, and a %s item is left as it is'
                 % (PROPOSED, CANDIDATE, current_value, DONE, WORKS, ASSESSED_STATUS, REOPENED_STATUS, APPROVED))
    if a.status in (REOPENED_STATUS, ASSESSED_STATUS) and current_value not in (DONE, WORKS):
        sys.exit('%s is only used on an item with status %s or %s (status is %s)' % (a.status, DONE, WORKS, current_value))
    if a.status == REOPENED_STATUS and not a.quote:
        sys.exit(REOPENED_STATUS + " requires the owner's words verbatim (--quote)")
    if a.status == ASSESSED_STATUS and not (a.seen or '').strip():
        sys.exit(ASSESSED_STATUS + ' requires --seen: what the occurrences after the completion were')
    if a.status in (APPROVED, REJECTED) and not a.quote:
        sys.exit("%s requires the owner's words verbatim (--quote)" % a.status)
    if a.status == DONE and not a.commit:
        sys.exit(DONE + ' requires --commit')
    if a.status == DONE and not (a.expectation or '').strip():
        sys.exit(DONE + ' requires --expectation: what a later run must show for the fix to work')
    if a.status == WORKS and not (a.seen or '').strip():
        sys.exit(WORKS + ' requires --seen: what was actually seen in the later run')
    if a.status == WORKS and not (a.log and re.fullmatch(WIKI, a.log)):
        sys.exit(WORKS + ' requires --log with a later log')
    if a.model_rule and (a.status != DONE or not re.fullmatch(r'\S+', a.model_rule)):
        sys.exit('--model-rule is only used with ' + DONE + ' and is a model id without spaces')
    if a.model_rule:
        line += '\n- ' + T('improvement_line_model_rule', date_text=a.date, model=a.model_rule)
    if a.keep and a.status != DONE:
        sys.exit('--keep is only used with ' + DONE)
    if a.keep:
        line += '\n- ' + T('improvement_line_keep', date_text=a.date, needed=single_line(a.keep))
    block = m.group(0).rstrip()
    block += ('\n\n' if block.endswith('### ' + IMPROVEMENT_DECISIONS) else '\n') + line + '\n\n'
    new_item = {REOPENED_STATUS: CANDIDATE, ASSESSED_STATUS: current_value}.get(a.status, a.status)
    block = re.sub(r'(?m)^\| ' + re.escape(STATUS_FIELD) + r' \| .* \|$', lambda _: '| %s | %s |' % (STATUS_FIELD, new_item), block, count=1)
    out = _touch(text[:m.start()] + block + text[m.end():].lstrip('\n'), a.date)
    errs = [e for e in validate_text(out, skill_names()) if a.id in e]
    if errs:  # nothing is written when the decision may not stand like this
        print('\n'.join(errs)); sys.exit(1)
    p.write_text(out, encoding='utf-8')
    print(a.id, a.status)


def after_fix(it):
    """Occurrences dated after the latest completion, works line or assessment."""
    dates = [d for rx in (DECISION_LINES[DONE], DECISION_LINES[WORKS], ASSESSED) for d in rx.findall(it['decisions'])]
    return [(d, t) for d, t in it['occurrences'] if d > max(dates)] if dates else []


def cmd_list(a):
    items = parse(_load()[1])
    rows = ready_items(items) if a.ready else items
    if a.area:  # the items for one skill or script, so the register need not be read by hand
        rows = [i for i in rows if a.area.strip('` ').casefold() in [x.casefold() for x in re.findall(r'`([^`]+)`', i['fields'].get(AREA, ''))]]
    print(json.dumps([dict(id=i['id'], title=i['title'], area=re.findall(r'`([^`]+)`', i['fields'].get(AREA, '')), kind=i['fields'].get(KIND_FIELD), consequence=i['fields'].get(CONSEQUENCE),
                           status=i['fields'].get(STATUS_FIELD), occurrences=len(i['occurrences'])) for i in rows], ensure_ascii=False, indent=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    n = sub.add_parser('new')
    for f in ['category', 'area', 'consequence', 'title', 'what', 'proposal', 'date', 'log']:
        n.add_argument('--' + f, required=True)
    n.add_argument('--text')
    o = sub.add_parser('occurrence')
    for f in ['id', 'date', 'log', 'text']:
        o.add_argument('--' + f, required=True)
    b = sub.add_parser('decision')
    b.add_argument('--id', required=True); b.add_argument('--status', required=True, choices=STATUS[1:] + [REOPENED_STATUS, ASSESSED_STATUS])
    b.add_argument('--date', required=True); b.add_argument('--quote'); b.add_argument('--commit'); b.add_argument('--log')
    b.add_argument('--expectation'); b.add_argument('--seen'); b.add_argument('--model-rule'); b.add_argument('--keep')
    l = sub.add_parser('list'); l.add_argument('--ready', action='store_true'); l.add_argument('--area', help='only items whose area names this skill or script')
    a = ap.parse_args()
    datetime.date.fromisoformat(getattr(a, 'date', '2000-01-01'))
    {'new': cmd_new, 'occurrence': cmd_occurrence, 'decision': cmd_decision, 'list': cmd_list}[a.cmd](a)


if __name__ == '__main__':
    main()
