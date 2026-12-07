"""Move active text citations when the verbatim quote is found again unambiguously; history is not rewritten."""
import argparse
import json
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
FOLDER_VALUE = NAMES.folder
import re
import unicodedata
from text_check import digest, quote_match
from source_paths import bank_files, resolve_link, reading_path
from pdf_contract import load_note, inspect_reading, blocks, FORMATS, citation_link, plain
from pdf_publish import actor_event, note_bytes, commit_files

LINK = re.compile(r'\[\[([^\]\n]+)\]\]')
ACTIVE_TYPES = {'claim', 'opinion', 'first_principle', 'tension', 'piece', 'idea', 'source',
                'project', 'person', 'organization', 'product', 'topic', 'own_words'}

def protected(data):
    return data.get('type') == 'own_words' or data.get('origin') == NAMES.field('origin', 'own') or bool(data.get('endorsement'))

def create_citation(control, reading_id, anchor, quote):
    citation = dict(reading_id=reading_id, anchor=anchor, quote=quote,
        reading_sha256=control['manifest']['reading_sha256'],
        source_sha256=control['manifest']['source_sha256'],
        review_sha256=control['review_sha256'], status=term('checked'))
    supplement = control['blocks'].get(anchor, {}).get('supplement')
    if supplement:  # the citation is also bound to the web supplement's version.
        citation.update(supplement_id=supplement['id'], supplement_sha256=supplement['sha256'])
    from pdf_contract import citation_errors
    errors = citation_errors(None, citation, {reading_id: control})
    if errors:
        raise ValueError('; '.join(errors))
    citation['page'] = control['blocks'][anchor]['page']
    return citation

def candidate_line(control, anchor, width=70):
    """One candidate block for a repeated quote: anchor, PDF page, length and how the block begins, so the right one can be
    chosen; a pull quote is usually the short block."""
    block = control['blocks'][anchor]
    start = ' '.join(block['plain'].split())
    return '%s (PDF page %s, %d characters, begins %r)' % (anchor, block['page'], len(start), start[:width] + ('…' if len(start) > width else ''))

def old_text(root, path, anchor, names, seen=None):
    seen = set() if seen is None else seen
    key = (path, anchor)
    if key in seen:
        raise ValueError('Cycle in historical text citations')
    seen.add(key)
    data, body = load_note(path)
    if data.get('format') == term('source-extract-v3'):
        control = inspect_reading(root, path)
        block = control['blocks'].get(anchor)
        if block:
            return block['plain']
        for item in control['manifest'].get('old_anchor_transitions', []):
            if item['anchor'] == anchor:
                return old_text(root, root / item['historical_path'], anchor, names, seen)
        raise ValueError('Earlier text anchor is missing')
    # Historical plain snapshots have no visible blocks. Find the saved version's address map.
    if data.get('snapshot_of'):
        for mf in path.parents[1].parent.joinpath(NAMES.sub('text_extracts')).rglob(term('reading-manifest.json')):
            m = json.loads(mf.read_text(encoding='utf-8'))
            if m.get('reading_sha256') != data.get('snapshot_sha256'):
                continue
            for entry in m.get('blocks', []):
                if entry['anchor'] == anchor and 'start' in entry:
                    for snapshot in path.parents[1].parent.joinpath(NAMES.sub('text_extracts')).rglob(term('reading-edition-before.txt')):
                        if digest(snapshot.read_bytes()) == data['snapshot_sha256']:
                            original_body = load_note(snapshot)[1].lstrip('\n')
                            return plain(original_body[entry['start']:entry['end']])
                    raise ValueError('The exact historical text is missing')
    block = blocks(body).get(anchor)
    if block is None:
        raise ValueError('Earlier text anchor is missing')
    return block['plain']

