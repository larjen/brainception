#!/usr/bin/env python3
"""Create or extend statement notes from a read source with a bound citation.

Run from the bank's root. A source with a PDF reading edition needs the docling environment (the citation lookup needs pypdf):
    python3 00-System/scripts/local_env.py --run docling -- 00-System/scripts/statements.py spec.json [--apply]
A text or transcript source runs without it:
    python3 00-System/scripts/statements.py spec.json [--apply]

Everything is checked before anything is written: each quote is bound with citation_refs.py (PDF: uniquely on a checked
page and stored in text_citations; transcript and text: a text match with timecode, PDF page or paragraph, written in
the source check section), and type, kind, domains, confidence, relation fields and all wikilink targets (topics, senders,
relations, proposals) must exist. A relation target may also be the title of another new item in the same specification.
The target's type is checked against the relation registry, for existing notes as well as new items, and an
item cannot point to itself. A new title is refused when any note in the bank already has that file name, in
whatever folder. Proposals must point to existing notes. `check_depth` is set from the source's `read_depth` and the citation binding:
`context` when the source is read as `full` or `main-text`, otherwise `passage`. An item can ask for a
lower value with "check_depth", never a higher one; an existing statement keeps the highest documented. Its depth is
raised only when its `source_check` already says checked or deviation; otherwise the depth stays, and the result names the
note under `check-statement needed`, because the field sums up all the evidence the note rests on. The owner's notes
(origin: own, endorsement, own_words) are refused as the note written to (use counterpoint_note.py) and as the target of
an argument or bridge relation (write it under "proposals", which only puts the proposal in the body text).
If one entry fails, nothing is written.

spec.json:
  {"actor": "actor.json", "date": "YYYY-MM-DD",
   "sources": {"K": {"link": "[[10-Sources/…/Title.md|Title]]", "reading": "10-Sources/…/Reading-edition.md",
                     "note": "10-Sources/…/Title.md" (optional; otherwise the source note in the reading edition's folder)}},
   "items": [
     {"source": "K", "quote": "verbatim quote",
      "new": {"type": "claim|first_principle|opinion", "kind": "<a kind for the type in types.json>",
              "title": "…", "topics": ["Subdomain"], "by": ["Name"], "summary": "…",
              "scope_section": "…", "check": "…", "counterpoint": "…", "confidence": "low|moderate|high|unassessed",
              "relations": [{"field": "supports", "label": "Supports", "target": "Note", "why": "…"}],
              "proposals": [{"label": "Related", "target": "Owner's note", "why": "…"}]}},
     {"source": "K", "quote": "…",
      "existing": {"path": "11-Claims/….md", "check": "…", "add_by": ["Name"], "relations": […], "proposals": […]}}]}
  topics are 1–3 subdomains from Theme structure; domains are derived from them and can be left out.
  Relations (also on existing) may point to titles created in the same specification; proposals only to existing notes.
  The same existing note may appear in several items; the items are built on top of each other and written once.
  python3 00-System/scripts/statements.py --correct <note.md> --section summary|Scope|… --text-file <file> --actor-file <a.json> --date D [--apply]
  corrects a note the same actor created the same day; the replaced text goes to the history. In a note created
  earlier, only lines the same actor added today under the two connection headings can be corrected.
  The sections for connections and proposed connections are corrected the same way, one line per connection as
  `- <label> [[<target>]]: <why>`. In the connections section only the wording may change: the targets must stay the ones
  in the note's relation fields. A proposal may be reworded, removed or pointed at another existing note, and every
  proposal line keeps its dated proposal marker. The change is recorded as a relations action.
  -h or --help shows this text and needs no environment.
  "written_by": "<actor file>" (optional) is the model that wrote the specification, when another model applies it;
  the subject actions are then recorded on it, and the applier in evidence.
  Both forms optionally take "check_depth": "passage" or "summary" to give a lower check depth.
  A relation to an existing tension in 12-Tensions also gives a line under the tension's new contributions section
  with the relation's "why" and an ai_history entry on the tension; between is not changed.
  "unbound": {"page": N, "reason": "…"} on an item (PDF reading edition only): when the quote cannot be bound because the
  page has concrete uncertainties, and you have checked the place in the PDF yourself. The statement is written without
  text_citations; page and reason go in the source check section. A quote that can be bound may not be marked unbound.
  "anchor": "<text anchor>" on an item (PDF reading edition only): when the quote stands in several checked text blocks,
  e.g. in the body text and as a pull quote. The refusal names each block's anchor, page and beginning; give the anchor of
  the block the statement rests on. Without an anchor a repeated quote is still refused, and an anchor whose block does
  not hold the quote is refused.
  proposals' "why" is only the reasoning: the tool adds the proposal marker with the date itself, so do not write it.
"""
import hashlib, json, re, subprocess, sys, unicodedata
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder, value and text names in the bank's language (bank_schema)
T = NAMES.text
H = NAMES.heading
UNKNOWN = NAMES.field('marker', 'unknown')  # the marker for unknown in the bank's language
FOLDER_VALUE = NAMES.folder
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / '00-System/scripts'))
from note_io import load_note, note_bytes, actor_event
from source_paths import invalid_filename_chars
from note_io import slug
from depth_levels import CHECK, check_rank, highest, max_allowed, read_of

