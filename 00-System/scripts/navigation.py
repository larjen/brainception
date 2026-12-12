#!/usr/bin/env python3
"""Navigation in the body text: a type line under the title and a navigation part at the bottom, generated from front matter.

  python3 00-System/scripts/navigation.py <note.md> ...            # dry run: show what would be written
  python3 00-System/scripts/navigation.py <note.md> ... --apply    # write
  python3 00-System/scripts/navigation.py --check                  # report notes whose navigation is out of date
  python3 00-System/scripts/navigation.py --changed --apply       # only notes the changes in the working copy can affect

A person must be able to find their way by clicking in the body text alone, with front matter hidden. Front matter is
still the only place data lives; the navigation is built from it. No visible markers are used: the type line is the line
right under the title that starts with the start link (»[[Start]] ›«), and the navigation is everything from the heading
»## Navigation« to the end of the note – nothing may be written after it. The rest of the note and `updated` are untouched.
See 00-System/Navigation in body text.md.

The skeleton is the same for all types: breadcrumb and type line, content, Connections (handwritten), Navigation with
fixed sections for the note's type, for example Who, Source, Statements, Sources, Disagreement, Links, Topics and
Overviews – only those with content.
Lists with more than 15 items are folded.
Python and PyYAML only.
"""
import explain_errors  # an error is explained in plain words above the traceback
import argparse, collections, json, re, sys
import yaml
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from note_io import load

TEXT_ORIGINALS = bank_schema.names().labels('material')  # display words in the content language (locale labels)

ROOT = Path(__file__).resolve().parents[2]
N = bank_schema.names()  # folder names in the bank's language
CAREER_DOMAIN = N.field('domain', 'career')  # the key of the career domain
T = N.text  # sentences and words for the generated navigation, in the content language
UNKNOWN = N.field('marker', 'unknown')  # the unknown marker in the bank's language
F = N.folder
ARCHIVED_PROJECTS = F('archive') + '/' + N.sub('archived_projects')
NOTE_FOLDERS = [F(k) for k in ('sources', 'claims', 'tensions', 'people', 'organizations', 'opinions', 'first_principles', 'products',
                         'topics', 'own_words', 'pieces', 'conversations', 'projects', 'career')] + [
          ARCHIVED_PROJECTS]  # archived project folders (Project folders): read too, so a closed project note can rebuild its navigation
# Conversations are read too, so a project can show its logs from both homes (Project folders); they only get navigation in the project folder.
# The career branch: the types in the career folder and the display words for their relations.
CAREER = ('position', 'deliverable', 'result', 'competence', 'education', 'certification', 'recommendation', 'record', 'career_term')
TERM = N.labels('career_term')
CAREER_OVERVIEW_FILE = N.file('overview_career')  # the generated overview in the overviews folder, like the other overviews (career_overview.py)
STATEMENT = ('claim', 'first_principle', 'opinion')
_KIND_LABELS = N.labels('statement_kind')
KIND_FIELD = {('claim', N.field('kind', 'assertion', 'claim')): _KIND_LABELS['assertion'], ('claim', N.field('kind', 'finding', 'claim')): _KIND_LABELS['finding'],
       ('claim', N.field('kind', 'prediction', 'claim')): _KIND_LABELS['prediction'], ('first_principle', None): _KIND_LABELS['first_principle'],
       ('opinion', N.field('kind', 'opinion', 'opinion')): _KIND_LABELS['opinion'], ('opinion', N.field('kind', 'advice', 'opinion')): _KIND_LABELS['advice']}
# Statement kinds that take the neuter possessive in the content language (Danish: »Dit grundprincip«, not »Din«).
_NEUTER = (_KIND_LABELS['first_principle'], _KIND_LABELS['finding'], _KIND_LABELS['advice'])
GROUPS = [(T('nav_group_opinions'), ('opinion',)), (T('nav_group_claims'), ('claim',)), (T('nav_group_first_principles'), ('first_principle',))]
TYPE = N.labels('type')
SOURCE_KIND = N.labels('source_kind')
STATUS_TEXT = N.labels('piece_status')
STATUS = N.labels('tension_status')
ENDORSED = N.labels('endorsement')
# Relations shown under Links. Fields that have their own section are left out.
OWN_SECTIONS = {'topics', 'sources', 'by', 'authors', 'publisher', 'parent', 'between'}
NAMES = N.labels('relation')
NAV_FOLDERS = tuple(F(k) for k in ('sources', 'claims', 'tensions', 'people', 'organizations', 'opinions', 'first_principles',
                                  'products', 'topics', 'pieces', 'projects', 'career'))  # own words are not touched
LIMIT = 15  # lists longer than this are folded
START = '[[README|%s]]' % T('nav_start_label')  # the front page is README.md; its display name comes from the locale
NAV_HEADING = '## ' + N.heading('navigation')


def _generated_script(script_re):
    """Regex for the »Generated by `<script>`« line that the overview scripts write, built from the same text."""
    before_value, after_value = T('generated_by', script='\x00').split('\x00')
    return re.escape(before_value) + script_re + re.escape(after_value)


# The type line starts with the start link.
TYPE_LINE = re.compile(r'(?m)^(# [^\n]*\n)\n(\[\[(?:README\|)?' + re.escape(T('nav_start_label')) + r'\]\] [›·][^\n]*\n)')
NAVIGATION = re.compile(r'(?m)^' + re.escape(NAV_HEADING) + r'\n')
OPINION_SECTION = re.compile(r'(?ms)^## ' + re.escape(N.heading('opinions')) + r'\n\n' + _generated_script(r'00-System/scripts/opinion_overview\.py') + r'.*?(?=^## |\Z)')
OVERVIEW_SECTION = re.compile(r'(?ms)^## ' + re.escape(N.heading('overview')) + r'\n\n' + _generated_script(r'00-System/scripts/topic_overview\.py') + r'.*?(?=^## |\Z)')
LAST_LINE = '– ' + T('nav_overview_topics')  # the navigation always ends with the line to the topic overview