def relocate(root, actor=None, date=None, apply=False, reading=None):
    root = Path(root).resolve()
    notes, names = {}, {}
    for p in bank_files(root, '*.md'):
        if any(x.startswith('.') for x in p.relative_to(root).parts) or FOLDER_VALUE('templates') in p.parts:
            continue
        try:
            notes[p] = load_note(p)
        except (ValueError, TypeError):
            continue
        names.setdefault(unicodedata.normalize('NFC', p.name).casefold(), []).append(p)
    selected, ownership = {}, {}
    for p, (d, body) in notes.items():
        if d.get('type') == 'source_text' and d.get('format') in FORMATS and reading_path(p.relative_to(root).as_posix()):
            if reading and p != (root / reading).resolve():
                continue
            control = inspect_reading(root, p, d, body)
            selected[p] = (d, control)
            ownership[p] = p
            for old in p.parent.joinpath(NAMES.sub('historic_notes')).rglob((NAMES.file('reading_edition') + '*.md')):
                od = notes.get(old, ({}, ''))[0]
                if od.get('snapshot_of') == d['id']:
                    ownership[old] = p
    report = dict(controlled_readings=len(selected), active_block_references=0, updated=[],
                  pending=[], protected=[], changed_files=[])
    files, expected = {}, {}
    for p, (d, body) in notes.items():
        if d.get('type') not in ACTIVE_TYPES or NAMES.sub('historic_notes') in p.parts or p.relative_to(root).parts[0] in (FOLDER_VALUE('conversations'), FOLDER_VALUE('archive')):
            continue
        before = p.read_bytes()
        updated = body
        citations = list(d.get('text_citations', []))
        changes, pending = [], []
        for match in LINK.finditer(body):
            target, sep, alias = match[1].partition('|')
            if '#^' not in target:
                continue
            ref, anchor = target.rsplit('#^', 1)
            dest = resolve_link(root, ref, p, names)
            current = ownership.get(dest)
            if current is None:
                continue
            report['active_block_references'] += 1
            rd, control = selected[current]
            existing = next((x for x in citations if x.get('reading_id') == rd['id'] and x.get('anchor') == anchor), None)
            detail = dict(note_id=d['id'], path=p.relative_to(root).as_posix(), old_link=match[0])
            if protected(d):
                report['protected'].append({**detail, 'reason': 'Own or endorsed notes are left unchanged'})
                continue
            try:
                if anchor.startswith(term('pdf-page-')):
                    page = int(anchor.removeprefix(term('pdf-page-')))
                    if page not in control['pages']:
                        raise ValueError('Earlier PDF page does not exist in the current edition')
                    # The reading edition's page heading, written by the PDF scripts (texts pdf_contract_page_heading).
                    page_part = NAMES.text('pdf_contract_page_heading', page=page)
                    link = '[[' + current.relative_to(root).as_posix() + '#' + page_part + ('|' + alias if sep else '|' + page_part) + ']]'
                    updated = updated.replace(match[0], link)
                    changes.append({**detail, 'new_link': link, 'page': page})
                    continue
                quote = existing['quote'] if existing else old_text(root, dest, anchor, names)
                candidates = [(a, b) for a, b in control['blocks'].items() if b.get('page')
                    and control['reviews'][str(b['page'])]['status'] == term('checked')
                    and quote_match(quote, b['plain'])['match']]
                # A repeated sentence is not an unambiguous new location.
                if len(candidates) != 1:
                    raise ValueError('The quote is missing, changed, on an uncertain page or found in several places')
                new_anchor, block = candidates[0]
                citation = create_citation(control, rd['id'], new_anchor, quote)
                link = '[[' + citation_link(root, current, control, new_anchor) + ('|' + alias if sep else '|' + NAMES.text('citation_refs_link_alias')) + ']]'
                updated = updated.replace(match[0], link)
                if existing:
                    citations.remove(existing)
                if citation not in citations:
                    citations.append(citation)
                changes.append({**detail, 'new_link': link, 'quote': quote, 'page': block['page']})
            except (ValueError, KeyError) as error:
                detail['reason'] = str(error)
                if existing and existing.get('status') != term('awaiting-recheck'):
                    existing['status'] = term('awaiting-recheck')
                    pending.append(detail)
                report['pending'].append(detail)
        # Structured citations can also exist without a wikilink in the body.
        from pdf_contract import citation_errors
        by_id = {rd['id']: control for rd, control in selected.values()}
        for citation in citations:
            if citation.get('reading_id') not in by_id or citation.get('status') == term('awaiting-recheck'):
                continue
            errors = citation_errors(root, citation, by_id)
            if errors and not protected(d):
                control = by_id[citation['reading_id']]
                matches = [(a, b) for a, b in control['blocks'].items() if b.get('page')
                    and control['reviews'][str(b['page'])]['status'] == term('checked')
                    and quote_match(citation['quote'], b['plain'])['match']]
                if len(matches) == 1:
                    anchor, block = matches[0]
                    replacement = create_citation(control, citation['reading_id'], anchor, citation['quote'])
                    detail = dict(note_id=d['id'], path=p.relative_to(root).as_posix(), old_anchor=citation['anchor'], new_anchor=anchor, page=block['page'])
                    citation.pop('supplement_id', None)
                    citation.pop('supplement_sha256', None)
                    citation.update(replacement)
                    changes.append(detail)
                else:
                    citation['status'] = term('awaiting-recheck')
                    detail = dict(note_id=d['id'], path=p.relative_to(root).as_posix(), reason='; '.join(errors))
                    pending.append(detail)
                    report['pending'].append(detail)
        report['updated'] += changes
        if changes or pending:
            if actor is None or not date:
                if apply:
                    raise ValueError('Writing needs actual actor details and a date')
                continue
            log = resolve_link(root, actor.get('log', '')[2:-2], p, names)
            if log not in notes or notes[log][0].get('type') != 'conversation':
                raise ValueError("The actor's conversation log is missing")
            d = dict(d)
            d['text_citations'] = citations
            d['updated'] = date
            d['ai_history'] = d.get('ai_history', []) + [actor_event(actor, d['id'], date,
                [NAMES.text('citation_refs_scope_changes', changes=json.dumps(changes + pending, ensure_ascii=False)),
                 NAMES.text('citation_refs_scope_kept')], action='triage')]
            if pending:
                updated += '\n\n## ' + NAMES.text('citation_refs_recheck_heading') + '\n\n'
                updated += NAMES.text('citation_refs_recheck_body', reasons='; '.join(x['reason'] for x in pending)) + '\n'
            files[p] = note_bytes(d, updated)
            expected[p] = before
    report['changed_files'] = [p.relative_to(root).as_posix() for p in files]
    if apply:
        for p, (rd, _) in selected.items():
            inspect_reading(root, p)  # A version changed during the dry run is not relocated.
        commit_files(files, expected)
    return report