FOLDER = {'opinion': FOLDER_VALUE('opinions'), 'claim': FOLDER_VALUE('claims'), 'first_principle': FOLDER_VALUE('first_principles')}
CONFIDENCE = [NAMES.field('confidence', k) for k in ('unassessed', 'low', 'moderate', 'high')]
SUBJECT_FOLDERS = [FOLDER_VALUE('claims'), FOLDER_VALUE('tensions'), FOLDER_VALUE('opinions'), FOLDER_VALUE('first_principles'), FOLDER_VALUE('own_words'), FOLDER_VALUE('people'),
           FOLDER_VALUE('organizations'), FOLDER_VALUE('topics'), FOLDER_VALUE('sources'), FOLDER_VALUE('conversations')]


OWNER_TARGET = "an argument or bridge relation to the owner's note is not written in metadata; give it under \"proposals\" instead: %s"


def is_owner_note(d):
    return d.get('origin') == NAMES.field('origin', 'own') or bool(d.get('endorsement')) or d.get('type') == 'own_words'


def link(x):
    return '[[%s]]' % x


def needs_pdf(root, spec):
    """Whether any source in the specification has a PDF reading edition, whose citation lookup needs pypdf."""
    from pdf_contract import FORMATS
    for src in (spec.get('sources') or {}).values():
        p = Path(root) / str((src or {}).get('reading', ''))
        try:
            if p.is_file() and load_note(p)[0].get('format') in FORMATS:
                return True
        except Exception:
            return True  # an unreadable reading edition is reported by the check itself; assume the stricter case
    return False


def cite(root, reading, quote, anchor=None):
    """Bind a quote with citation_refs.py. `anchor` names the text block when the quote stands in several;
    the citation contract still refuses an anchor whose block does not hold the quote."""
    command = [sys.executable, str(root / '00-System/scripts/citation_refs.py'), '--root', str(root), '--reading', reading, '--quote', quote]
    if anchor:
        command += ['--anchor', anchor]
    r = subprocess.run(command, capture_output=True, text=True, encoding='utf-8', cwd=root)
    if r.returncode:
        return None, (r.stderr.strip().splitlines() or ['unknown error'])[-1]
    c = json.loads(r.stdout)
    c.pop('link', None)
    return c, None


def name_list(root):
    """Stem → path of the notes in the bank's subject folders (for checking wikilink targets and their types)."""
    out = {}
    for f in SUBJECT_FOLDERS:
        if (root / f).exists():
            for p in sorted((root / f).rglob('*.md')):
                out.setdefault(p.stem, p)
    return out


def file_names(root):
    """File name → path for every note in the bank, compared as the validator does (NFC, case-insensitive). A wikilink
    names a note by its file name alone, so a new note may not take a name that exists in any folder."""
    from source_paths import bank_files
    out = {}
    for p in bank_files(root, '*.md'):
        out.setdefault(unicodedata.normalize('NFC', p.name).casefold(), p)
    return out


def target_type_error(rel, field_name, target, known, types_seen):
    """Error text when an existing note's type is not an allowed target for the relation field, else None.
    The same rule as validate.py, so the specification is refused before anything is written."""
    allowed = rel[field_name]['to']
    if '*' in allowed or target not in known:
        return None
    if target not in types_seen:
        try:
            types_seen[target] = load_note(known[target])[0].get('type')
        except (ValueError, OSError):
            types_seen[target] = None
    if types_seen[target] in allowed:
        return None
    return 'invalid target type %s → %s (%s); allowed: %s' % (field_name, types_seen[target], target, ', '.join(allowed))


def owner_targets(relations, known, seen, fields):
    """Targets of argument and bridge relations that are the owner's notes. Such a connection is the owner's to approve, so
    it is written as a proposal in the body text and never in metadata (link-notes step 4). `related` and the
    structure fields are not covered, as in link-notes."""
    out = []
    for r in relations or []:
        target = r.get('target')
        if r.get('field') not in fields or target not in known:
            continue
        if target not in seen:
            try:
                seen[target] = is_owner_note(load_note(known[target])[0])
            except (ValueError, OSError):
                seen[target] = False
        if seen[target]:
            out.append(target)
    return out


def unbound_citation(root, src, item):
    """(citation, error) for an item marked "unbound": the quote could not be bound, and the agent has checked the place
    in the PDF. Only a PDF reading edition has pages to name."""
    from pdf_contract import FORMATS
    u = item.get('unbound')
    if not isinstance(u, dict) or not isinstance(u.get('page'), int) or isinstance(u.get('page'), bool) or u['page'] < 1 or not str(u.get('reason') or '').strip():
        return None, '"unbound" must be {"page": <PDF page number>, "reason": "<why the quote cannot be bound>"}'
    try:
        fmt = load_note(root / src['reading'])[0].get('format')
    except (ValueError, OSError):
        fmt = None
    if fmt not in FORMATS:
        return None, '"unbound" applies only to a PDF reading edition; choose a quote that is found in the reading text'
    return dict(kind='unbound', page=u['page'], reason=' '.join(str(u['reason']).split())), None


def location_ref(c):
    """(location, source location) for a quote. A text match under a page heading (the page headings of a machine PDF extract) is a PDF page,
    one under a timecode is a timecode (transcript); otherwise it is a paragraph under a heading."""
    if c.get('kind') != 'text_finding':
        location = T('statement_loc_pdf_page', page_part=c['page'])
        return location, location
    section, para = str(c.get('section', '')), c.get('paragraph', '?')
    m = re.fullmatch(re.escape(T('prepare_heading_page')).replace(re.escape('{page}'), r'(\d+)'), section)  # page heading prepare_sources.py writes
    if m:
        return T('statement_loc_pdf_page', page_part=m[1]), T('statement_loc_pdf_page_paragraph', page_part=m[1], section_text=para)
    if re.fullmatch(r'\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d+)?', section):
        return T('statement_loc_timecode', time_text=section), T('statement_loc_timecode_paragraph', time_text=section, section_text=para)
    return T('statement_loc_section', section_value=section), T('statement_loc_section_paragraph', section_value=section, section_text=para)


