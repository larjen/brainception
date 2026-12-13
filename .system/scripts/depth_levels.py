#!/usr/bin/env python3
"""Read depth on sources and check depth on statements – shared rules.

The values are in .system/types.json under `depth`; their meaning is in Ontology, "Reading depth and check depth".
Used by validate.py, statements.py and search.py, so the rules live in one place.

  read_depth (source):        full > main-text > partial > summary > unknown
  check_depth (statement):    context > passage > summary > none

The keys above are the stable ones; notes carry the names in the bank's language. A missing field means unknown /
none. context needs a source read at least as main text; context and passage need a bound citation, a source
location or a findable verbatim quote under the source check heading (in the note or its history file).
"""
import json, re
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
UNKNOWN = NAMES.field('marker', 'unknown')  # the marker for unknown in the bank's language

R = lambda k: NAMES.field('read_depth', k)  # read depth in the bank's language, e.g. R('full') -> full
C = lambda k: NAMES.field('check_depth', k)  # check depth in the bank's language, e.g. C('context') -> context
READ = [R(k) for k in ('full', 'main-text', 'partial', 'summary', 'unknown')]
CHECK = [C(k) for k in ('context', 'passage', 'summary', 'none')]
FULLY_READ = (R('full'), R('main-text'))
STATEMENTS = ('claim', 'first_principle', 'opinion')
# A source location in the source check: page, section, timecode or a bound text hit.
# The words of every locale file (patterns.location_word and timecode_word), so locations written by statements.py
# (texts statement_loc_*) are found in any of the bank's languages.
LOCATION = re.compile(r'(?i)\b(?:%s)\s*\d|\b(?:%s)\s*\S|' % (NAMES.pattern('location_word', every_language=True).pattern,
                                                           NAMES.pattern('timecode_word', every_language=True).pattern) + r'\bp\d{4}-b\d{4}\b|\b\d{1,2}:\d{2}(?::\d{2})?\b|§\s*\d')


def schema(root):
    """The depth section in types.json, with defaults if it is missing."""
    d = bank_schema.types(root).get('depth') or {}  # the depths in the bank's language
    return dict(read_depth=d.get('read_depth', READ), check_depth=d.get('check_depth', CHECK),
                needs_scope=d.get('read_depth_needs_scope', [R('full'), R('main-text'), R('partial')]),
                context_reads=d.get('context_read_depths', list(FULLY_READ)),
                located=d.get('located_check_depths', [C('context'), C('passage')]),
                strict=bool(d.get('depth_strict', False)))


def read_of(d):
    return d.get('read_depth') or R('unknown')


def check_of(d):
    return d.get('check_depth') or C('none')


def check_rank(value):
    """A higher number is more thorough; unknown values count as none."""
    return len(CHECK) - 1 - CHECK.index(value) if value in CHECK else 0


def is_owners(d):
    """The owner's own notes rest on the owner's words, not on reading, and get no check depth."""
    return d.get('origin') == NAMES.field('origin', 'own') or bool(d.get('endorsement')) or d.get('type') == 'own_words'


def needs_check_depth(d):
    return d.get('type') in STATEMENTS and not is_owners(d)


def max_allowed(read_depths, located=True):
    """The highest check depth the sources' read depths and the citation binding allow.

    With several sources, the best-read one applies."""
    if not located:
        return C('summary')
    return C('context') if any(r in FULLY_READ for r in read_depths) else C('passage')


def highest(values):
    vals = [v for v in values if v in CHECK] or [C('none')]
    return max(vals, key=check_rank)


def lowest(values):
    """The tension's derived check depth: the weakest side."""
    vals = [v if v in CHECK else C('none') for v in values] or [C('none')]
    return min(vals, key=check_rank)


def source_check_sections(body):
    return re.findall(r'(?ms)^## ' + re.escape(NAMES.heading('source_check')) + r'[^\n]*\n(.*?)(?=^#{1,2} |\Z)', body)


def documentation(root, d, body):
    """The body plus the note's evidence file. The check text lives in the evidence file, where the agent finds it,
    while the result is in the fields."""
    e = d.get('evidence_file')
    if isinstance(e, str) and e.startswith(term('.evidence') + '/'):
        f = Path(root) / e
        if f.is_file():
            return body + '\n' + f.read_text(encoding='utf-8')
    return body


# A verbatim quote of at least five words in »…« under the source check heading counts as a source location when it
# can be found again in the source's text. The validator only sees that the quote is there; check-statement verifies
# that it can be found.
QUOTE = re.compile(r'»([^«]{20,})«')


