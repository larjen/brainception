#!/usr/bin/env python3
"""Bank settings and schema names in the bank's locale.

Every bank has its own settings in 03-Bank/bank.json: the owner's person note, the content language,
the schema locale and an optional Git remote. That file belongs to the bank and is never exported.
The shared schema (types, relations, allowed values) lives in 00-System/types.json.

Names of folders, field values and template headings come from 00-System/schema/<locale>.json. Scripts and
skills refer to stable English keys (folder('sources'), value('endorsement', 'provisional'),
heading('counterpoint')) and get the name the bank actually uses. Sentences that scripts write into notes and
generated pages live in the section `texts`, in the content language: names(root).text('key', field=...).

Templates: the templates folder 00-System/templates/ holds the set in the bank's own locale ('<files.template> – <type>.md'); a subfolder
named after each other locale (00-System/templates/en/) holds the same set in that language, so an export can give a new
bank templates in its language. --check verifies that every set has the same types, frontmatter fields, values (named
in each set's locale), headings and wikilinks.

Why: the system is meant to be shared with other people who write in other languages. Keys keep scripts and
skills identical across banks, while each bank keeps folders and values in its own language.

  python3 00-System/scripts/bank_schema.py            # show the bank's settings and locale
  python3 00-System/scripts/bank_schema.py --check    # check settings and locale files; exit 1 on errors
  python3 00-System/scripts/bank_schema.py --types    # allowed field values in the bank's language (types.json holds keys)
"""
import explain_errors  # an error is explained in plain words above the traceback
import json
import re
import sys
import unicodedata
from pathlib import Path

# The folder of everything that is the bank's own outside the notes: settings, purpose, voice, registers, status pages
# and curation records. 00-System/ holds the program and nothing else. The name is fixed in every locale, like
# 00-System, because the settings in it name the locale.
BANK = '03-Bank'
SETTINGS = BANK + '/bank.json'
TYPES = '00-System/types.json'
LOCALES = '00-System/schema'
# The template sets: the set in the bank's schema locale at the root, every other locale's set in <locale>/. The folder
# has the same name in every locale, like the rest of the program; the file names follow the locale.
TEMPLATES = '00-System/templates'
DEFAULT_LOCALE = 'en'
SETTING_KEYS = {'owner', 'content_language', 'schema_locale', 'remote'}
# Locale sections that map a key to a name, and how they line up with types.json.
NESTED = ('statuses', 'kinds', 'optional_kinds', 'depth', 'values', 'labels')  # section -> {group: {key: name}}
FLAT = ('folders', 'endorsement', 'headings', 'phrases', 'patterns', 'terms', 'subfolders', 'career_folders', 'career_term_folders', 'files')  # section -> {key: name}
# The bank these scripts belong to. A bank without its own settings or locale files (a test fixture, a bank
# before setup) uses this bank's locale, so scripts and the folders they meet always agree.
SYSTEM_ROOT = Path(__file__).resolve().parents[2]
# The test suite pins every bank, the real one included, to one locale (run_tests.py sets it to da), so the tests'
# fixtures and expected values hold in a bank of any language.
TEST_LOCALE_ENV = 'BANK_TEST_LOCALE'


def _test_locale():
    import os
    return os.environ.get(TEST_LOCALE_ENV) or None

_cache = {}


def is_template(path):
    """True for a file in the templates folder, given as a path in the bank, relative or absolute. Templates are notes
    with placeholders: nothing validates, links, counts or changes them as notes."""
    parts = Path(path).parts
    pair = tuple(TEMPLATES.split('/'))
    return any(parts[i:i + 2] == pair for i in range(len(parts) - 1))


def _load(path):
    """Read a JSON file once per modification time, so tests that rewrite files see the change."""
    path = Path(path)
    if not path.exists():
        return None
    stamp = (str(path.resolve()), path.stat().st_mtime_ns)
    if stamp not in _cache:
        _cache[stamp] = json.loads(path.read_text(encoding='utf-8'))
    return _cache[stamp]


def settings(root):
    """The bank's own settings; an empty dict when the bank has not been set up yet."""
    return dict(_load(Path(root) / SETTINGS) or {})