def source_note(root, src):
    """The source's note: 'note' in the spec, else the link's path, else the source note in the reading edition's folder."""
    queue_candidates = []
    if src.get('note'):
        queue_candidates.append(root / src['note'])
    target = str(src.get('link', '')).strip('[]').split('|')[0].split('#')[0]
    if target:
        queue_candidates += [root / target, root / (target + '.md')]
    for p in queue_candidates:
        if p.is_file() and p.suffix == '.md':
            return p
    folder = (root / src['reading']).parent
    for p in sorted(folder.glob('*.md')) if folder.is_dir() else []:
        if p.name != NAMES.file('reading_edition') + '.md' and load_note(p)[0].get('type') == 'source':
            return p
    return None


def unknown_origin(root, src):
    """The source note has neither authors nor publisher; such a source may not give statements."""
    p = source_note(root, src)
    d = load_note(p)[0] if p else {}
    return bool(p) and not d.get('authors') and not d.get('publisher') and not d.get('author_reference')


def depth_levels(root, src, item):
    """Return (check_depth, error). statements.py always binds a quote or text match, so the location is checked."""
    p = source_note(root, src)
    rd = read_of(load_note(p)[0]) if p else UNKNOWN
    allowed = max_allowed([rd], located=True)
    wanted = (item.get('new') or item.get('existing') or {}).get('check_depth')
    if wanted is None:
        return allowed, None
    if wanted not in CHECK:
        return None, 'invalid check_depth %r' % wanted
    if check_rank(wanted) > check_rank(allowed):
        return None, "check_depth %s is higher than allowed (%s): the source's read_depth is %s" % (wanted, allowed, rd)
    return wanted, None


def derived_domains(topics, topic_names):
    """The topics' domains in the topics' order, each once (like classify_notes.py --apply)."""
    return list(dict.fromkeys(topic_names[t]['domain'] for t in topics if t in topic_names))