def quotes(body):
    return [q for s in source_check_sections(body) for q in QUOTE.findall(s) if len(q.split()) >= 5]


def has_location(d, body):
    """Bound citation, source location or verbatim quote under the source check heading."""
    if d.get('text_citations'):
        return True
    return any(LOCATION.search(s) for s in source_check_sections(body)) or bool(quotes(body))


def norm_text(s):
    """Normalisation for finding quotes again: ligatures, hyphenation, typographic characters, block ids and punctuation."""
    import unicodedata
    s = unicodedata.normalize('NFKC', s).lower()
    s = re.sub(r'(\w)- (\w)', r'\1\2', s)
    s = re.sub(r"[’‘`´]", "'", s); s = re.sub(r'[“”„]', '"', s); s = re.sub(r'[–—]', '-', s)
    s = re.sub(r'\^[\w-]+', '', s); s = re.sub(r'\[\d{1,2}:\d{2}(?::\d{2})?\]', '', s)
    return re.sub(r'\W+', ' ', s).strip()


def source_text(source_note_path):
    """Normalised text from the source's reading editions and text materials (for finding quotes again)."""
    from pathlib import Path
    folder = Path(source_note_path).parent
    files = list(folder.glob((NAMES.file('reading_edition') + '*.md'))) + list(folder.glob((NAMES.file('reading_edition') + '*.txt')))
    files += [f for ext in ('*.txt', '*.json') for f in (folder / NAMES.sub('source_material')).glob(ext)]
    out = []
    for f in files:
        try:
            out.append(f.read_text(encoding='utf-8', errors='replace'))
        except OSError:
            pass
    return norm_text(' '.join(out))


def documents_reading(d, body):
    """read_scope or a description of the reading in the source note."""
    scope = d.get('read_scope')
    if isinstance(scope, str) and scope.strip() and scope.strip() != UNKNOWN:
        return True
    secs = re.findall(r'(?ms)^## (?:' + re.escape(NAMES.heading('assessment')) + '|' + re.escape(NAMES.heading('source_check')) + r')[^\n]*\n(.*?)(?=^#{1,2} |\Z)', body)
    return any(NAMES.pattern('reading_documented').search(s) for s in secs)  # the bank's own language only: a reading is documented in the language the notes are written in


def validate_note(d, body, sources, s):
    """Return (errors, warnings) for one note.

    sources: list of the source notes' front matter for the statement's `sources` (only those that could be found).
    s: schema(root)."""
    errors, warnings = [], []
    kind_name = d.get('type')
    if 'read_depth' in d or 'read_scope' in d or 'read_date' in d:
        if kind_name != 'source':
            errors.append('read_depth, read_scope and read_date exist only on sources')
    if 'check_depth' in d and not needs_check_depth(d):
        errors.append('check_depth exists only on statements from sources, not on the owner\'s notes or other types')
    if kind_name == 'source':
        rd = d.get('read_depth')
        if rd is None:
            (errors if s['strict'] else warnings).append('missing read_depth')
        elif rd not in s['read_depth']:
            errors.append('invalid read_depth %r' % rd)
        elif rd in s['needs_scope'] and not documents_reading(d, body):
            errors.append('read_depth %s without read_scope or a description of the reading' % rd)
        rdate = d.get('read_date')
        if rdate not in (None, UNKNOWN) and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(rdate)):
            errors.append('invalid read_date %r' % rdate)
    if needs_check_depth(d):
        cd = d.get('check_depth')
        if cd is None:
            (errors if s['strict'] else warnings).append('missing check_depth')
        elif cd not in s['check_depth']:
            errors.append('invalid check_depth %r' % cd)
        else:
            if cd == C('context') and not any(read_of(x) in s['context_reads'] for x in sources):
                errors.append('check_depth %s needs a source with read_depth %s' % (C('context'), ' or '.join(s['context_reads'])))
            if cd in s['located']:
                if not has_location(d, body):
                    errors.append('check_depth %s without a bound citation, source location or verbatim quote in the source check (the note or its history file)' % cd)
                if d.get('source_check') not in (NAMES.field('source_check', 'checked'), NAMES.field('source_check', 'deviation')):
                    errors.append('check_depth %s needs source_check %s or %s' % (cd, NAMES.field('source_check', 'checked'), NAMES.field('source_check', 'deviation')))
    return errors, warnings