def goal_value(ref):
    return str(ref).strip().strip('\'"').removeprefix('[[').removesuffix(']]').split('|')[0].removesuffix('.md')


def stem(ref):
    return goal_value(ref).split('/')[-1]


def as_list(v):
    return v if isinstance(v, list) else [v] if v else []


RELATION_FIELDS = ('by', 'authors', 'publisher', 'sources', 'between', 'topics', 'affiliated_with', 'mentions', 'part_of',
                   'practiced_in', 'related', 'develops', 'maker', 'experience_for', 'at_odds_with',
                   'held_by', 'at_organization', 'delivered_in', 'delivered_for', 'achieved_in', 'outcome_of', 'demonstrated_in',
                   'acquired_in', 'studied_at', 'issued_by', 'about_position', 'holds_role', 'at_seniority', 'employment_basis',
                   'in_industry', 'of_deliverable_type', 'in_impact_area', 'in_competence_area', 'awarded_degree')


class Bank:
    """All nodes with front matter and the reverse lookups the navigation uses."""

    def __init__(self, root=ROOT):
        self.root = Path(root)
        self.nodes = {}
        for folder in NOTE_FOLDERS:
            glob = '*/*.md' if folder == F('sources') else '**/*.md' if folder in (F('pieces'), F('conversations'), F('projects'), F('career'), ARCHIVED_PROJECTS) else '*.md'
            for p in sorted((self.root / folder).glob(glob)):
                d = load(p.read_bytes().decode('utf-8'))[0]
                if folder == F('sources') and d.get('type') != 'source':
                    continue
                if folder == F('career') and d.get('type') not in CAREER:
                    continue  # the generated career overview is a system page
                self.nodes.setdefault(p.stem, (p, d))
        type_list = json.loads((self.root / '00-System/types.json').read_text(encoding='utf-8'))
        self.relation_rows = [r for r in type_list['relations'] if r not in OWN_SECTIONS]
        self.owner_ref = next((s for s, (_, d) in self.nodes.items() if d.get('id') == bank_schema.owner(self.root)), None)
        self.domain_notes = {}   # domain key → domain note
        self.parents = {}  # subdomain → domain
        for s, (_, d) in self.nodes.items():
            if d.get('type') == 'topic' and d.get('kind') == N.field('kind', 'domain', 'topic'):
                for k in as_list(d.get('domains')):
                    self.domain_notes[k] = s
            elif d.get('type') == 'topic' and d.get('kind') == N.field('kind', 'subdomain', 'topic'):
                self.parents[s] = stem((as_list(d.get('parent')) or [''])[0])
        self.incoming = collections.defaultdict(lambda: collections.defaultdict(list))
        for s, (_, d) in self.nodes.items():
            for field_name in RELATION_FIELDS:
                for x in as_list(d.get(field_name)):
                    self.incoming[field_name][stem(x)].append(s)

    def d(self, s):
        return self.nodes[s][1]

    def link(self, s):
        """Wikilink that also works when the title exists in several places (sources are linked with their path)."""
        if s not in self.nodes:
            return '[[%s]]' % s
        p = self.nodes[s][0].relative_to(self.root).with_suffix('').as_posix()
        return '[[%s|%s]]' % (p, s) if p.startswith(F('sources') + '/') else '[[%s]]' % s

    def category_name(self, s):
        d = self.d(s)
        t = d.get('type')
        if t in STATEMENT:
            a = KIND_FIELD.get((t, d.get('kind') if t != 'first_principle' else None), t)
            if d.get('endorsement') or d.get('origin') == N.field('origin', 'own'):
                return T('nav_own_statement_neuter' if a in _NEUTER else 'nav_own_statement', kind=a.lower()) + (
                    ' · ' + T('nav_endorsed', endorsement=ENDORSED[d['endorsement']]) if d.get('endorsement') in ENDORSED else '')
            return a
        if t == 'source':
            return TYPE['source'] + ' · ' + SOURCE_KIND.get(d.get('kind'), d.get('kind') or T('nav_unknown_kind'))
        if t == 'tension':
            return TYPE['tension'] + ' · %s · %s' % (d.get('kind') or T('nav_unknown_kind'), STATUS.get(d.get('status'), d.get('status')))
        if t == 'topic':
            return {N.field('kind', 'domain', 'topic'): T('nav_domain'), N.field('kind', 'subdomain', 'topic'): T('nav_subdomain')}.get(d.get('kind'), TYPE['topic'])
        if t == 'organization':
            return TYPE['organization'] + (' · ' + d['kind'] if d.get('kind') else '')
        if t == 'piece':
            return ' · '.join(x for x in (TYPE['piece'], {'medium': 'Medium'}.get(d.get('kind'), d.get('kind')),
                                           STATUS_TEXT.get(d.get('status'), d.get('status'))) if x)
        if t == 'project':
            return ' · '.join(x for x in (TYPE['project'], d.get('kind'), d.get('status')) if x)
        if t == 'conversation':
            return ' · '.join(x for x in (TYPE['conversation'], d.get('kind')) if x)  # dialogue or journal
        if t == 'person' and d.get('kind') == N.field('kind', 'owner', 'person'):
            return TYPE['person'] + ' · ' + T('nav_owner_of_bank')
        if t == 'career_term':
            return TYPE['career_term'] + ' · ' + TERM.get(d.get('kind'), d.get('kind') or T('nav_unknown_kind'))
        if t == 'record':
            return TYPE['record'] + ' · ' + {N.field('kind', 'terms', 'record'): T('nav_record_terms'), N.field('kind', 'test', 'record'): T('nav_record_test')}.get(d.get('kind'), d.get('kind') or T('nav_unknown_kind'))
        if t in ('position', 'deliverable', 'education') and d.get('date_start'):
            return '%s · %s–%s' % (TYPE[t], str(d['date_start'])[:7], str(d.get('date_end') or '')[:7] or T('nav_now'))
        if t == 'certification' and d.get('at_date'):
            return TYPE['certification'] + ' · %s' % str(d['at_date'])[:10]
        return TYPE.get(t, t or T('nav_note'))

    def original(self, s):
        """An external link to the original when the source has a usable address."""
        url = str(self.d(s).get('url') or '')
        if not url.startswith('http'):
            return None
        u = urlsplit(url)
        if u.path.rstrip('/') in ('', '/feed') and 'linkedin' in u.netloc:
            return None  # a general feed link is not a link to the post
        host = u.netloc.removeprefix('www.')
        text_value = (T('nav_open_linkedin') if 'linkedin' in host else T('nav_watch_youtube') if 'youtu' in host
                 else T('nav_open_x') if host in ('x.com', 'twitter.com') else T('nav_open_original', host=host))
        return '[↗ %s](%s)' % (text_value, url.replace(' ', '%20').replace(')', '%29'))

    def date_text(self, s):
        v = self.d(s).get('published')
        return None if str(v) in ('None', UNKNOWN, '') else str(v)

    def topic_path(self, s):
        """The breadcrumb: Start › domain › subdomain."""
        d = self.d(s)
        t = d.get('type')
        if t == 'topic':
            if d.get('kind') == N.field('kind', 'subdomain', 'topic'):
                return [START, self.link(self.parents.get(s))] if self.parents.get(s) else [START]
            return [START, '[[%s]]' % N.file('overview_topics')]
        if t in ('person', 'organization'):
            return [START, '[[%s]]' % N.file('overview_people')]  # actors do not belong to a theme
        if t == 'product':
            return [START]
        if t in ('piece', 'conversation'):
            # Notes in a project folder (Project folders): the breadcrumb goes through the project.
            p = self.nodes[s][0]
            pm = p.parent.name
            if pm in self.nodes and self.d(pm).get('type') == 'project' and self.nodes[pm][0].parent == p.parent:
                return self.topic_path(pm) + [self.link(pm)]
        if t in CAREER:
            # Career notes belong to the owner's own working life, the career domain: a fixed breadcrumb to the career branch.
            route = [START] + ([self.link(self.domain_notes[CAREER_DOMAIN])] if CAREER_DOMAIN in self.domain_notes else [])
            if CAREER_OVERVIEW_FILE in self.nodes or (self.root / F('overviews') / (CAREER_OVERVIEW_FILE + '.md')).exists():
                route.append(self.link(CAREER_OVERVIEW_FILE))
            return route
        topic_names = [stem(x) for x in as_list(d.get('topics'))]
        if topic_names:
            u = topic_names[0]
            return [START] + ([self.link(self.parents[u])] if u in self.parents else []) + [self.link(u)]
        dom = [self.domain_notes[k] for k in as_list(d.get('domains')) if k in self.domain_notes]
        return [START] + [self.link(dom[0])] if dom else [START]

    def who(self, s, field_name='by'):
        return [x for x in (stem(y) for y in as_list(self.d(s).get(field_name))) if x in self.nodes]

    # --- lines ---

    def statement_line(self, s, with_sender=True, with_source=True):
        part_list = [self.category_name(s)]
        if with_sender and self.who(s):
            part_list.append(T('nav_by', names=', '.join(self.link(x) for x in self.who(s))))
        if with_source:
            k = [stem(x) for x in as_list(self.d(s).get('sources')) if stem(x) in self.nodes]
            if k:
                part_list.append(T('nav_source', source=self.link(k[0]) + (' (%s)' % self.date_text(k[0]) if self.date_text(k[0]) else '')))
        return '%s · %s' % (self.link(s), ' · '.join(part_list))

    CONFIDENCE_LABELS = {N.field('confidence', k): T('nav_confidence_' + k) for k in ('high', 'moderate', 'low')}

    def weight(self, s):
        """Order in a topic's lists: most sources, strongest confidence, then title."""
        rank = {N.field('confidence', k): n for k, n in (('high', 3), ('moderate', 2), ('low', 1))}
        return (-len(as_list(self.d(s).get('sources'))), -rank.get(self.d(s).get('confidence'), 0), s)

    def topic_line(self, s):
        """The statement line on a topic page: with confidence and check depth."""
        from depth_levels import check_of, needs_check_depth
        d = self.d(s)
        extra = []
        if d.get('type') == 'claim' and d.get('confidence') and needs_check_depth(d):  # not the owner's own statements
            extra.append(T('nav_confidence', confidence=self.CONFIDENCE_LABELS.get(d['confidence'], T('nav_confidence_unassessed') if d['confidence'] == N.field('confidence', 'unassessed') else str(d['confidence']))))
        if needs_check_depth(d):
            extra.append(T('nav_check', depth=check_of(d)))
        return self.statement_line(s) + ''.join(' · ' + x for x in extra)

    def source_line(self, s, with_author=True):
        part_list = [SOURCE_KIND.get(self.d(s).get('kind'), self.d(s).get('kind') or T('nav_unknown_kind'))]
        if with_author and self.who(s, 'authors'):
            part_list.append(T('nav_by', names=', '.join(self.link(x) for x in self.who(s, 'authors'))))
        if self.date_text(s):
            part_list.append(self.date_text(s))
        o = self.original(s)
        return '%s · %s%s' % (self.link(s), ' · '.join(part_list), ' · ' + o if o else '')

    def tension_line(self, s, self_stem=None):
        page_list = [x for x in (stem(y) for y in as_list(self.d(s).get('between')))]
        other_items = [x for x in page_list if x != self_stem]
        text_value = T('nav_against', sides=', '.join(self.link(x) for x in other_items)) if self_stem in page_list else ' ↔ '.join(self.link(x) for x in page_list)
        return '%s · %s · %s' % (self.link(s), self.d(s).get('kind') or T('nav_unknown_kind'), text_value)