def check_results(root, spec, citer=cite):
    """Return (errors, plans). Nothing is written."""
    t = bank_schema.types(root)  # values in the bank's language
    kinds, domains, rel = t['kinds'], t['domains'], t['relations']
    known = name_list(root); problems_found = []; plans = []
    taken = None  # every note file name in the bank; read once, and only when the specification has new items
    types_seen = {}  # relation target → type, read once per target
    owners_seen = {}  # relation target → whether it is the owner's note, read once per target
    fam = t.get('relation_families') or {}
    owner_fields = set(fam.get('argument', []) + fam.get('bridge', [])) - {'related'}  # the same set as validate.py's reasoning check
    # Topics are subdomains from Theme structure, the same list as classify_notes.py; domain notes are not topics.
    from classify_notes import subdomains
    topic_names = subdomains(root) if (root / FOLDER_VALUE('topics')).exists() else {}
    actors = {p.stem for f in (FOLDER_VALUE('people'), FOLDER_VALUE('organizations')) if (root / f).exists() for p in (root / f).glob('*.md')}
    title_list = [i['new']['title'] for i in spec['items'] if 'new' in i]
    new_items = {i['new'].get('title'): i['new'].get('type') for i in spec['items'] if 'new' in i}  # targets in the same specification
    for x in set(title_list):
        if title_list.count(x) > 1:
            problems_found.append('title %r appears more than once' % x)
    for n, item in enumerate(spec['items'], 1):
        pre = 'item %d: ' % n
        src = spec['sources'].get(item.get('source'))
        if not src:
            problems_found.append(pre + 'unknown source %r' % item.get('source')); continue
        if not (root / src['reading']).exists():
            problems_found.append(pre + 'reading edition does not exist: %s' % src['reading']); continue
        anchor = item.get('anchor')
        if anchor is not None and (not isinstance(anchor, str) or not anchor.strip()):
            problems_found.append(pre + '"anchor" must be the text anchor of one block, as citation_refs.py names it'); continue
        # the anchor is passed on only when given, so a quote without one must still be unambiguous.
        c, err = citer(root, src['reading'], item['quote'], anchor.strip()) if anchor else citer(root, src['reading'], item['quote'])
        if err and item.get('unbound') is not None:
            c, err2 = unbound_citation(root, src, item)
            if err2:
                problems_found.append(pre + err2); continue
        elif err:
            problems_found.append(pre + 'quote rejected (%s): %r; if the page has concrete uncertainties and you have checked the place in the PDF, '
                                  'give "unbound": {"page": N, "reason": "…"} on the item' % (err, item['quote'][:60])); continue
        elif item.get('unbound') is not None:
            problems_found.append(pre + 'the quote can be bound; remove "unbound"'); continue
        text_finding = c.get('kind') in ('text_finding', 'unbound')  # neither is stored in text_citations
        location, source_location = location_ref(c)
        depth_name, err = depth_levels(root, src, item)
        if err:
            problems_found.append(pre + err); continue
        if 'new' in item:
            nn = item['new']; kind_name = nn.get('type')
            if kind_name not in FOLDER:
                problems_found.append(pre + 'invalid type %r' % kind_name); continue
            if kind_name != 'first_principle' and nn.get('kind') not in kinds.get(kind_name, []):
                problems_found.append(pre + 'invalid kind %r for %s' % (nn.get('kind'), kind_name))
            # Ground rule: no sources without a sender and no opinions or claims derived from them.
            # If the source note has neither author nor publisher, the statement is refused until the owner approves a sender.
            if unknown_origin(root, src):
                problems_found.append(pre + 'the source has no sender; the owner must approve a sender or discard the source before statements are extracted')
            for k in ('title', 'summary', 'scope_section', 'check', 'counterpoint', 'by', 'topics'):
                if not nn.get(k):
                    problems_found.append(pre + 'missing %s' % k)
            problems_found += [pre + 'invalid domain %r' % d for d in nn.get('domains') or [] if d not in domains]
            problems_found += [pre + 'topic is not a subdomain in Theme structure: %s' % x for x in nn.get('topics', []) if x not in topic_names]
            if not 1 <= len(nn.get('topics') or []) <= 3:
                problems_found.append(pre + 'topics must have 1–3 subdomains')
            # Domains are derived from the topics; a given domains field must not differ from them.
            derived = derived_domains(nn.get('topics') or [], topic_names)
            if nn.get('domains') and all(x in topic_names for x in nn.get('topics') or []) and set(nn['domains']) != set(derived):
                problems_found.append(pre + "domains %s differs from the topics' domains %s; leave out domains and they are derived" % (nn['domains'], derived))
            problems_found += [pre + 'sender has no note (create-actor): %s' % x for x in nn.get('by', []) if x not in actors]
            if kind_name != 'opinion' and nn.get('confidence') not in CONFIDENCE:
                problems_found.append(pre + 'confidence must be one of %s' % ', '.join(CONFIDENCE))
            if kind_name == 'opinion' and 'confidence' in nn:
                problems_found.append(pre + 'an opinion or advice has no confidence')
            for r in nn.get('relations', []):
                if r.get('field') not in rel or kind_name not in rel[r['field']]['from'] and '*' not in rel[r['field']]['from']:
                    problems_found.append(pre + 'relation field %r does not apply to %s' % (r.get('field'), kind_name))
                elif r.get('target') == nn.get('title'):
                    problems_found.append(pre + 'the statement cannot point to itself: %s' % r['target'])
                elif r.get('target') in new_items:
                    to_value = rel[r['field']]['to']
                    if '*' not in to_value and new_items[r['target']] not in to_value:
                        problems_found.append(pre + 'invalid target type %s → %s (%s)' % (r['field'], new_items[r['target']], r['target']))
                else:
                    err = target_type_error(rel, r['field'], r.get('target'), known, types_seen)
                    if err:
                        problems_found.append(pre + err)
                if not r.get('why') or not r.get('label'):
                    problems_found.append(pre + 'a relation must have label and why')
            problems_found += [pre + OWNER_TARGET % x for x in owner_targets(nn.get('relations'), known, owners_seen, owner_fields)]
            if invalid_filename_chars(nn.get('title', '')):
                problems_found.append(pre + 'title must not contain %s (file names on Windows); rephrase, e.g. with a comma or dash' % ' '.join(invalid_filename_chars(nn['title'])))
            path = root / FOLDER[kind_name] / (nn.get('title', '') + '.md')
            if taken is None:
                taken = file_names(root)
            same_name = taken.get(unicodedata.normalize('NFC', nn.get('title', '') + '.md').casefold())
            if path.exists():
                problems_found.append(pre + 'note already exists: %s' % path.relative_to(root))
            elif same_name is not None:
                # links and the navigation find a note by its file name alone, so the name must be free in every folder.
                problems_found.append(pre + 'another note already has this file name: %s; choose another title' % same_name.relative_to(root))
            problems_found += [pre + 'link target does not exist: %s' % r['target'] for r in nn.get('relations', [])
                     if r.get('target') not in known and r.get('target') not in new_items]
            goal_value = nn.get('proposals', [])
        else:
            e = item['existing']; path = root / e['path']
            if not path.exists():
                problems_found.append(pre + 'note does not exist: %s' % e['path']); continue
            d, _ = load_note(path)
            if is_owner_note(d):
                problems_found.append(pre + "the owner's note may not be extended here (use counterpoint_note.py): %s" % e['path']); continue
            if not e.get('check'):
                problems_found.append(pre + 'missing ' + 'check')
            problems_found += [pre + 'sender has no note (create-actor): %s' % x for x in e.get('add_by', []) if x not in actors]
            # an existing note can get relations, also to new notes in the same specification.
            note_type = d.get('type')
            for r in e.get('relations', []):
                if r.get('field') not in rel or note_type not in rel[r['field']]['from'] and '*' not in rel[r['field']]['from']:
                    problems_found.append(pre + 'relation field %r does not apply to %s' % (r.get('field'), note_type))
                elif r.get('target') not in known and r.get('target') not in new_items:
                    problems_found.append(pre + 'link target does not exist: %s' % r.get('target'))
                elif r.get('target') in new_items and '*' not in rel[r['field']]['to'] and new_items[r['target']] not in rel[r['field']]['to']:
                    problems_found.append(pre + 'invalid target type %s → %s (%s)' % (r['field'], new_items[r['target']], r['target']))
                elif r.get('target') not in new_items and target_type_error(rel, r['field'], r.get('target'), known, types_seen):
                    problems_found.append(pre + target_type_error(rel, r['field'], r.get('target'), known, types_seen))
                elif not r.get('why') or not r.get('label'):
                    problems_found.append(pre + 'a relation must have label and why')
            problems_found += [pre + OWNER_TARGET % x for x in owner_targets(e.get('relations'), known, owners_seen, owner_fields)]
            goal_value = e.get('proposals', [])
        problems_found += [pre + 'link target does not exist: %s' % m.get('target') for m in goal_value if m.get('target') not in known]  # proposals concern the owner's notes, which are never new here
        problems_found += [pre + 'a proposal must have label and why' for m in goal_value if not m.get('label') or not m.get('why')]
        domain_groups = derived_domains(item['new'].get('topics') or [], topic_names) if 'new' in item else None
        suffix = ' ' + T('statement_unbound', reason_text=c['reason']) if c.get('kind') == 'unbound' else ''
        plans.append(dict(item=item, src=src, c=c, check_suffix=suffix, text_finding=text_finding, location=location, source_location=source_location, depth=depth_name, path=path, domain_groups=domain_groups))
    return problems_found, plans


