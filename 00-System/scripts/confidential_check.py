#!/usr/bin/env python3
"""List what a piece on its way out draws on that is marked confidential, and the people it names.

  python3 00-System/scripts/confidential_check.py --piece <piece.md>

The whole bank is confidential. `confidential: true` on a note says more: also in a piece the owner publishes, the note
may only be used as the lesson in the owner's own words, with no name, no quote and nothing that identifies the person
or the case. `confidential_reasons` says why, and so who can lift the mark: a named person without consent, given in
confidence, a third party, harm, or private.

The result lists
- `marked`: every marked note the piece links to, and every marked note one step behind a linked note (its `sources`,
  `by` and `authors`), with the reasons and the way there (`via`),
- `people`: every person note the piece links to or whose name or alias stands in its text, the owner excepted, and
  whether that note is marked,
- `review`: the piece's `confidential_review`, the owner's approval after having seen the list (a text with a wikilink
  to the conversation, like `approval_reference`).

Exit code 1 when the piece is ready or published, draws on a marked note and has no `confidential_review`; validate.py
has the same rule. The script finds links and names; it cannot find a reworded detail that identifies someone, so the
text must still be read against each marked note. It changes nothing. Python and PyYAML only.
"""
from pathlib import Path
import argparse, json, re, sys, unicodedata
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bank_schema
from note_io import load
from source_paths import resolve_link

ROOT = Path(__file__).resolve().parents[2]
LINK = re.compile(r'\[\[([^\]\n]+)\]\]')
BEHIND = ('sources', 'by', 'authors')


def links(text):
    return list(dict.fromkeys(m.split('|')[0].split('#')[0].strip() for m in LINK.findall(text)))


def note(path):
    try:
        return load(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}, ''


def findings(root, piece):
    """What the piece draws on: (marked, people, data of the piece)."""
    root, piece = Path(root).resolve(), Path(piece).resolve()
    names = bank_schema.names(root)
    text = piece.read_text(encoding='utf-8')
    data, body = load(text)
    owner = bank_schema.owner(root)
    seen, marked, linked_people = {}, [], {}

    def look(target, current, via):
        p = resolve_link(root, target, current)
        if p is None or not Path(p).is_file() or Path(p).resolve() == piece:
            return None
        p = Path(p).resolve()
        if p in seen:
            return p
        d, _ = note(p)
        seen[p] = d
        rel = p.relative_to(root).as_posix()
        if d.get('confidential') is True:
            marked.append(dict(note=rel, type=d.get('type'), reasons=list(d.get('confidential_reasons') or []), via=via))
        if d.get('type') == 'person' and d.get('id') != owner:
            linked_people[p] = via
        return p

    for target in links(text):
        p = look(target, piece, 'linked')
        if p is None:
            continue
        d = seen[p]
        for key in BEHIND:
            for behind in links(' '.join(map(str, d.get(key) or [])) if isinstance(d.get(key), list) else str(d.get(key) or '')):
                look(behind, p, '%s of %s' % (key, p.stem))

    # People named in the text without a link: the name or an alias of a person note, as a whole word.
    plain = unicodedata.normalize('NFC', LINK.sub(' ', body))
    people = [dict(name=p.stem, note=p.relative_to(root).as_posix(), how=via, marked=seen[p].get('confidential') is True)
              for p, via in linked_people.items()]
    folder = root / names.folder('people')
    for p in sorted(folder.glob('*.md')) if folder.is_dir() else []:
        if p.resolve() in linked_people:
            continue
        d, _ = note(p)
        if d.get('id') == owner:
            continue
        labels = [p.stem] + [str(a) for a in (d.get('aliases') or [])]
        hit = next((l for l in labels if len(l) >= 4 and re.search(r'(?<!\w)%s(?!\w)' % re.escape(unicodedata.normalize('NFC', l)), plain)), None)
        if hit:
            people.append(dict(name=hit, note=p.relative_to(root).as_posix(), how='named in the text', marked=d.get('confidential') is True))
            if d.get('confidential') is True and not any(m['note'] == p.relative_to(root).as_posix() for m in marked):
                marked.append(dict(note=p.relative_to(root).as_posix(), type='person', reasons=list(d.get('confidential_reasons') or []), via='named in the text'))
    return marked, people, data


def on_its_way_out(root, data):
    """Whether the piece is ready or published."""
    N = bank_schema.names(root)
    return data.get('status') in (N.field('status', 'ready', 'piece'), N.field('status', 'published', 'piece'))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--piece', required=True, type=Path)
    ap.add_argument('--root', type=Path, default=ROOT)
    a = ap.parse_args()
    root = a.root.resolve()
    piece = a.piece if a.piece.is_absolute() else (Path.cwd() / a.piece)
    if not piece.is_file():
        sys.exit('no such file: %s' % a.piece)
    marked, people, data = findings(root, piece)
    if data.get('type') != 'piece':
        sys.exit('not a piece: %s' % a.piece)
    review = data.get('confidential_review')
    stop = bool(marked) and on_its_way_out(root, data) and not review
    print(json.dumps(dict(piece=piece.resolve().relative_to(root).as_posix(), status=data.get('status'), marked=marked, people=people,
                          review=review, ok=not stop), ensure_ascii=False, indent=1))
    sys.exit(1 if stop else 0)


if __name__ == '__main__':
    main()