def block_text(title_text, line_list, long_lists, how_many=None, after_value=None, number_map=True):
    """A section. long_lists: 'open' shows every line, 'fold' folds a long list, anything else cuts it; `after_value`
    is a text placed after a cut."""
    if not line_list:
        return []
    n = how_many if how_many is not None else sum(1 for x in line_list if x.startswith('- '))
    header_text = '### %s' % title_text + (' (%d)' % n if n > 1 and number_map else '')
    if n <= LIMIT or long_lists == 'open':
        return [header_text, ''] + line_list + ['']
    if long_lists == 'fold':
        return [header_text, '', '> [!abstract]- ' + T('nav_show_all', n=n)] + ['> ' + x if x else '>' for x in line_list] + ['']
    shown_items, counted = [], 0
    for x in line_list:
        if x.startswith('- '):
            counted += 1
            if counted > LIMIT:
                continue
        shown_items.append(x)
    while shown_items and not shown_items[-1].startswith('- '):
        shown_items.pop()
    return [header_text, ''] + shown_items + ['- ' + T('nav_and_more', n=n - LIMIT) + (' – ' + after_value if after_value else '')] + ['']


def statement_blocks(bank, nodes, line_text, long_lists, by_topic=False, after_value=None, depth_order=None):
    """Statements as one section per group in a fixed order: opinions and advice, claims, first principles.
    Within a long group the statements stand under their first topic."""
    result_out = []
    for name_text, type_list in GROUPS:
        gs = sorted((s for s in nodes if bank.d(s).get('type') in type_list), key=depth_order) if depth_order else sorted(s for s in nodes if bank.d(s).get('type') in type_list)
        if not gs:
            continue
        line_list = []
        if by_topic and len(gs) > LIMIT:
            topic_names = collections.defaultdict(list)
            for s in gs:
                topic_names[stem((as_list(bank.d(s).get('topics')) or [T('nav_no_topic')])[0])].append(s)
            for e in sorted(topic_names):
                line_list += ['*%s*' % (bank.link(e) if e in bank.nodes else e)] + ['- ' + line_text(s) for s in topic_names[e]]
        else:
            line_list = ['- ' + line_text(s) for s in gs]
        result_out += block_text(T('nav_statements_group', group=name_text.lower()), line_list, long_lists, how_many=len(gs), after_value=after_value)
    return result_out