def author_actor(actor, author_name):
    """The actor for the subject actions: the model that wrote the specification, when it differs from the one
    applying it. The applier is named in the actor's evidence, so both are in ai_history."""
    if not author_name or (author_name.get('model_id'), author_name.get('agent')) == (actor.get('model_id'), actor.get('agent')):
        return actor
    f = dict(author_name)
    f['evidence'] = T('statement_evidence_applied', evidence_text=str(author_name.get('evidence', '')).rstrip(), agent=actor.get('agent'),
                      model=actor.get('model'), model_id=actor.get('model_id'))
    return f


def checked_note(d):
    return d.get('source_check') in (NAMES.field('source_check', 'checked'), NAMES.field('source_check', 'deviation'))


def append_to_section(body, heading_value, line_list):
    """The body with the lines appended to the first section with this heading ('\\n## <name>\\n'), or None when the note
    has no such section. The section ends at the next heading, so nothing is written after the navigation."""
    if heading_value not in body:
        return None
    i = body.index(heading_value) + len(heading_value)
    end = body.find('\n## ', i)
    end = len(body) if end < 0 else end
    return body[:end].rstrip() + '\n' + line_list + body[end:]


def build_statements(root, plan, actor, date, author_name=None, previous=None):
    """previous: bytes from an earlier item for the same existing note in the same specification. The item is built on top
    of them, so the last item does not overwrite the first."""
    actor = author_actor(actor, author_name)
    item, src, c, location = plan['item'], plan['src'], plan['c'], plan['location']
    if 'new' in item:
        n = dict(item['new']); n['check'] = n['check'] + plan.get('check_suffix', '')
        nid = '%s-%s-%s' % (n['type'].replace('_', '-'), slug(n['title']), hashlib.sha256((n['title'] + src['link']).encode()).hexdigest()[:8])
        d = dict(id=nid, type=n['type'])
        if n['type'] != 'first_principle':
            d['kind'] = n['kind']
        d.update(origin='agent', method=NAMES.field('method', 'extracted'), created=date, updated=date, domains=plan.get('domain_groups') or n['domains'],
                 topics=[link(t) for t in n['topics']], status=NAMES.field('status', 'assessed', 'claim'), by=[link(b) for b in n.get('by') or []],
                 sources=[src['link']], source_check=NAMES.field('source_check', 'checked'), check_depth=plan['depth'])
        if n['type'] != 'opinion':
            d['confidence'] = n['confidence']
        for r in n.get('relations', []):
            d.setdefault(r['field'], []).append(link(r['target']))
        d['ai_history'] = [actor_event(actor, nid, date, [T('statement_scope_extracted', location=location)], action=term('extraction')),
                           actor_event(actor, nid, date, [n['check']], action=term('source-check')),
                           actor_event(actor, nid, date, [n['counterpoint']], action=term('counterpoint'))]
        if n.get('relations'):
            d['ai_history'].append(actor_event(actor, nid, date, ['%s [[%s]]' % (r['label'], r['target']) for r in n['relations']], action=term('relations')))
        if not plan['text_finding']:
            d['text_citations'] = [c]
        body = ('# %s\n\n%s\n\n## %s\n\n»%s« (%s)\n\n## %s\n\n%s\n\n## %s – %s\n\n%s\n\n%s\n') % (
                    n['title'], n['summary'], H('verbatim'), item['quote'], location, H('scope'), n['scope_section'], H('source_check'), date, n['check'],
                    T('statement_location_depth', source_location=plan['source_location'], depth_name=plan['depth']))
        if n.get('relations'):
            body += '\n## ' + H('connections') + '\n\n' + ''.join('- %s [[%s]]: %s\n' % (r['label'], r['target'], r['why']) for r in n['relations'])
        if n.get('proposals'):
            body += '\n## ' + T('statement_proposed_heading') + '\n\n' + ''.join('- %s [[%s]]: %s %s\n' % (p['label'], p['target'], p['why'], T('statement_proposal_marker', date_text=date)) for p in n['proposals'])
        return term('new'), note_bytes(d, body)
    e = dict(item['existing']); e['check'] = e['check'] + plan.get('check_suffix', '')
    if previous is not None:
        import yaml
        _, front, body = previous.decode('utf-8').split('---', 2)
        d = yaml.safe_load(front) or {}
    else:
        d, body = load_note(plan['path'])
    if src['link'] not in d.get('sources', []):
        d['sources'] = d.get('sources', []) + [src['link']]
    for b in e.get('add_by', []):
        if link(b) not in d.get('by', []):
            d['by'] = d.get('by', []) + [link(b)]
    d['updated'] = date
    before_depth = d.get('check_depth') or NAMES.field('check_depth', 'none')
    # The highest documented depth, but only on a note whose source check holds: source_check sums up all the evidence the
    # note rests on, so a bound quote from one new source cannot raise an unchecked note (check-statement does that).
    new_item = highest([before_depth, plan['depth']]) if checked_note(d) else before_depth
    if 'check_depth' in d:
        d['check_depth'] = new_item
    else:  # place the field after source_check
        d = {k2: v2 for k, v in d.items() for k2, v2 in ([(k, v), ('check_depth', new_item)] if k == 'source_check' else [(k, v)])}
        d.setdefault('check_depth', new_item)
    d['ai_history'] = d.get('ai_history', []) + [actor_event(actor, d['id'], date, [e['check']], action=term('source-check'))]
    if not plan['text_finding']:
        d['text_citations'] = d.get('text_citations', []) + [c]
    section = '## %s – %s (%s)\n\n%s\n\n%s\n\n' % (H('source_check'), date, T('statement_new_source'), e['check'],
                                                  T('statement_location_depth_source', source_location=plan['source_location'], source_item=src['link'], depth_name=plan['depth']))
    connections_value = '\n## ' + H('connections') + '\n'
    if e.get('relations'):
        for r in e['relations']:
            if link(r['target']) not in d.get(r['field'], []):
                d.setdefault(r['field'], []).append(link(r['target']))
        d['ai_history'].append(actor_event(actor, d['id'], date, ['%s [[%s]]' % (r['label'], r['target']) for r in e['relations']], action=term('relations')))
        line_list = ''.join('- %s [[%s]]: %s\n' % (r['label'], r['target'], r['why']) for r in e['relations'])
        added = append_to_section(body, connections_value, line_list)
        if added is not None:
            body = added
        else:
            section += connections_value + '\n' + line_list
    if e.get('proposals'):
        proposed_value = '\n## ' + T('statement_proposed_heading') + '\n'
        line_list = ''.join('- %s [[%s]]: %s %s\n' % (p['label'], p['target'], p['why'], T('statement_proposal_marker', date_text=date)) for p in e['proposals'])
        # a note that already has the section gets the lines there, not under a second heading of the same name.
        added = append_to_section(body, proposed_value, line_list)
        if added is not None:
            body = added
        else:
            section += proposed_value + '\n' + line_list
    nav = '\n## ' + H('navigation')
    marker = next((m for m in ('\n## ' + H('history_documentation'), nav) if m in body), nav)
    body = body.rstrip() + '\n'
    if marker in body:
        i = body.index(marker)
        body = body[:i].rstrip() + '\n\n' + section + body[i:]
    else:
        body = body + '\n' + section
    return term('extended'), note_bytes(d, body)