def is_set_up(root):
    return (Path(root) / SETTINGS).exists()


def owner(root):
    """Id of the owner's person note, or None before setup."""
    return settings(root).get('owner')


def content_language(root):
    return settings(root).get('content_language') or DEFAULT_LOCALE


# Tesseract names languages with three letters; a language not listed falls back to English.
TESSERACT = {'da': 'dan', 'en': 'eng', 'sv': 'swe', 'no': 'nor', 'nb': 'nor', 'nn': 'nor', 'de': 'deu', 'fr': 'fra',
             'es': 'spa', 'it': 'ita', 'nl': 'nld', 'fi': 'fin', 'pt': 'por', 'pl': 'pol', 'is': 'isl'}


def ocr_languages(root):
    """The default OCR languages: the content language and English, as Tesseract codes."""
    return list(dict.fromkeys([TESSERACT.get(content_language(root), 'eng'), 'eng']))


def subtitle_languages(root):
    """The default subtitle languages in order of preference: the content language, then English."""
    return list(dict.fromkeys([content_language(root), 'en']))


def available_locales(root):
    return sorted(p.stem for p in (Path(root) / LOCALES).glob('*.json'))


def schema_locale(root, pinned=True):
    """The schema follows the setting, else the content language when a locale exists for it, else English.
    A bank that is not set up follows the bank the scripts belong to. pinned=False ignores the test suite's locale:
    for what belongs to the machine and not to a test bank, such as the folder of local environments."""
    if pinned and _test_locale():
        return _test_locale()
    if not is_set_up(root) and Path(root).resolve() != SYSTEM_ROOT and is_set_up(SYSTEM_ROOT):
        return schema_locale(SYSTEM_ROOT, pinned)
    s = settings(root)
    if s.get('schema_locale'):
        return s['schema_locale']
    lang = s.get('content_language')
    return lang if lang in (available_locales(root) or available_locales(SYSTEM_ROOT)) else DEFAULT_LOCALE


def content_locale(root):
    """The locale whose display words (labels) a bank's generated pages use: the content language when a locale exists
    for it, else English. A bank that is not set up follows the bank the scripts belong to."""
    if _test_locale():
        return _test_locale()
    if not is_set_up(root) and Path(root).resolve() != SYSTEM_ROOT and is_set_up(SYSTEM_ROOT):
        return content_locale(SYSTEM_ROOT)
    lang = settings(root).get('content_language')
    return lang if lang in (available_locales(root) or available_locales(SYSTEM_ROOT)) else DEFAULT_LOCALE


# Label groups keyed by field values: the keys of the group follow the schema locale, the words the content language.
LABEL_VALUES = {'career_term': ('kinds', 'career_term'), 'career_term_plural': ('kinds', 'career_term'),
                'source_kind': ('kinds', 'source'), 'piece_status': ('statuses', 'piece'), 'tension_status': ('statuses', 'tension'),
                'endorsement': ('endorsement', None), 'source_check': ('values', 'source_check'),
                'read_depth': ('depth', 'read_depth'), 'organization_kind_plural': ('kinds', 'organization'),
                'material': ('terms', None)}


def locale(root, lang=None):
    lang = lang or schema_locale(root)
    data = _load(Path(root) / LOCALES / f'{lang}.json') or _load(SYSTEM_ROOT / LOCALES / f'{lang}.json')
    if data is None:
        raise KeyError(f'locale file missing: {LOCALES}/{lang}.json')
    return data


def folder(root, key):
    """Folder name for a key, in the bank's language, e.g. folder(root, 'sources') for the sources folder."""
    return locale(root)['folders'][key]


def heading(root, key):
    """Template heading for a key, without the leading '## '."""
    return locale(root)['headings'][key]


def value(root, section, key, group=None):
    """Field value for a key.

    value(root, 'endorsement', 'provisional')
    value(root, 'statuses', 'confirmed-by-agent', 'tension')
    value(root, 'depth', 'full', 'read_depth')
    value(root, 'values', 'checked', 'source_check')
    """
    data = locale(root)[section]
    return (data[group] if group is not None else data)[key]