def weakest_page(bank, t):
    """The tension's check depth: the weakest side among the sources' statements; the owner's sides do not count."""
    from depth_levels import check_of, lowest, needs_check_depth
    page_list = [stem(x) for x in as_list(bank.d(t).get('between')) if stem(x) in bank.nodes]
    return lowest([check_of(bank.d(x)) for x in page_list if needs_check_depth(bank.d(x))])


def disagreement_section(bank, statement_list, long_lists, self_stem=None, tension_list=None, depth_name=False):
    ts = sorted(tension_list) if tension_list is not None else \
        sorted({t for u in statement_list for t in bank.incoming['between'].get(u, []) if bank.d(t).get('type') == 'tension'})
    line_text = (lambda t: bank.tension_line(t, self_stem) + ' · ' + N.text('nav_weakest_side', depth=weakest_page(bank, t))) if depth_name else \
        (lambda t: bank.tension_line(t, self_stem))
    active_items = [t for t in ts if bank.d(t).get('status') != N.field('status', 'rejected', 'tension')]
    rejected_items = [t for t in ts if bank.d(t).get('status') == N.field('status', 'rejected', 'tension')]
    line_list = []
    for status in (N.field('status', k, 'tension') for k in ('confirmed', 'confirmed-by-agent', 'candidate')):
        gs = [t for t in active_items if bank.d(t).get('status') == status]
        if gs:
            line_list += ['**%s** (%d)' % (STATUS[status].capitalize(), len(gs))] + ['- ' + line_text(t) for t in gs] + ['']
    if rejected_items:
        line_list += [T('nav_rejected', n=len(rejected_items))]
        line_list += ['- ' + line_text(t) for t in rejected_items]
    while line_list and not line_list[-1]:
        line_list.pop()
    return block_text(T('nav_disagreement'), line_list, long_lists, how_many=len(ts))


def connections(bank, s, text_value, spring=()):
    """Relations from front matter that are not already in the handwritten Connections."""
    handwritten = re.search(r'(?ms)^## ' + re.escape(N.heading('connections')) + r'\n(.*?)(?=^## |\Z)', text_value)
    set_ = {stem(m) for m in re.findall(r'\[\[([^\]]+)\]\]', handwritten.group(1))} if handwritten else set()
    line_list = []
    for r in bank.relation_rows:
        if r in spring:
            continue
        for x in as_list(bank.d(s).get(r)):
            m = stem(x)
            if m not in set_ and m in bank.nodes:
                line_list.append('- %s %s · %s' % (NAMES.get(r, r), bank.link(m), bank.category_name(m)))
    return block_text(N.heading('links'), line_list, 'open') if line_list else []


def topic_names(bank, s):
    line_list = []
    for x in as_list(bank.d(s).get('topics')):
        u = stem(x)
        line_list.append('- ' + (T('nav_topic_under', topic=bank.link(u), domain=bank.link(bank.parents[u])) if u in bank.parents else bank.link(u)))
    return block_text(T('nav_topics'), line_list, 'open', number_map=False)


OVERVIEWS = ['- [[' + N.file('overview_opinions') + ']] – ' + T('nav_overview_opinions'),
              '- [[' + N.file('overview_sources') + ']] – ' + T('nav_overview_sources'),
              '- [[' + N.file('overview_people') + ']] – ' + T('nav_overview_people'),
              '- [[' + N.file('overview_tensions') + ']] – ' + T('nav_overview_tensions'),
              '- [[' + N.file('overview_topics') + ']] – ' + T('nav_overview_topics')]


CHECK = N.labels('source_check')
READ_DEPTH = N.labels('read_depth')


def check_line(bank, s):
    """The check result from the fields; the check text itself is in the note's history file."""
    from depth_levels import check_of, needs_check_depth
    d = bank.d(s)
    if not needs_check_depth(d):
        return []
    result_out = [T('nav_source_check', value=CHECK.get(d.get('source_check'), d.get('source_check') or T('nav_unchecked'))),
          T('nav_check_depth', value=check_of(d))]
    if d.get('type') != 'opinion' and d.get('confidence'):
        result_out.append(T('nav_confidence', confidence=Bank.CONFIDENCE_LABELS.get(d['confidence'], T('nav_confidence_unassessed') if d['confidence'] == N.field('confidence', 'unassessed') else str(d['confidence']))))
    return result_out


