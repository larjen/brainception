#!/usr/bin/env python3
"""Add the agent's counterpoint under the counterpoint heading (## Counterpoint) in a note the owner stands behind; append only.

The tool edits the note as plain text: one new ai_history entry at the end of the list, the date in `updated` and a
new paragraph at the end of the counterpoint section. Metadata is never re-dumped. Before anything is written, before
and after are compared line by line; any other change is rejected, so the owner's wording and frontmatter cannot be rewrapped.

  python3 00-System/scripts/counterpoint_note.py --note "<path>" --label "<source or sender>" --text-file counterpoint.md \
      --actor-file actor.json --date <YYYY-MM-DD> --scope "<what was added>" [--apply]

Without --apply only the change is shown.
"""
import argparse, datetime, difflib, json, re, sys
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
import yaml

ACTOR_FIELDS = ['agent', 'model', 'model_version', 'model_id', 'evidence', 'log']


def is_owner_note(meta):
    return meta.get('origin') == NAMES.field('origin', 'own') or bool(meta.get('endorsement')) or meta.get('type') == 'own_words'


def split(text):
    if not text.startswith('---\n'):
        raise ValueError('note has no frontmatter')
    end_at = text.index('\n---\n', 4)
    return text[4:end_at + 1], text[end_at + 5:]  # frontmatter with trailing newline, body


def event(actor, note_id, date_text, scope):
    if any(not isinstance(actor.get(k), str) or not actor[k].strip() for k in ACTOR_FIELDS):
        raise ValueError('actor requires ' + ', '.join(ACTOR_FIELDS))
    if not re.fullmatch(r'\[\[[^\[\]\n]+\]\]', actor['log']):
        raise ValueError('actor log must be a wikilink')
    return dict(date=date_text, action=term('counterpoint'), note_id=note_id, **{k: actor[k] for k in ACTOR_FIELDS}, scope=[scope])


def add(text, label, section_text, actor, date_text, scope):
    """Return the note with the counterpoint added. Touches only ai_history (new entry last), updated and the counterpoint section."""
    datetime.date.fromisoformat(date_text)
    front, body_offset = split(text)
    meta = yaml.safe_load(front) or {}
    if not is_owner_note(meta):
        raise ValueError('not a note the owner stands behind; use the ordinary tools')
    if not section_text.strip() or re.search(r'(?m)^#', section_text):
        raise ValueError('counterpoint must be text without headings')
    post = yaml.safe_dump([event(actor, meta['id'], date_text, scope)], allow_unicode=True, sort_keys=False, width=10**6)
    line_list = front.splitlines(keepends=True)
    if 'ai_history' in meta:
        i = next(n for n, l in enumerate(line_list) if l.startswith('ai_history:'))
        if line_list[i].strip() != 'ai_history:':
            raise ValueError('ai_history is not a block list')
        j = i + 1
        while j < len(line_list) and (line_list[j].startswith('- ') or line_list[j].startswith('  ')):
            j += 1
        line_list[j:j] = [post]
    else:
        line_list.append('ai_history:\n' + post)
    new_item = "updated: '%s'\n" % date_text
    idx = [n for n, l in enumerate(line_list) if l.startswith('updated:')]
    if idx:
        line_list[idx[0]] = new_item
    else:
        k = next((n + 1 for n, l in enumerate(line_list) if l.startswith('created:')), 0)
        line_list.insert(k, new_item)
    block_text = NAMES.text('counterpoint_label', date_text=date_text, label=label) + '\n\n%s\n' % section_text.strip()
    m = re.search(r'(?m)^## ' + re.escape(NAMES.heading('counterpoint')) + r'[ \t]*$', body_offset)
    if m:
        nxt = re.search(r'(?m)^## ', body_offset[m.end():])
        end_at = m.end() + nxt.start() if nxt else len(body_offset)
        before_value, after_value = body_offset[:end_at].rstrip('\n'), body_offset[end_at:]
        body_offset = before_value + '\n\n' + block_text + ('\n' + after_value if after_value else '')
    else:
        from navigation import before_navigation
        body_offset = before_navigation(body_offset, '## ' + NAMES.heading('counterpoint') + '\n\n' + block_text)
    return '---\n' + ''.join(line_list) + '---\n' + body_offset


def check_results(before_value, after_value):
    """Errors if after changes anything but: one new ai_history entry, updated and additions under the counterpoint heading."""
    problems_found = []
    fm0, fm1 = (yaml.safe_load(split(t)[0]) or {} for t in (before_value, after_value))
    for k in set(fm0) | set(fm1):
        if k in ('updated', 'ai_history'):
            continue
        if fm0.get(k) != fm1.get(k):
            problems_found.append('metadata changed: %s' % k)
    h0, h1 = fm0.get('ai_history') or [], fm1.get('ai_history') or []
    if h1[:len(h0)] != h0 or len(h1) != len(h0) + 1:
        problems_found.append('ai_history may only get one new entry at the end')
    a, b = before_value.splitlines(), after_value.splitlines()
    bag = re.compile(r'^## ' + re.escape(NAMES.heading('counterpoint')) + r'\s*$')
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == 'equal':
            continue
        if op == 'replace' and i2 - i1 == 1 and j2 - j1 == 1 and a[i1].startswith('updated:') and b[j1].startswith('updated:'):
            continue
        if op != 'insert':
            problems_found.append('line %d–%d changed or deleted: %r' % (i1 + 1, i2, a[i1][:60]))
            continue
        # additions to the body must be in the counterpoint section (or be a new counterpoint section at the end)
        body_start = b.index('---', 1) if '---' in b[1:] else 0
        if j1 > body_start:
            section_value = next((b[n] for n in range(j1 - 1, body_start, -1) if b[n].startswith('## ')), '')
            if not bag.match(section_value) and not any(bag.match(x) for x in b[j1:j2]):
                problems_found.append('addition outside %s at line %d' % (NAMES.heading('counterpoint'), j1 + 1))
    return problems_found


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for f in ['note', 'label', 'text-file', 'actor-file', 'date', 'scope']:
        ap.add_argument('--' + f, required=True)
    ap.add_argument('--apply', action='store_true')
    a = ap.parse_args()
    p = Path(a.note)
    before_value = p.read_text(encoding='utf-8')
    actor = json.loads(Path(a.actor_file).read_text(encoding='utf-8'))
    after_value = add(before_value, a.label, Path(a.text_file).read_text(encoding='utf-8'), actor, a.date, a.scope)
    problems_found = check_results(before_value, after_value)
    if problems_found:
        print('\n'.join(problems_found)); sys.exit(1)
    if a.apply:
        p.write_text(after_value, encoding='utf-8'); print('added', p)
    else:
        sys.stdout.writelines(difflib.unified_diff(before_value.splitlines(True), after_value.splitlines(True), str(p), str(p)))
        print('dry run')


if __name__ == '__main__':
    main()