class Names:
    """All names of one bank, resolved once; for scripts that look names up in loops or at import."""

    def __init__(self, root=None):
        self.root = Path(root) if root is not None else SYSTEM_ROOT
        self.data = locale(self.root)
        self.locale = self.data['locale']
        self.words = locale(self.root, content_locale(self.root))  # display words in the content language

    def folder(self, key):
        return self.data['folders'][key]

    def sub(self, key):
        return self.data['subfolders'][key]

    def file(self, key):
        return self.data['files'][key]

    def heading(self, key):
        return self.data['headings'][key]

    def value(self, section, key, group=None):
        data = self.data[section]
        return (data[group] if group is not None else data)[key]

    def field(self, field, key, kind_name=None):
        """The name a note carries in a field, from its key.

        field('status', 'confirmed-by-agent', 'tension'), field('kind', 'owner', 'person'),
        field('endorsement', 'provisional'), field('source_check', 'checked'), field('check_depth', 'none')."""
        d = self.data
        if field == 'status':
            return d['statuses'][kind_name][key]
        if field == 'kind':
            return (d['kinds'].get(kind_name) or {}).get(key) or d['optional_kinds'][kind_name][key]
        if field == 'endorsement':
            return d['endorsement'][key]
        if field in ('read_depth', 'check_depth'):
            return d['depth'][field][key]
        return d['values'][field][key]

    def labels(self, group):
        """Display words for generated pages, in the content language.

        For groups keyed by field values (statuses, kinds, endorsement, source_check, read_depth, material) the keys are the values
        notes carry; for the others (type, relation, type_count, statement_kind) the keys are fixed English keys.
        Why: notes carry values in the schema locale, while generated pages speak the content language."""
        words = self.words['labels'][group]
        if group not in LABEL_VALUES:
            return dict(words)
        section, sub = LABEL_VALUES[group]
        names = self.data[section] if sub is None else self.data[section][sub]
        return {names[k]: v for k, v in words.items()}

    def text(self, key, **fields):
        """A sentence scripts write into notes or generated pages, in the content language, with {fields} filled in.

        Why: the bank's pages speak the content language, while the scripts that write them are shared between banks."""
        template = self.words['texts'][key]
        out = template.format(**fields) if fields else template
        if self.words['locale'] != self.locale:
            # A link to one of the bank's own pages names the file in the schema locale, which can differ from the
            # content language (a bank set up from an English export keeps an English schema).
            for k, name in self.words.get('files', {}).items():
                own = self.data['files'].get(k)
                if own and own != name:
                    out = re.sub(r'\[\[%s(?=[\]|#])' % re.escape(name), lambda m: '[[' + own, out)
        return out

    def pattern(self, key, every_language=False):
        """A regex for words people and agents write in notes, in the content language, or in every language.

        Why: a check that rejects something must find it in any language, or text in another language passes unseen.
        A check that accepts something uses only the bank's own language, or a word in another language could pass it."""
        langs = available_locales(self.root) if every_language else [self.words['locale']]
        return re.compile('|'.join('(?:%s)' % locale(self.root, x)['patterns'][key] for x in langs), re.I)

    def career_folder(self, kind_name):
        """Folder of a career type, e.g. '40-Career/Positions'."""
        return self.folder('career') + '/' + self.data['career_folders'][kind_name]

    def career_term_folder(self, kind_key):
        """Folder of a career term kind (canonical key, e.g. 'role'), under the career_term folder."""
        return self.career_folder('career_term') + '/' + self.data['career_term_folders'][kind_key]


def letters(s, root=None):
    """Write out the letters the locale files name in their `letters` table ('æ' -> 'ae'), before a name is cut down to
    a-z for an id or a file name. The tables of every locale file count, whatever language the bank is set up in.
    Why: a name keeps its letters in any bank, so the same person or title gets the same id in a Danish and an English
    bank, and a new language brings its letters with its locale file instead of a change in every script."""
    root = Path(root) if root else SYSTEM_ROOT
    for lang in available_locales(root):
        for letter, written in (locale(root, lang).get('letters') or {}).items():
            s = s.replace(letter, written)
    return s