def type_line(bank, s):
    d = bank.d(s)
    part_list = ['**%s**' % bank.category_name(s)]
    t = d.get('type')
    if t in STATEMENT and bank.who(s):
        part_list.append(T('nav_by', names=', '.join(bank.link(x) for x in bank.who(s))))
    if t in STATEMENT:
        part_list += check_line(bank, s)
    if t == 'source':
        if bank.who(s, 'authors'):
            part_list.append(T('nav_by', names=', '.join(bank.link(x) for x in bank.who(s, 'authors'))))
        if bank.date_text(s):
            part_list.append(T('nav_published', date=bank.date_text(s)))
        if d.get('read_depth'):
            part_list.append(T('nav_read', depth=READ_DEPTH.get(d['read_depth'], str(d['read_depth']))))
        part_list.append(bank.original(s) or T('nav_no_direct_link'))
    if t == 'product' and bank.who(s, 'maker'):
        part_list.append(NAMES['maker'] + ' ' + ', '.join(bank.link(x) for x in bank.who(s, 'maker')))
    route = ' › '.join(bank.topic_path(s)) if d.get('type') != 'system' else ''
    if t in ('piece', 'conversation'):
        project_rows = [x for x in bank.who(s, 'part_of') if bank.link(x) not in route]  # in the project folder the project is already in the breadcrumb
        if project_rows:
            part_list.append(NAMES['part_of'] + ' ' + ', '.join(bank.link(x) for x in project_rows))
    if t in ('person', 'organization') and bank.who(s, 'affiliated_with'):
        part_list.append(NAMES['affiliated_with'] + ' ' + ', '.join(bank.link(x) for x in bank.who(s, 'affiliated_with')))
    return (route + ' · ' if route else '') + ' · '.join(part_list)


