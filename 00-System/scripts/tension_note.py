#!/usr/bin/env python3
"""Create new candidate tensions between two existing statements, so id and front matter are written by the tool.

Run from the bank's root:
    python3 00-System/scripts/tension_note.py spec.json [--apply]

Everything is checked before anything is written; if one entry fails, nothing is written. Without --apply it is a dry run.
The two sides must already exist as notes (run statements.py first for sides from a new source). The tool writes only
the new tension and the generated navigation of the notes that show it; the sides' own text and metadata are not changed.
A contribution to an existing tension is not made here: statements.py adds it from a relation to the tension.

spec.json:
  {"actor": "actor.json", "date": "YYYY-MM-DD",
   "tensions": [
     {"title": "…", "kind": "<a kind for tension in types.json>", "between": ["Statement A", "Statement B"],
      "topics": ["Subdomain"], "text": "what is at stake, and who says what", "why": "why the two sides conflict"}]}
  between is exactly two different statements (claim, first_principle or opinion), given by note title.
  topics are 1–3 subdomains from Theme structure, taken from the two sides; left out, they are taken from the sides in
  turn, the first topic of each side first. domains are derived from the topics.
  kind follows the test in Ontology: a contradiction stands between two descriptive statements, and a disagreement has
  at least one opinion or advice as a side. The tool refuses a kind the sides' types cannot carry.
  text becomes the tension's body text; why goes in ai_history as the reason for the creation.
  A pair that already has a tension, in either order, is refused with the name of that tension.
  -h or --help shows this text.
"""
import json, sys, unicodedata
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder, value and text names in the bank's language (bank_schema)
T = NAMES.text
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / '00-System/scripts'))
from note_io import load_note, note_bytes, actor_event, slug
from source_paths import invalid_filename_chars

TENSIONS = NAMES.folder('tensions')
STATEMENT_FOLDERS = [NAMES.folder(k) for k in ('claims', 'opinions', 'first_principles')]


def link(x):
    return '[[%s]]' % x


def stem(value):
    """The note name a wikilink in front matter points to."""
    return str(value).strip().strip('[]').split('|')[0].split('#')[0].split('/')[-1]


def is_owner_note(d):
    return d.get('origin') == NAMES.field('origin', 'own') or bool(d.get('endorsement')) or d.get('type') == 'own_words'


def statements_by_name(root):
    """Stem → path of the statement notes a tension can stand between."""
    out = {}
    for f in STATEMENT_FOLDERS:
        if (root / f).exists():
            for p in sorted((root / f).rglob('*.md')):
                out.setdefault(p.stem, p)
    return out


def existing_pairs(root):
    """The two sides of every tension in the bank → the tension's path, so the same pair is not created twice."""
    out = {}
    folder = root / TENSIONS
    for p in sorted(folder.rglob('*.md')) if folder.exists() else []:
        try:
            d = load_note(p)[0]
        except (ValueError, OSError):
            continue
        if d.get('type') == 'tension':
            out.setdefault(frozenset(stem(x) for x in d.get('between') or []), p)
    return out


def file_names(root):
    """File name → path for every note in the bank, compared as the validator does (NFC, case-insensitive)."""
    from source_paths import bank_files
    out = {}
    for p in bank_files(root, '*.md'):
        out.setdefault(unicodedata.normalize('NFC', p.name).casefold(), p)
    return out


def topics_from_sides(sides):
    """Up to three subdomains taken from the two sides in turn, the first topic of each side first."""
    lists = [[stem(t) for t in d.get('topics') or []] for d in sides]
    out = []
    for i in range(max((len(x) for x in lists), default=0)):
        for x in lists:
            if i < len(x) and x[i] not in out:
                out.append(x[i])
    return out[:3]


def kind_error(kind_name, side_types):
    """Error text when the sides' types cannot carry the kind (Ontology, "Tensions"), else None."""
    opinions = [t for t in side_types if t == 'opinion']
    if kind_name == NAMES.field('kind', 'contradiction', 'tension') and opinions:
        return 'kind %s stands between two descriptive statements, and a side is an opinion or advice; use %s' % (
            kind_name, NAMES.field('kind', 'disagreement', 'tension'))
    if kind_name == NAMES.field('kind', 'disagreement', 'tension') and not opinions:
        return 'kind %s needs an opinion or advice as at least one side; use %s or %s' % (
            kind_name, NAMES.field('kind', 'contradiction', 'tension'), NAMES.field('kind', 'dilemma', 'tension'))
    return None