def tension_contribution(root, plans, actor, date, author_name=None):
    """Lines under the tension's new contributions section and an ai_history entry when a statement gets a relation to an
    existing tension. between is not changed, and nothing is triaged. Returns [(path, bytes)]."""
    actor = author_actor(actor, author_name)
    contribution = {}
    for p in plans:
        item, src = p['item'], p['src']
        if 'new' in item:
            title_text, by, rels = item['new']['title'], item['new'].get('by') or [], item['new'].get('relations') or []
        else:
            d0 = load_note(p['path'])[0]
            title_text = p['path'].stem
            by = [str(b).strip('[]').split('|')[0] for b in d0.get('by') or []] + list(item['existing'].get('add_by') or [])
            rels = item['existing'].get('relations') or []
        for r in rels:
            goal_note = root / FOLDER_VALUE('tensions') / (r['target'] + '.md')
            if not goal_note.exists():
                continue
            senders = T('statement_sender_join').join(dict.fromkeys(by)) or T('statement_unknown_sender')
            line_text = T('statement_tension_contribution', title_text=title_text, senders=senders, source_item=src['link'], location=p['location'], depth_name=p['depth'],
                      why_text=r['why'], date_text=date)
            contribution.setdefault(goal_note, []).append((title_text, r['field'], line_text))
    result_out = []
    for goal_note, line_list in contribution.items():
        d, body = load_note(goal_note)
        if d.get('type') != 'tension' or is_owner_note(d):
            continue
        heading_value = '\n## ' + H('new_contributions') + '\n'
        if heading_value in body:
            i = body.index(heading_value) + len(heading_value)
            section_end = body.find('\n## ', i)
            section_end = len(body) if section_end < 0 else section_end
            section_text = body[i:section_end]
        else:
            section_text = None
        new_items = [(t, f, l) for t, f, l in line_list if section_text is None or '[[%s]]' % t not in section_text]
        if not new_items:
            continue
        text_value = '\n'.join(l for _, _, l in new_items) + '\n'
        if section_text is not None:
            body = body[:section_end].rstrip() + '\n' + text_value + body[section_end:]
        else:
            nav = '\n## ' + H('navigation')
            new_item = heading_value + '\n' + text_value
            body = (body[:body.index(nav)].rstrip() + '\n' + new_item + body[body.index(nav):]) if nav in body else body.rstrip() + '\n' + new_item
        d['updated'] = date
        d['ai_history'] = list(d.get('ai_history') or []) + [actor_event(actor, d['id'], date, [
            T('statement_scope_contribution', heading_value=H('new_contributions'), title_text=t, field_name=f) for t, f, _ in new_items],
            action=term('relations'))]
        result_out.append((goal_note, note_bytes(d, body.lstrip('\n'))))
    return result_out


CONNECTION_LINE = re.compile(r'- \S[^\[\]\n]*\[\[([^\[\]|#\n]+)(?:[|#][^\[\]\n]*)?\]\]: \S.*')