def navigation(bank, s, text_value, long_lists):
    d = bank.d(s)
    t = d.get('type')
    result_out = []
    if t in STATEMENT:
        result_out += block_text(T('nav_who'), ['- %s · %s' % (bank.link(x), bank.category_name(x)) for x in bank.who(s)], long_lists)
        result_out += block_text(T('nav_source_block'), ['- ' + bank.source_line(x) for x in (stem(y) for y in as_list(d.get('sources'))) if x in bank.nodes], long_lists)
        result_out += disagreement_section(bank, [s], long_lists, self_stem=s)
        result_out += connections(bank, s, text_value)
        result_out += topic_names(bank, s)
    elif t == 'source':
        who = ['- %s · %s · %s' % (bank.link(x), T('nav_author'), bank.category_name(x)) for x in bank.who(s, 'authors')]
        who += ['- %s · %s · %s' % (bank.link(x), T('nav_publisher'), bank.category_name(x)) for x in bank.who(s, 'publisher')]
        result_out += block_text(T('nav_who'), who, long_lists)
        folder_value = bank.nodes[s][0].parent
        source_item = []
        if (folder_value / (N.file('reading_edition') + '.md')).exists():
            source_item.append('- [[%s|%s]] · %s' % ((folder_value / N.file('reading_edition')).relative_to(bank.root).as_posix(), T('nav_reading_edition'), T('nav_reading_edition_note')))
        orig = [m['path'] for m in as_list(d.get('materials')) if isinstance(m, dict) and m.get('kind') == term('original-file') and m.get('path')]
        for i, note_path_value in enumerate(orig):
            f = bank.root / note_path_value
            name_text = T('nav_original') + '-' + f.suffix.lstrip('.').upper() + (' (%s)' % T('nav_copy_n', n=i + 1) if len(orig) > 1 else '')
            source_item.append('- [%s](<%s>) · %s' % (name_text, f.relative_to(folder_value).as_posix() if f.is_relative_to(folder_value) else f.relative_to(bank.root).as_posix(), T('nav_saved_copy')))
        # fetched text originals (transcript, X post, full text) are shown as their own
        # saved copy, so the body text needs no link list. The reading edition itself is shown above.
        for m in as_list(d.get('materials')):
            if not (isinstance(m, dict) and m.get('kind') in TEXT_ORIGINALS and m.get('path')):
                continue
            f = bank.root / m['path']
            if N.sub('source_material') not in f.parts:
                continue
            name_text = TEXT_ORIGINALS[m['kind']] + '-' + f.suffix.lstrip('.').upper()
            source_item.append('- [%s](<%s>) · %s' % (name_text, f.relative_to(folder_value).as_posix() if f.is_relative_to(folder_value) else f.relative_to(bank.root).as_posix(), T('nav_saved_copy')))
        if bank.original(s):
            source_item.append('- ' + bank.original(s))
        result_out += block_text(T('nav_source_block'), source_item, 'open', number_map=False)
        statement_list = [x for x in bank.incoming['sources'].get(s, []) if bank.d(x).get('type') in STATEMENT]
        result_out += statement_blocks(bank, statement_list, lambda x: bank.statement_line(x, with_source=False), long_lists)
        result_out += disagreement_section(bank, statement_list, long_lists)
        result_out += topic_names(bank, s)
    elif t in ('person', 'organization'):
        statement_list = [x for x in bank.incoming['by'].get(s, []) if bank.d(x).get('type') in STATEMENT]
        result_out += statement_blocks(bank, statement_list, lambda x: bank.statement_line(x, with_sender=False), long_lists, by_topic=True,
                            after_value=T('nav_see_all_opinions'))
        source_items = sorted({x for f in ('authors', 'publisher') for x in bank.incoming[f].get(s, []) if bank.d(x).get('type') == 'source'},
                        key=lambda x: (bank.date_text(x) or '', x), reverse=True)
        result_out += block_text(T('nav_sources'), ['- ' + bank.source_line(x, with_author=False) for x in source_items], long_lists)
        result_out += disagreement_section(bank, statement_list, long_lists)
        if s == bank.owner_ref:
            own_items = sorted(x for x, (_, dd) in bank.nodes.items() if dd.get('type') == 'own_words')
            result_out += block_text(TYPE['own_words'], ['- ' + bank.link(x) for x in own_items], long_lists)
    elif t == 'tension':
        page_list = [x for x in (stem(y) for y in as_list(d.get('between'))) if x in bank.nodes]
        result_out += block_text(T('nav_statements'), ['- ' + bank.statement_line(x) for x in page_list], 'open')
        result_out += topic_names(bank, s)
    elif t == 'topic':
        # The topic's own overview.
        nodes = bank.incoming['topics'].get(s, [])
        own_items = sorted(x for x in nodes if bank.d(x).get('type') in STATEMENT + ('own_words',) and
                      (bank.d(x).get('origin') == N.field('origin', 'own') or bank.d(x).get('endorsement') or bank.d(x).get('type') == 'own_words'))
        result_out += block_text(T('nav_your_opinions_words'), ['- %s · %s' % (bank.link(x), bank.category_name(x)) for x in own_items], long_lists)
        statement_list = [x for x in nodes if bank.d(x).get('type') in STATEMENT and x not in own_items]
        result_out += statement_blocks(bank, statement_list, bank.topic_line, long_lists, depth_order=bank.weight)
        source_items = sorted((x for x in nodes if bank.d(x).get('type') == 'source'), key=lambda x: (bank.date_text(x) or '', x), reverse=True)
        result_out += block_text(T('nav_sources'), ['- ' + bank.source_line(x) for x in source_items], long_lists)
        result_out += disagreement_section(bank, [], long_lists, tension_list=[x for x in nodes if bank.d(x).get('type') == 'tension'], depth_name=True)
        if d.get('kind') == N.field('kind', 'domain', 'topic'):
            line_list = []
            for u in sorted(u for u, f in bank.parents.items() if f == s):
                c = collections.Counter(bank.d(x).get('type') for x in bank.incoming['topics'].get(u, []))
                line_list.append('- %s · %s' % (bank.link(u), T('nav_subdomain_counts', claims=c['claim'], opinions=c['opinion'], principles=c['first_principle'],
                                                              sources=c['source'], tensions=c['tension'])))
            result_out += block_text(T('nav_subdomains'), line_list, 'open', number_map=False)
    elif t == 'product':
        result_out += block_text(T('nav_who'), ['- %s · %s · %s' % (bank.link(x), T('nav_maker'), bank.category_name(x)) for x in bank.who(s, 'maker')], long_lists)
        source_items = sorted({x for x in bank.incoming['mentions'].get(s, []) if bank.d(x).get('type') == 'source'},
                        key=lambda x: (bank.date_text(x) or '', x), reverse=True)
        result_out += block_text(T('nav_sources'), ['- ' + bank.source_line(x) for x in source_items], long_lists)
        result_out += connections(bank, s, text_value, spring=('maker',))
        result_out += topic_names(bank, s)
    elif t == 'piece':
        statement_list = [x for x in (stem(y) for y in as_list(d.get('develops'))) if x in bank.nodes and bank.d(x).get('type') in STATEMENT]
        result_out += statement_blocks(bank, statement_list, bank.topic_line, long_lists)
        tension_queue = [x for x in (stem(y) for y in as_list(d.get('develops'))) if x in bank.nodes and bank.d(x).get('type') == 'tension']
        result_out += disagreement_section(bank, statement_list, long_lists, tension_list=sorted(set(tension_queue) | {t2 for u in statement_list for t2 in bank.incoming['between'].get(u, [])
                                                                          if bank.d(t2).get('type') == 'tension'}), depth_name=True)
        result_out += connections(bank, s, text_value, spring=('develops',))
        result_out += topic_names(bank, s)
    elif t == 'project':
        status = [(N.heading('goal'), d.get('goal')), (N.heading('next_step'), d.get('next_step')), (T('nav_where_it_stands'), d.get('paused_at'))]
        result_out += block_text(T('nav_status'), ['- **%s:** %s' % (k, re.sub(r'\s+', ' ', str(v)).strip()) for k, v in status if v and str(v).strip() not in (UNKNOWN, 'None')], 'open', number_map=False)
        writings = sorted(x for x in bank.incoming['part_of'].get(s, []) if bank.d(x).get('type') == 'piece')
        result_out += block_text(T('nav_pieces'), ['- %s · %s' % (bank.link(x), bank.category_name(x)) for x in writings], long_lists)
        # Conversations about the project from both homes, newest first (Project folders).
        log_date = lambda x: str(bank.d(x).get('updated') or bank.d(x).get('created') or '')[:10]
        logs = sorted((x for x in bank.incoming['part_of'].get(s, []) if bank.d(x).get('type') == 'conversation'), key=lambda x: (log_date(x), x), reverse=True)
        result_out += block_text(T('nav_conversations'), ['- %s · %s%s' % (bank.link(x), bank.category_name(x), ' · ' + log_date(x) if log_date(x) else '') for x in logs], long_lists)
        ind = {x for f in ('related', 'practiced_in') for x in bank.incoming[f].get(s, []) if bank.d(x).get('type') in STATEMENT}
        result_out_2 = {stem(y) for f in ('experience_for', 'at_odds_with') for y in as_list(d.get(f)) if stem(y) in bank.nodes}
        result_out += statement_blocks(bank, sorted(ind | result_out_2), bank.topic_line, long_lists)
        result_out += connections(bank, s, text_value, spring=('experience_for', 'at_odds_with'))
        result_out += topic_names(bank, s)
    elif t == 'conversation':
        # Conversation logs in a project folder: the project is in the breadcrumb; other relations and topics are shown.
        result_out += connections(bank, s, text_value, spring=('part_of',))
        result_out += topic_names(bank, s)
    elif t in CAREER:
        # The career branch: the owner, the attachments as sources, what points at the note, and all relations with their display names.
        if bank.who(s, 'held_by'):
            result_out += block_text(T('nav_who'), ['- %s · %s' % (bank.link(x), bank.category_name(x)) for x in bank.who(s, 'held_by')], long_lists)
        result_out += block_text(T('nav_source_block'), ['- ' + bank.source_line(x) for x in (stem(y) for y in as_list(d.get('sources'))) if x in bank.nodes], long_lists)
        DELIV, RES, COMP, POS = T('nav_career_deliverables'), T('nav_career_results'), T('nav_career_competences'), T('nav_career_positions')
        ind = [(DELIV, 'delivered_in'), (RES, 'achieved_in'), (RES, 'outcome_of'), (T('nav_career_recommendations'), 'about_position'),
               (COMP, 'demonstrated_in'), (COMP, 'acquired_in'), (POS, 'at_organization'), (POS, 'holds_role'),
               (POS, 'at_seniority'), (POS, 'employment_basis'), (DELIV, 'of_deliverable_type'), (RES, 'in_impact_area'),
               (COMP, 'in_competence_area'), (T('nav_career_educations'), 'awarded_degree'), (T('nav_career_organizations'), 'in_industry'), (T('nav_career_mentioned_in'), 'mentions')]
        group_list = collections.OrderedDict()
        for title_text, field_name in ind:
            for x in bank.incoming[field_name].get(s, []):
                group_list.setdefault(title_text, []).append(x)
        for title_text, xs in group_list.items():
            result_out += block_text(title_text, ['- %s · %s' % (bank.link(x), bank.category_name(x)) for x in sorted(set(xs))], long_lists)
        result_out += connections(bank, s, text_value, spring=('held_by', 'sources'))
        result_out += topic_names(bank, s)
        if CAREER_OVERVIEW_FILE in bank.nodes or (bank.root / F('overviews') / (CAREER_OVERVIEW_FILE + '.md')).exists():
            result_out += block_text(T('nav_career'), ['- [[%s]] – %s' % (CAREER_OVERVIEW_FILE, T('nav_career_overview'))], 'open', number_map=False)
    result_out += block_text(T('nav_overviews'), OVERVIEWS, 'open', number_map=False)
    while result_out and not result_out[-1]:
        result_out.pop()
    return NAV_HEADING + '\n\n' + '\n'.join(result_out)