CUTOFF_KEY = 'bound_citation'  # bank_schema.rule_start: statements created from this date are bound to a checked text location


def text_lookup(path, quote):
    """Find a verbatim quote unambiguously in a non-PDF reading edition and return heading and paragraph.

    The result is a text hit for the source check section, not a version-bound text_citation. The section is the
    reading edition's heading and, when the source has headings of its own, the one the quote sits under
    (»Text › Findings«); the paragraph is counted within the reading edition's section.
    """
    data, body = load_note(path)
    heading, own, hits, number = None, None, [], 0
    for para in re.split(r'\n\s*\n', body):
        s = para.strip()
        if s.startswith('## '):
            heading, own, number = s[3:].strip(), None, 0
            continue
        # a Markdown source's own headings are escaped in the reading edition (\# …); the quote sits under the latest one.
        m = re.match(r'\\(#{1,6})\s+(.+?)(?:\s+\^p\d+-b\d+)?$', s)
        if m and '\n' not in s:
            own = re.sub(r'\\(.)', r'\1', m.group(2)).strip()
        if not s or s.startswith('# '):
            continue
        number += 1
        plain_text = re.sub(r'\\(.)', r'\1', s)
        if quote_match(quote, plain_text)['match']:
            hits.append((heading if not own else '%s › %s' % (heading, own), number))
    if len(hits) != 1:
        raise ValueError('The quote must be found verbatim and unambiguously in the reading edition; found %d times' % len(hits))
    return dict(kind='text_finding', reading_id=data.get('id'), reading_sha256=digest(path.read_bytes()),
                material_sha256=data.get('material_sha256'), section=hits[0][0], paragraph=hits[0][1], quote=quote,
                status=term('found_again'), note='Found verbatim in a machine extract without page check. Give the section or '
                'timecode in the source check and check against the original; do not save as text_citations.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--reading')
    parser.add_argument('--actor', type=Path)
    parser.add_argument('--date')
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--report', type=Path)
    parser.add_argument('--quote')
    parser.add_argument('--anchor')
    args = parser.parse_args()
    if args.quote is not None:
        if not args.reading or args.apply:
            parser.error('Quote lookup needs --reading and is read-only')
        path = args.root / args.reading
        rd, _ = load_note(path)
        if rd.get('format') not in FORMATS:
            # Non-PDF reading editions have no page check: only a read-only text hit with section/timecode.
            if args.anchor:
                parser.error('--anchor applies only to a checked PDF reading edition')
            try:
                result = text_lookup(path, args.quote)
            except ValueError as error:
                parser.error(str(error))
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return
        control = inspect_reading(args.root, path)
        anchor = args.anchor
        if not anchor:
            found = [a for a, b in control['blocks'].items() if b.get('page')
                     and control['reviews'][str(b['page'])]['status'] == term('checked')
                     and quote_match(args.quote, b['plain'])['match']]
            if len(found) > 1:
                # a quote repeated on a checked page, e.g. a pull quote, is bound by naming the block.
                parser.error('The quote stands in several checked text blocks; choose the block the statement rests on and give its anchor: '
                             + '; '.join(candidate_line(control, a) for a in found))
            if len(found) != 1:
                parser.error('The quote must be found unambiguously on a checked page; use the original when in doubt')
            anchor = found[0]
        try:
            result = create_citation(control, rd['id'], anchor, args.quote)
        except ValueError as error:
            parser.error(str(error))
        result['link'] = '[[' + citation_link(args.root, path, control, anchor) + '|' + NAMES.text('citation_refs_link_alias') + ']]'
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    actor = json.loads(args.actor.read_text(encoding='utf-8')) if args.actor else None
    report = relocate(args.root, actor, args.date, args.apply, args.reading)
    if args.report:
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))

if __name__ == '__main__':
    main()