def connection_errors(root, d, section_text, old_text, new_text):
    """Errors in a corrected connections or proposals section. Every line is `- <label> [[<target>]]: <why>`.
    The connections section mirrors the note's relation fields, so its targets may not change here; a proposal is only
    text, so it may be removed or pointed at another existing note, and it keeps its dated proposal marker."""
    problems_found, targets = [], []
    for line in [l for l in new_text.strip().split('\n') if l.strip()]:
        m = CONNECTION_LINE.fullmatch(line.rstrip())
        if not m:
            problems_found.append('a line in %s must be `- <label> [[<target>]]: <why>`: %r' % (section_text, line[:80]))
        else:
            targets.append(m[1].split('/')[-1])
    if problems_found:
        return problems_found
    if section_text == H('connections'):
        before = sorted(m[1].split('/')[-1] for m in (CONNECTION_LINE.fullmatch(l.rstrip()) for l in old_text.split('\n')) if m)
        if sorted(targets) != before:
            problems_found.append('the targets under %s must stay the same (%s): a target follows the relation field in metadata; '
                                  'change the relation itself with link-notes' % (section_text, ', '.join(before)))
        return problems_found
    marker = re.compile(re.escape(T('statement_proposal_marker', date_text='DATETOKEN')).replace('DATETOKEN', r'\d{4}-\d{2}-\d{2}') + r'\s*$')
    problems_found += ['a proposal line must end with its marker, e.g. %s: %r' % (T('statement_proposal_marker', date_text='YYYY-MM-DD'), l[:80])
                       for l in new_text.strip().split('\n') if l.strip() and not marker.search(l)]
    known = name_list(Path(root))
    problems_found += ['link target does not exist: %s' % x for x in dict.fromkeys(targets) if x not in known]
    return problems_found


def lines_added_today(d, section_text, old_text, actor, date):
    """The lines of a connections or proposals section that the same actor demonstrably added the same day.

    A proposal line carries its own dated marker; a connection line is shown by a same-day relations entry by the actor
    in ai_history whose scope names the line's target. Everything else in the section is older or another actor's."""
    same_day = [e for e in d.get('ai_history') or [] if str(e.get('date')) == date and e.get('agent') == actor.get('agent')
                and e.get('model_id') == actor.get('model_id')]
    lines = [l for l in old_text.split('\n') if l.strip()]
    if not same_day:
        return []
    if section_text == T('statement_proposed_heading'):
        marker = T('statement_proposal_marker', date_text=date)
        return [l for l in lines if l.rstrip().endswith(marker)]
    targets = {x.split('|')[0].split('#')[0].split('/')[-1] for e in same_day if e.get('action') == term('relations')
               for s in e.get('scope') or [] for x in re.findall(r'\[\[([^\[\]\n]+)\]\]', str(s))}
    return [l for l in lines for m in [CONNECTION_LINE.fullmatch(l.rstrip())] if m and m[1].split('/')[-1] in targets]


def older_note_errors(section_text, old_text, new_text, own, date):
    """A note created earlier: only the lines added today may change; the other lines stay verbatim and in order,
    and the correction adds no line."""
    kept = [l for l in old_text.split('\n') if l.strip() and l not in own]
    new_lines = [l for l in new_text.strip().split('\n') if l.strip()]
    problems_found = []
    if [l for l in new_lines if l in kept] != kept:
        problems_found.append('in a note created earlier only the lines added %s may change; these lines must stay verbatim '
                              'and in order: %s' % (date, ' | '.join(l[:60] for l in kept)))
    changed = [l for l in new_lines if l not in kept]
    if len(changed) > len(own):
        problems_found.append('a correction adds no line: %d lines were added %s, the new text has %d besides the older ones'
                              % (len(own), date, len(changed)))
    if section_text == T('statement_proposed_heading'):
        marker = T('statement_proposal_marker', date_text=date)
        problems_found += ['a corrected proposal keeps the marker of the day it was added (%s): %r' % (marker, l[:80])
                           for l in changed if not l.rstrip().endswith(marker)]
    return problems_found


def correct_section(root, note, section_text, new_item, actor, date, apply=False):
    """Correct a note the same actor created the same day with statements.py.

    section_text is »summary« (the text between the title and the first ##) or a heading such as »Scope«, also the
    headings for connections and proposed connections (see connection_errors). The replaced text goes into the
    note's history file with traces.add_history, and the note gets an ai_history entry. Returns a list of errors; with
    apply=False nothing is written."""
    import traces
    note = Path(note).resolve()
    d, body = load_note(note)
    problems_found = []
    if is_owner_note(d):
        problems_found.append("the owner's note may not be corrected here")
    connection_section = section_text in (H('connections'), T('statement_proposed_heading'))
    older = str(d.get('created')) != date
    if older and not connection_section:
        problems_found.append('the note was not created %s; in an older note only lines the same actor added today under %s or %s '
                              'can be corrected here; use source-check or write-log for the rest'
                              % (date, H('connections'), T('statement_proposed_heading')))
    if not older and not any(e.get('action') == term('extraction') and str(e.get('date')) == date and e.get('agent') == actor.get('agent')
                             and e.get('model_id') == actor.get('model_id') for e in d.get('ai_history') or []):
        problems_found.append('the note was not extracted by the same actor the same day')
    if section_text == NAMES.field('read_depth', 'summary'):
        # The summary is the text between the title and the first heading. The body starts with a blank line, and the
        # generated type line under the title is not part of the summary.
        import navigation
        head = re.search(r'(?m)^# [^\n]*\n', body)
        line = navigation.TYPE_LINE.search(body)
        start = line.end() if head and line and line.start() == head.start() else head.end() if head else None
        m = re.compile(r'(\n*)(.*?)(?=\n## |\Z)', re.S).match(body, start) if start is not None else None
        if m and not m.group(2).strip():
            m = None
    else:
        found = list(re.finditer(r'(\n## %s\n\n)(.*?)(?=\n## |\Z)' % re.escape(section_text), body, re.S))
        own = []
        if older and connection_section and not problems_found:
            # An extended note can carry the heading more than once; the section to correct is the one with today's lines.
            with_own = [(x, lines_added_today(d, section_text, x.group(2).strip(), actor, date)) for x in found]
            with_own = [(x, o) for x, o in with_own if o]
            if found and not with_own:
                problems_found.append('no line under %s is shown to be added %s by the same actor (a dated proposal marker, or a '
                                      'same-day relations entry in ai_history that names the target); older text is not corrected here'
                                      % (section_text, date))
            elif len(with_own) > 1:
                problems_found.append('the heading %s stands %d times with lines added %s; correct the note with write-log instead'
                                      % (section_text, len(with_own), date))
            elif with_own:
                found, own = [with_own[0][0]], with_own[0][1]
        m = found[0] if found else None
    if not m:
        problems_found.append('section does not exist: %s' % section_text)
    if problems_found:
        return problems_found
    old_text = m.group(2).strip()
    if old_text == new_item.strip():
        return ['the text is unchanged']
    if not new_item.strip():
        return ['the new text is empty']
    if connection_section:
        problems_found = connection_errors(root, d, section_text, old_text, new_item)
        if not problems_found and older:
            problems_found = older_note_errors(section_text, old_text, new_item, own, date)
        if problems_found:
            return problems_found
    if not apply:
        return []
    before = note.read_bytes()
    action = term('relations') if connection_section else term('extraction')  # a corrected connection is a relations action
    body = body[:m.start(2)] + new_item.strip() + '\n' + body[m.end(2):]
    d['ai_history'] = list(d.get('ai_history') or []) + [actor_event(actor, d['id'], date, [T('statement_scope_corrected', section_text=section_text)], action=action)]
    note.write_bytes(note_bytes(d, body))
    # The section is replaced as a whole above, so the old text is out of the note also when the new text merely adds to it;
    # check_removed would then refuse the history after the note was written and leave the change untraced.
    traces.add_history(note, ('## %s\n\n%s\n' % (T('statement_summary_heading') if section_text == NAMES.field('read_depth', 'summary') else section_text, old_text)), date, actor, before=before, root=Path(root).resolve(), action=action)
    return []