def has_navigation(text_value):
    return bool(NAVIGATION.search(text_value))


def generated_text(text_value):
    return bool(TYPE_LINE.search(text_value) or NAVIGATION.search(text_value) or OPINION_SECTION.search(text_value) or OVERVIEW_SECTION.search(text_value))


def without_generated(text_value):
    """The text without type line and navigation – what people and agents have written.
    Unchanged if the note has nothing generated."""
    if not generated_text(text_value):
        return text_value
    text_value = OPINION_SECTION.sub('', text_value)  # written by opinion_overview.py, not by people
    text_value = OVERVIEW_SECTION.sub('', text_value)  # written by topic_overview.py, not by people
    text_value = TYPE_LINE.sub(lambda m: m.group(1), text_value, count=1)
    m = NAVIGATION.search(text_value)
    if not m:
        return text_value.rstrip() + '\n'
    before_value, nav = text_value[:m.start()], text_value[m.start():]
    # Text someone has written after the navigation is kept and moved above it.
    i = nav.rfind(LAST_LINE)
    tail = nav[i + len(LAST_LINE):].strip() if i >= 0 else ''
    return before_value.rstrip() + ('\n\n' + tail if tail else '') + '\n'


def before_navigation(body, section_text):
    """Insert a new section above »## Navigation«, or last if the note has no navigation."""
    m = NAVIGATION.search(body)
    if not m:
        return body.rstrip('\n') + '\n\n' + section_text.strip() + '\n'
    return body[:m.start()].rstrip('\n') + '\n\n' + section_text.strip() + '\n\n' + body[m.start():]


def with_navigation(text_value, line_text, nav):
    """Put the type line right under the title and the navigation last."""
    text_value = without_generated(text_value)
    m = re.search(r'(?m)^# .*\n', text_value)
    if m and line_text:
        text_value = text_value[:m.end()] + '\n' + line_text.strip() + '\n' + text_value[m.end():]
    return text_value.rstrip() + '\n\n' + nav.strip() + '\n'


def new_text(bank, s, long_lists='fold'):
    text_value = bank.nodes[s][0].read_text(encoding='utf-8')
    written_paths = without_generated(text_value)
    return with_navigation(text_value, type_line(bank, s), navigation(bank, s, written_paths, long_lists))


def own_text(bank, path, long_lists='fold'):
    """The new text for exactly this file, or None when the bank does not know the file under its name.
    Notes are looked up by file name, and when two files share a name the bank knows only one of them; writing that
    note's text into the other file would replace its content."""
    path = Path(path)
    node = bank.nodes.get(path.stem)
    if node is None or node[0].resolve() != path.resolve():
        return None
    return new_text(bank, path.stem, long_lists)


def mdlink(bank, s, label=None):
    """Plain Markdown link that both Obsidian and GitHub can follow."""
    p = bank.nodes[s][0].relative_to(bank.root).as_posix() if s in bank.nodes else s + '.md'
    return '[%s](<%s>)' % (label or s, p)