def page_id(title):
    """The id of a system page, made from its title: 'My page' -> 'system-my-page'."""
    s = letters(title.lower())
    return 'system-' + re.sub('[^a-z0-9]+', '-', unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode()).strip('-')


_TERMS = {}


def term(key):
    """A technical value or path in the bank's language, e.g. term('transcript') -> 'transcript'.
    The argument is the English word (`terms` in the locale files). Data keys are always English and are never looked up.
    Why: a bank keeps the words its notes, registers and commands already use, while a new bank gets its own language."""
    if not _TERMS:
        _TERMS.update(locale(SYSTEM_ROOT)['terms'])
    return _TERMS[key]


def own_term(key):
    """term() in the bank's own locale, also under the test suite's pinned locale: for what belongs to this bank and
    not to a test bank, such as the local environments in .local/ and this bank's own registers."""
    return locale(SYSTEM_ROOT, schema_locale(SYSTEM_ROOT, pinned=False))['terms'][key]


def names(root=None):
    """Names of a bank; without root, of the bank the scripts belong to."""
    return Names(root)


def key_of(root, section, name, group=None):
    """Reverse lookup: the key behind a name the bank uses, or None."""
    data = locale(root)[section]
    data = data.get(group, {}) if group is not None else data
    return next((k for k, v in data.items() if v == name), None)


def _shape(data):
    """Keys of every section, so locales can be compared."""
    shape = {}
    for section in FLAT:
        shape[section] = set(data.get(section, {}))
    for section in NESTED:
        for group, names in data.get(section, {}).items():
            shape[f'{section}.{group}'] = set(names)
    return shape


def _fields(template):
    import string
    return sorted({f for _, f, _, _ in string.Formatter().parse(template) if f})


def check(root):
    """Errors in the bank's settings and locale files. A bank without bank.json is not set up and gives none."""
    root = Path(root)
    errors = []
    locales = available_locales(root)
    if not locales:
        return [f'{LOCALES}: no locale files'] if is_set_up(root) else []
    shapes = {lang: _shape(locale(root, lang)) for lang in locales}
    base_lang = locales[0]
    for lang in locales:
        data = locale(root, lang)
        if data.get('locale') != lang:
            errors.append(f'{LOCALES}/{lang}.json: locale field says {data.get("locale")!r}')
        for part in sorted(set(shapes[base_lang]) | set(shapes[lang])):
            a, b = shapes[base_lang].get(part, set()), shapes[lang].get(part, set())
            if a != b:
                errors.append(f'{LOCALES}/{lang}.json: keys in {part} differ from {base_lang}: {sorted(a ^ b)}')
        texts = data.get('texts', {})
        if set(texts) != set(locale(root, base_lang).get('texts', {})):
            errors.append(f'{LOCALES}/{lang}.json: keys in texts differ from {base_lang}: '
                          f'{sorted(set(texts) ^ set(locale(root, base_lang).get("texts", {})))}')
        for key, template in texts.items():
            other = locale(root, base_lang).get('texts', {}).get(key)
            if other is not None and _fields(template) != _fields(other):
                errors.append(f'{LOCALES}/{lang}.json: texts.{key} has other {{fields}} than {base_lang}')
        for section in FLAT:
            names = list(data.get(section, {}).values())
            if len(names) != len(set(names)):
                errors.append(f'{LOCALES}/{lang}.json: duplicate names in {section}')
        for section in NESTED:
            if section == 'labels':
                continue  # display words may repeat (a relation and a career term can both read 'role')
            for group, names in data.get(section, {}).items():
                if len(names.values()) != len(set(names.values())):
                    errors.append(f'{LOCALES}/{lang}.json: duplicate names in {section}.{group}')
    if not is_set_up(root):
        return errors
    s = settings(root)
    unknown = set(s) - SETTING_KEYS
    if unknown:
        errors.append(f'{SETTINGS}: unknown settings {sorted(unknown)}')
    if not s.get('owner'):
        errors.append(f'{SETTINGS}: owner missing')
    lang = schema_locale(root)
    if lang not in locales:
        return errors + [f'{SETTINGS}: schema_locale {lang!r} has no locale file']
    # types.json lists keys; the active locale must name exactly those keys (all locales share the same keys).
    raw = _load(root / TYPES) or {}
    active = locale(root, lang)
    for section, group, sub in _value_lists(raw):
        names = active.get(section, {})
        names = names.get(group, {}) if group is not None else names
        keys = raw[section][sub] if section == 'depth' else (raw[section][group] if group is not None else raw[section])
        where = section + (f'.{sub or group}' if (sub or group) else '')
        missing = sorted(set(keys) - set(names))
        if missing:
            errors.append(f'{LOCALES}/{lang}.json: {where} has no name for keys in types.json: {missing}')
        if (sub is None or sub == group) and set(names) - set(keys):
            errors.append(f'{LOCALES}/{lang}.json: {where} names keys types.json does not list: {sorted(set(names) - set(keys))}')
    return errors + check_templates(root)