def main():
    if len(sys.argv) == 1 or sys.argv[1] in ('-h', '--help'):  # the help needs neither pypdf nor a specification
        print(__doc__.strip()); sys.exit(0 if len(sys.argv) > 1 else 1)
    if sys.argv[1] == '--correct':
        ap = __import__('argparse').ArgumentParser(description='Correct a note from the same day')
        ap.add_argument('--correct', required=True); ap.add_argument('--section', required=True); ap.add_argument('--text-file', required=True)
        ap.add_argument('--actor-file', required=True); ap.add_argument('--date', required=True); ap.add_argument('--apply', action='store_true')
        a = ap.parse_args()
        problems_found = correct_section(ROOT, a.correct, a.section, Path(a.text_file).read_text(encoding='utf-8'), json.loads(Path(a.actor_file).read_text(encoding='utf-8')), a.date, a.apply)
        print('\n'.join(problems_found) or ('corrected' if a.apply else 'dry run: can be corrected')); sys.exit(1 if problems_found else 0)
    apply = '--apply' in sys.argv
    args = [a for a in sys.argv[1:] if a != '--apply']
    if len(args) != 1:
        sys.exit(__doc__)
    spec = json.loads(Path(args[0]).read_text(encoding='utf-8'))
    if needs_pdf(ROOT, spec):  # only a PDF reading edition needs pypdf; a text or transcript source does not
        try:
            import pypdf  # noqa: F401
        except ImportError:
            sys.exit('pypdf is missing: run via python3 00-System/scripts/local_env.py --run docling -- 00-System/scripts/statements.py …')
    actor = json.loads(Path(spec['actor']).read_text(encoding='utf-8'))
    author_name = json.loads(Path(spec['written_by']).read_text(encoding='utf-8')) if spec.get('written_by') else None
    problems_found, plans = check_results(ROOT, spec)
    if problems_found:
        print('\n'.join(problems_found)); sys.exit(1)
    result_out = {}  # path → bytes; several items for the same note are built on top of each other
    for p in plans:
        category_name, data = build_statements(ROOT, p, actor, spec['date'], author_name, previous=result_out.get(p['path']))
        result_out[p['path']] = data
        print(category_name, p['path'].relative_to(ROOT), p['location'])
        if 'existing' in p['item'] and not checked_note(load_note(p['path'])[0]):
            print('check-statement needed: %s has source_check %s, so check_depth is not raised' % (p['path'].relative_to(ROOT), load_note(p['path'])[0].get('source_check')))
    result_out = list(result_out.items())
    contribution = tension_contribution(ROOT, plans, actor, spec['date'], author_name)
    for path, _ in contribution:
        print('contribution', path.relative_to(ROOT))
    if apply:
        for path, data in result_out + contribution:
            path.write_bytes(data)
        # The source check goes to the history file and the result to the type line.
        import navigation, tidy_history
        for path, _ in result_out:
            tidy_history.move_check(path, spec['date'], actor)
        bank = navigation.Bank(ROOT)
        written = [path for path, _ in result_out + contribution]
        # the topics, senders and sources of the statements show them in their navigation, so they follow.
        for path in written + [q for q in navigation.affected(bank, written) if q not in written]:
            # Only the file the navigation itself knows under this name is written; another note with the same file
            # name must never have its text written into this one.
            text_value = navigation.own_text(bank, path)
            if text_value is not None:
                path.write_text(text_value, encoding='utf-8')
            elif path.stem in bank.nodes:
                print('navigation not written (another note has the same file name): %s' % path.relative_to(ROOT))
    print('applied' if apply else 'dry run')


if __name__ == '__main__':
    main()