def check_results(root, spec):
    """Return (errors, plans). Nothing is written."""
    t = bank_schema.types(root)  # values in the bank's language
    kinds, allowed = t['kinds'].get('tension', []), t['relations']['between']['to']
    known = statements_by_name(root)
    pairs = existing_pairs(root)
    taken = file_names(root)
    from classify_notes import subdomains
    topic_names = subdomains(root) if (root / NAMES.folder('topics')).exists() else {}
    problems_found, plans = [], []
    entries = spec.get('tensions') or []
    if not entries:
        problems_found.append('the specification has no tensions')
    title_list = [e.get('title') for e in entries]
    for n, e in enumerate(entries, 1):
        pre = 'tension %d: ' % n
        title = str(e.get('title') or '').strip()
        for k in ('title', 'kind', 'text', 'why'):
            if not str(e.get(k) or '').strip():
                problems_found.append(pre + 'missing %s' % k)
        if not title:
            continue
        if title_list.count(e.get('title')) > 1:
            problems_found.append(pre + 'title %r appears more than once' % title)
        if invalid_filename_chars(title):
            problems_found.append(pre + 'title must not contain %s (file names on Windows); rephrase, e.g. with a comma or dash' % ' '.join(invalid_filename_chars(title)))
        if e.get('kind') not in kinds:
            problems_found.append(pre + 'invalid kind %r; allowed: %s' % (e.get('kind'), ', '.join(kinds)))
        between = e.get('between')
        if not isinstance(between, list) or len(between) != 2 or len(set(between)) != 2:
            problems_found.append(pre + 'between must be exactly two different statements'); continue
        missing = [x for x in between if x not in known]
        if missing:
            problems_found += [pre + 'side does not exist as a statement note: %s' % x for x in missing]; continue
        sides = [load_note(known[x])[0] for x in between]
        problems_found += [pre + 'invalid type for a side: %s (%s); allowed: %s' % (d.get('type'), x, ', '.join(allowed))
                           for x, d in zip(between, sides) if d.get('type') not in allowed]
        if e.get('kind') in kinds and kind_error(e['kind'], [d.get('type') for d in sides]):
            problems_found.append(pre + kind_error(e['kind'], [d.get('type') for d in sides]))
        same_pair = pairs.get(frozenset(between))
        if same_pair is not None:
            problems_found.append(pre + 'the two sides already have a tension: %s; triage it or add a contribution instead' % same_pair.relative_to(root).as_posix())
        topics = e.get('topics') if e.get('topics') is not None else topics_from_sides(sides)
        problems_found += [pre + 'topic is not a subdomain in Theme structure: %s' % x for x in topics if x not in topic_names]
        if not 1 <= len(topics) <= 3 or len(set(topics)) != len(topics):
            problems_found.append(pre + 'topics must have 1–3 different subdomains')
        path = root / TENSIONS / (title + '.md')
        same_name = taken.get(unicodedata.normalize('NFC', title + '.md').casefold())
        if same_name is not None:
            # links and the navigation find a note by its file name alone, so the name must be free in every folder.
            problems_found.append(pre + 'another note already has this file name: %s; choose another title' % same_name.relative_to(root).as_posix())
        domains = list(dict.fromkeys(topic_names[x]['domain'] for x in topics if x in topic_names))
        plans.append(dict(entry=e, title=title, path=path, between=between, sides=sides, topics=topics, domains=domains,
                          owner_sides=[x for x, d in zip(between, sides) if is_owner_note(d)]))
    return problems_found, plans


def side_text(name, d):
    """A side as the creation's scope names it: type, title and senders."""
    senders = ', '.join(stem(b) for b in d.get('by') or []) or T('statement_unknown_sender')
    return '%s %s (%s)' % (d.get('type'), name, senders)


def build_tension(plan, actor, date):
    """The new tension as bytes: front matter with id, sides, status candidate and one ai_history entry, then title and text."""
    e = plan['entry']
    nid = 'tension-' + slug(plan['title'])
    first, second = (side_text(x, d) for x, d in zip(plan['between'], plan['sides']))
    d = dict(id=nid, type='tension', origin='agent', method=NAMES.field('method', 'generated'), created=date, updated=date,
             domains=plan['domains'], topics=[link(x) for x in plan['topics']], kind=e['kind'],
             between=[link(x) for x in plan['between']], status=NAMES.field('status', 'candidate', 'tension'))
    scope = T('tension_scope_created', first_side=first, second_side=second, why_text=' '.join(str(e['why']).split()))
    d['ai_history'] = [actor_event(actor, nid, date, [scope], action=term('relations'))]
    return note_bytes(d, '# %s\n\n%s\n' % (plan['title'], str(e['text']).strip()))


def main():
    if len(sys.argv) == 1 or sys.argv[1] in ('-h', '--help'):
        print(__doc__.strip()); sys.exit(0 if len(sys.argv) > 1 else 1)
    apply = '--apply' in sys.argv
    args = [a for a in sys.argv[1:] if a != '--apply']
    if len(args) != 1:
        sys.exit(__doc__)
    spec = json.loads(Path(args[0]).read_text(encoding='utf-8'))
    actor = json.loads(Path(spec['actor']).read_text(encoding='utf-8'))
    problems_found, plans = check_results(ROOT, spec)
    if problems_found:
        print('\n'.join(problems_found)); sys.exit(1)
    result_out = [(p['path'], build_tension(p, actor, spec['date'])) for p in plans]
    for p in plans:
        print(term('new'), p['path'].relative_to(ROOT).as_posix())
        for x in p['owner_sides']:
            print("a side is the owner's note, which is not changed; show the tension to the owner: %s" % x)
    if apply:
        for path, data in result_out:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        import navigation
        bank = navigation.Bank(ROOT)
        written = [path for path, _ in result_out]
        for path in written + [q for q in navigation.affected(bank, written) if q not in written]:
            # Only the file the navigation itself knows under this name is written.
            text_value = navigation.own_text(bank, path)
            if text_value is not None:
                path.write_text(text_value, encoding='utf-8')
            elif path.stem in bank.nodes:
                print('navigation not written (another note has the same file name): %s' % path.relative_to(ROOT).as_posix())
    print('applied' if apply else 'dry run')


if __name__ == '__main__':
    main()