# types.json value lists that hold keys, and the locale group that names them: (section, locale group, depth list).
DEPTH_LISTS = {'read_depth': 'read_depth', 'check_depth': 'check_depth', 'read_depth_needs_scope': 'read_depth',
               'context_read_depths': 'read_depth', 'located_check_depths': 'check_depth'}


def _template_parts(text):
    """Frontmatter as (field, value) lines, headings and wikilink targets of a template."""
    import re
    m = re.match(r'---\n(.*?)\n---\n', text, re.S)
    front = [tuple(x.strip() for x in line.split(':', 1)) if not line.startswith('- ') else ('-', line[2:].strip())
             for line in (m.group(1).splitlines() if m else [])]
    body = text[m.end():] if m else text
    heads = [h for h in re.findall(r'(?m)^#+ (.+)$', body)]
    links = sorted(x for x in re.findall(r'\[\[([^\]|#]+)', text) if not x.startswith('<'))  # <Title> is a placeholder
    return front, heads, links


def check_templates(root):
    """Every locale's template set matches the bank's own set in the templates folder.
    Why: an export hands a new bank the set in its language; the sets must not drift apart."""
    root = Path(root)
    own = schema_locale(root)
    if own not in available_locales(root):
        return []
    base = locale(root, own)
    folder = root / TEMPLATES
    if not folder.is_dir():
        return []
    errors = []
    prefix = base['files']['template'] + ' – '
    own_set = {p.name[len(prefix):-3]: p for p in folder.glob(prefix + '*.md')}
    for lang in available_locales(root):
        sub = folder / lang
        if lang == own or not sub.is_dir():
            continue
        other = locale(root, lang)
        oprefix = other['files']['template'] + ' – '
        other_set = {p.name[len(oprefix):-3]: p for p in sub.glob(oprefix + '*.md')}
        for kind_name in sorted(set(own_set) ^ set(other_set)):
            errors.append(f'templates: {kind_name} is in only one of {folder.name} and {folder.name}/{lang}')
        # Value names in our locale -> the names the other locale may use for them.
        words = {}
        for section in ('statuses', 'kinds', 'optional_kinds', 'depth', 'values'):
            for group, names in base.get(section, {}).items():
                for key, name in names.items():
                    words.setdefault(name, set()).add(other[section][group][key])
        for key, name in base.get('endorsement', {}).items():
            words.setdefault(name, set()).add(other['endorsement'][key])
        heads = {name: other['headings'][key] for key, name in base['headings'].items()}
        for kind_name in sorted(set(own_set) & set(other_set)):
            where = f'templates/{lang}/{kind_name}'
            (f1, h1, l1), (f2, h2, l2) = (_template_parts(p.read_text(encoding='utf-8')) for p in (own_set[kind_name], other_set[kind_name]))
            if [k for k, _ in f1] != [k for k, _ in f2]:
                errors.append(f'{where}: frontmatter fields differ')
            else:
                for (k, a), (_, b) in zip(f1, f2):
                    if k == 'id' or (k == 'locale' and b == lang and a == own):
                        continue
                    if k == 'type':  # types are keys, the same in every locale
                        if a != b:
                            errors.append(f'{where}: type is {b!r}, expected {a!r}')
                        continue
                    if (b not in words[a]) if a in words else a != b:
                        errors.append(f'{where}: {k} is {b!r}, expected the {lang} name for {a!r}')
            if len(h1) != len(h2):
                errors.append(f'{where}: {len(h2)} headings, {folder.name} has {len(h1)}')
            else:
                for a, b in zip(h1, h2):
                    if a in heads and heads[a] != b:
                        errors.append(f'{where}: heading {b!r}, expected {heads[a]!r}')
            if l1 != l2:
                errors.append(f'{where}: wikilinks differ')
    return errors