def start_text(bank, p):
    """The navigation on the front page README.md – with Markdown links, so it also works on GitHub."""
    sys_side = lambda name_text, text_value: '- [%s](<%s/%s.md>) – %s' % (name_text, F('overviews'), name_text, text_value)
    over = [sys_side(N.file('overview_opinions'), T('nav_overview_opinions')), sys_side(N.file('overview_sources'), T('nav_overview_sources')),
            sys_side(N.file('overview_people'), T('nav_overview_people')), sys_side(N.file('overview_tensions'), T('nav_overview_tensions')),
            sys_side(N.file('overview_projects'), T('nav_overview_projects')),
            sys_side(N.file('overview_topics'), T('nav_overview_topics'))]  # the topic overview comes last: the navigation is recognised by its line (LAST_LINE)
    nav = [NAV_HEADING, ''] + block_text(T('nav_domains'), ['- ' + mdlink(bank, x) for x in sorted(set(bank.domain_notes.values()))], 'open', number_map=False)
    nav += block_text(T('nav_overviews'), over, 'open', number_map=False)
    return with_navigation(p.read_text(encoding='utf-8'), None, '\n'.join(nav).rstrip())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('note_list', metavar='note', nargs='*', type=Path)
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--all', action='store_true', help='all sources, statements, tensions, people, organisations, products, topics, pieces, projects and career notes')
    ap.add_argument('--changed', action='store_true', help='only notes that the changes since HEAD (or --since) can affect')
    ap.add_argument('--since', help='commit the changes are counted from (with --changed)')
    a = ap.parse_args()
    bank = Bank(ROOT)
    if a.check:
        not_list = not_up_to_date(ROOT, bank)
        print(json.dumps({'not_up_to_date': not_list}, ensure_ascii=False, indent=1))
        sys.exit(1 if not_list else 0)
    note_list = list(a.note_list)
    if a.changed and not __import__('vcs').repository(ROOT):
        # Without Git nothing says what changed, so every note with navigation is rebuilt.
        a.changed, a.all = False, True
        note_list.append(ROOT / 'README.md')
    if a.changed:
        from scope_check import modifications
        ae = modifications(ROOT, a.since)
        note_list += affected(bank, [ROOT / x for x in ae['changed'] | ae['deleted']], a.since) + [ROOT / 'README.md']
    if a.all:
        note_list += [p for s, (p, d) in bank.nodes.items() if p.parts[len(ROOT.parts)] in NAV_FOLDERS]
    written_paths = 0; skipped = []
    for p in note_list:
        p = (ROOT / p) if not p.is_absolute() else p
        new_item = start_text(bank, p) if p.name == 'README.md' else own_text(bank, p)
        if new_item is None:  # not a note with navigation, or another note has the same file name
            skipped.append(p.relative_to(ROOT).as_posix() if p.is_relative_to(ROOT) else str(p)); continue
        if a.apply:
            if new_item != p.read_text(encoding='utf-8'):
                p.write_text(new_item, encoding='utf-8'); written_paths += 1
        else:
            print('=' * 20, p.relative_to(ROOT), '\n' + new_item)
    if a.apply:
        print(json.dumps(dict({'written': written_paths, 'notes': len(note_list)}, **({'skipped': skipped} if skipped else {})), ensure_ascii=False))
    for x in skipped:
        print('skipped: %s is not the note the navigation knows under this file name' % x, file=sys.stderr)
    sys.exit(1 if skipped else 0)


LINK = re.compile(r'\[\[([^\]]+)\]\]')


def frontmatter_target(d, top=True):
    """The stems of all wikilinks in a note's front matter and of the relation fields' targets, also when written without [[ ]]."""
    if top and isinstance(d, dict):
        result_out = frontmatter_target(d, False)
        for field_name in RELATION_FIELDS:
            result_out |= {stem(x) for x in as_list(d.get(field_name)) if isinstance(x, str)}
        return result_out
    if isinstance(d, str):
        return {stem(m) for m in LINK.findall(d)}
    if isinstance(d, dict):
        return set().union(*(frontmatter_target(v, False) for v in d.values())) if d else set()
    if isinstance(d, list):
        return set().union(*(frontmatter_target(v, False) for v in d)) if d else set()
    return set()


def affected(bank, path_list, since_value=None):
    """Notes whose navigation can change when the notes in path_list change.

    A note shows its targets and those that point at it, and a topic or source note also shows the statements' own targets
    (sender, source, tensions). Hence: the changed notes, their targets and the targets' targets, those that point at them, and
    the targets the notes had before the change (from Git), so a removed link also disappears from the other side."""
    import vcs  # without Git the earlier targets are unknown; --changed then rebuilds every note
    start, before_value = set(), set()
    for p in path_list:
        p = Path(p)
        if p.suffix != '.md':
            continue
        if p.stem in bank.nodes:
            start.add(p.stem)
        rel = p.relative_to(bank.root).as_posix() if p.is_absolute() else p.as_posix()
        r = vcs.run(bank.root, 'show', (since_value or 'HEAD') + ':' + rel, text=False)
        if r is not None and r.returncode == 0:
            try:
                before_value |= frontmatter_target(load(r.stdout.decode('utf-8', errors='replace'))[0])
            except yaml.YAMLError:
                # An earlier version with invalid front matter has no targets to remove.
                pass
    def goal_of(stem_list):
        return set().union(*(frontmatter_target(bank.nodes[s][1]) for s in stem_list if s in bank.nodes)) if stem_list else set()
    et = goal_of(start)
    result_out = start | et | goal_of(et) | before_value | goal_of(before_value & set(bank.nodes))
    for s in start:
        for field_name in bank.incoming.values():
            result_out.update(field_name.get(s, []))
    return sorted(bank.nodes[s][0] for s in result_out if s in bank.nodes and bank.nodes[s][0].parts[len(bank.root.parts)] in NAV_FOLDERS)


def not_up_to_date(root=ROOT, bank=None, note_list=None):
    """Notes with navigation whose type line or navigation no longer follows front matter. With note_list, only those they can affect."""
    bank = bank or Bank(root)
    result_out = []
    if note_list is not None:
        only_kind = {p.stem for p in affected(bank, note_list)}
    for s, (p, _) in bank.nodes.items():
        if note_list is not None and s not in only_kind:
            continue
        text_value = p.read_text(encoding='utf-8')
        if has_navigation(text_value) and new_text(bank, s) != text_value:
            result_out.append(p.relative_to(bank.root).as_posix())
    start = bank.root / 'README.md'
    if start.exists() and has_navigation(start.read_text(encoding='utf-8')) and start_text(bank, start) != start.read_text(encoding='utf-8'):
        result_out.append('README.md')
    return result_out


if __name__ == '__main__':
    main()