def _value_lists(raw):
    yield 'endorsement', None, None
    for section in ('statuses', 'kinds', 'optional_kinds', 'values'):
        for group in raw.get(section, {}):
            yield section, group, None
    for sub, group in DEPTH_LISTS.items():
        if sub in raw.get('depth', {}):
            yield 'depth', group, sub


def rule_start(root, key):
    """The date from which a rule applies in this bank (types.json "rule_start"); notes from before keep their form.
    Why: a new rule is not applied backwards to notes written under the old one; a new bank has its own start date.
    Without a date the rule applies to everything."""
    return str(((_load(Path(root) / TYPES) or {}).get('rule_start') or {}).get(key) or '0000-00-00')


def types(root, lang=None):
    """types.json with every value list in the bank's language.

    Why: types.json is shared between banks and lists stable English keys (provisional, confirmed-by-agent ...);
    notes carry the names of the bank's own locale. Scripts read allowed values through this function, never raw."""
    import copy
    raw = _load(Path(root) / TYPES)
    if raw is None:
        raise FileNotFoundError(f'{TYPES} missing in {root}')
    out = copy.deepcopy(raw)
    loc = locale(root, lang)
    for section, group, sub in _value_lists(raw):
        names = loc[section][group] if group is not None else loc[section]
        if section == 'depth':
            out['depth'][sub] = [names[k] for k in raw['depth'][sub]]
        elif group is not None:
            out[section][group] = [names[k] for k in raw[section][group]]
        else:
            out[section] = [names[k] for k in raw[section]]
    return out


def write_settings(root, owner, content_language, schema_locale=None, remote=None, locales_from=None):
    """Write bank.json, and copy the locale files from another bank when given (setup and test fixtures)."""
    root = Path(root)
    if locales_from is not None:
        dest = root / LOCALES
        dest.mkdir(parents=True, exist_ok=True)
        for src in sorted((Path(locales_from) / LOCALES).glob('*.json')):
            (dest / src.name).write_bytes(src.read_bytes())
    data = {'owner': owner, 'content_language': content_language}
    if schema_locale:
        data['schema_locale'] = schema_locale
    if remote:
        data['remote'] = remote
    (root / SETTINGS).parent.mkdir(parents=True, exist_ok=True)
    (root / SETTINGS).write_text(json.dumps(data, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    return data


def main():
    if {'-h', '--help'} & set(sys.argv[1:]):
        print(__doc__.strip())
        return
    root = Path(__file__).resolve().parents[2]
    if '--types' in sys.argv[1:]:
        t = types(root)
        print(json.dumps({k: t[k] for k in ('statuses', 'kinds', 'optional_kinds', 'endorsement', 'values', 'depth') if k in t}, ensure_ascii=False, indent=1))
        return
    if '--check' in sys.argv[1:]:
        errors = check(root)
        print(json.dumps({'errors': errors}, ensure_ascii=False, indent=1))
        sys.exit(1 if errors else 0)
    print(json.dumps({'set_up': is_set_up(root), 'owner': owner(root), 'content_language': content_language(root),
                      'schema_locale': schema_locale(root), 'locales': available_locales(root)}, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()


# The files whose first-line heading is the bank's name: neutral in an export, the bank folder's name after setup.
TITLED = ('AGENTS.md', 'CLAUDE.md')
# Rule notes whose tables fill up with the bank's own note titles: an export empties the tables, an update keeps the rows.
EMPTIED = ('00-System/Relation proposals.md',)


def retitle(path, title):
    """Replace a file's first-line heading with the title."""
    if path.is_file():
        text = path.read_text(encoding='utf-8')
        if text.startswith('# '):
            path.write_text('# ' + title + text[text.find('\n'):] if '\n' in text else '# ' + title, encoding='utf-8')
