#!/usr/bin/env python3
"""Render system text from one schema locale to another: skills, rule notes and AGENTS.md.

Skills and rules are written in English, but they name folders, files, headings and field values in the schema locale
of the bank they come from (`10-Sources`, `## Counterpoint`, `checked`). An exported bank records that locale in
00-System/export.json, and setup renders the text to the new bank's schema locale. Names are replaced only where they
are names: in code spans, in wikilink targets, in link paths and in the values of a note's front matter fields; plain
prose is left alone.
Technical values and paths are under `terms` in the locale files; scripts look them up with bank_schema.term().
Words that are the same in every bank (e.g. a name that must not change) are written in double backticks (``text``), or in a code block whose info string has the word `fixed`, and are never
rendered. Set phrases (`phrases` in the locale files, e.g. the line that marks the agent's counterpoint) are rendered when
they are the whole of a code span or of »…«; a phrase of several words also inside a code span or a code block.
In a skill's description only paths that begin with a numbered or hidden folder are rendered.
Why: the export stays a faithful copy that is easy to compare on a later import, and each bank still reads its own names.

  python3 .scripts/render_locale.py --from da --to en [--root PATH] [--check]
"""
import argparse
import ast
import io
import json
import re
import sys
import tokenize
from pathlib import Path
from urllib.parse import unquote

import bank_schema

FLAT = ('folders', 'subfolders', 'files', 'career_folders', 'career_term_folders', 'endorsement', 'headings', 'terms')
NESTED = ('statuses', 'kinds', 'optional_kinds', 'depth', 'values')
FIELDS = ('origin', 'method', 'status', 'kind', 'source_check', 'confidence', 'endorsement', 'read_depth', 'check_depth')
WORD = r'[\w-]'
# Names that are also English words, or too common to be a name in prose. They are rendered in code, where a name stands
# alone, but not in a script's docstrings and comments, where they can be part of an English sentence.
PROSE = {'antal', 'art', 'bank', 'brug', 'del', 'dele', 'ens', 'fil', 'fra', 'fund', 'grad', 'guide', 'lag', 'medium',
         'ny', 'nye', 'ord', 'rester', 'side', 'sider', 'tal', 'til', 'test', 'virker'}


def bounded(names):
    """A regex for the names, longest first. A name that begins or ends with a hyphen or a full stop is part of a longer
    word there (`-checked.txt`, `queue-file-`), so only its other end must be a boundary."""
    one = lambda n: ((r'(?<!%s)' % WORD if n[0].isalnum() else '') + re.escape(n) + (r'(?!%s)' % WORD if n[-1].isalnum() else ''))
    return re.compile('(%s)' % '|'.join(map(one, sorted(names, key=len, reverse=True)))) if names else None


def protected(root):
    """Words that are never rendered, because system text also uses them as keys: types, relations, field names and the
    locale files' own keys (an English name such as `opinion` is also a type key)."""
    root = Path(root)
    words = set()
    raw = json.loads((root / bank_schema.TYPES).read_text(encoding='utf-8'))
    words |= set(raw.get('types', [])) | set(raw.get('relations', []))
    for lang in bank_schema.available_locales(root):
        loc = bank_schema.locale(root, lang)
        for s in FLAT:
            words |= set(loc.get(s, {}))
        for s in NESTED:
            for g, d in loc.get(s, {}).items():
                words |= {g} | set(d)
    for p in (root / bank_schema.locale(root, bank_schema.schema_locale(root))['folders']['templates']).rglob('*.md'):
        t = p.read_text(encoding='utf-8')
        if t.startswith('---\n'):
            words |= set(re.findall(r'(?m)^([a-z_]+):', t.split('\n---', 1)[0]))
    return words


def name_keys(root, src, dst, protect=True):
    """{name in src: (name in dst, key path)} for every schema name that differs. The key path is the place of the name
    in the locale files, e.g. ['folders', 'sources'] or ['statuses', 'piece', 'done']. Names that are not one-to-one,
    and names that are also keys (protected), are left out."""
    a, b = bank_schema.locale(root, src), bank_schema.locale(root, dst)
    keep = protected(root) if protect else set()
    pairs, paths = {}, {}
    for s in FLAT:
        for k, v in a.get(s, {}).items():
            if isinstance(v, str) and isinstance(b.get(s, {}).get(k), str):
                pairs.setdefault(v, set()).add(b[s][k])
                paths.setdefault((v, b[s][k]), [s, k])
    for s in NESTED:
        for g, d in a.get(s, {}).items():
            for k, v in d.items():
                w = b.get(s, {}).get(g, {}).get(k)
                if w is not None:
                    pairs.setdefault(v, set()).add(w)
                    paths.setdefault((v, w), [s, g, k])
    targets = {}
    for v, ws in pairs.items():
        for w in ws:
            targets.setdefault(w, set()).add(v)
    return {v: (next(iter(ws)), paths[(v, next(iter(ws)))]) for v, ws in pairs.items()
            if len(ws) == 1 and next(iter(ws)) != v and len(targets[next(iter(ws))]) == 1 and v not in keep}


def name_map(root, src, dst, protect=True):
    """{name in src: name in dst} for every schema name that differs (see name_keys)."""
    return {v: w for v, (w, _) in name_keys(root, src, dst, protect).items()}


def name_at(root, lang, path):
    """The name at a key path in a locale, e.g. name_at(root, 'da', ['folders', 'sources'])."""
    node = bank_schema.locale(root, lang)
    for k in path:
        node = node[k]
    return node


GLOSS_STOP = {'the', 'a', 'an', 's', 'of', 'to', 'in', 'on', 'by', 'and', 'or', 'is', 'it', 'as'}


class Renderer:
    def __init__(self, root, src, dst):
        self.map = name_map(root, src, dst)
        self.dropped = []  # (text, kept) for each gloss left out
        self.fields = name_map(root, src, dst, protect=False)  # a front matter value is always a value, never a key
        a, b = (bank_schema.locale(root, x).get('phrases', {}) for x in (src, dst))
        self.phrases = {v: b[k] for k, v in a.items() if b.get(k, v) != v}
        self._init_rx()

    def plain(self, s):
        """The rendered text itself; a Recorder strips its marks here."""
        return s

    def gloss_mark(self, removed):
        """What stands where a gloss was left out; a Recorder marks the place."""
        return ''

    def _init_rx(self):
        self.phrase_rx = bounded([v for v in self.phrases if ' ' in v])
        self.rx = bounded(list(self.map))
        self.prose_rx = bounded([n for n in self.map if n not in PROSE])

    def words(self, s):
        return self.rx.sub(lambda m: self.map[m[1]], s) if self.rx else s

    def code(self, s):
        """Code: a set phrase as a whole, else the phrases of several words and the names in it."""
        if s in self.phrases:
            return self.phrases[s]
        return self.words(self.phrase_rx.sub(lambda m: self.phrases[m[1]], s) if self.phrase_rx else s)

    def python(self, src):
        """A script's docstrings and comments; the code itself looks names up and is never changed.
        Why: they say which values a script takes, and `--help` shows them."""
        say = lambda s: self.prose_rx.sub(lambda m: self.map[m[1]], s) if self.prose_rx else s
        lines = src.splitlines(keepends=True)
        docs = {(n.body[0].value.lineno, n.body[0].value.end_lineno) for n in ast.walk(ast.parse(src))
                if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and n.body
                and isinstance(n.body[0], ast.Expr) and isinstance(getattr(n.body[0].value, 'value', None), str)}
        for t in reversed(list(tokenize.generate_tokens(io.StringIO(src).readline))):
            (r, c), (r2, c2) = t.start, t.end
            if t.type != tokenize.COMMENT and not (t.type == tokenize.STRING and (r, r2) in docs):
                continue
            whole = ''.join(lines[r - 1:r2])
            end = len(whole) - len(lines[r2 - 1]) + c2
            lines[r - 1:r2] = [whole[:c] + say(whole[c:end]) + whole[end:]] + [''] * (r2 - r)
        return ''.join(lines)

    def unglossed(self, part):
        """In the bank's own language a short English gloss explains a name: `Done` (done), »jeg synes« ("I think"),
        (`reopened`, reopened). When the name is rendered, the gloss says it twice and is left out. A name that is not
        rendered keeps its gloss."""
        def rendered(code, quote):
            return self.code(code) if code else self.phrases.get(quote, self.map.get(quote, quote))
        def words(s):
            return [w for w in re.findall(r'[a-z0-9]+', s.lower()) if w not in GLOSS_STOP]
        def gloss(g, new):
            """English, and at least half its words are in the rendered name: then it only repeats the name."""
            g, n = words(g), set(words(self.plain(new)))
            return g and all(w.isascii() for w in g) and sum(w in n for w in g) * 2 >= len(g)
        def after(m):
            name, new = m[2] or m[3], rendered(m[2], m[3])
            if new != name and gloss(m[4] or m[5], new):
                self.dropped.append((m[0], m[1]))
                return m[1] + self.gloss_mark(m[0][len(m[1]):])
            return m[0]
        def inside(m):
            if self.code(m[1]) != m[1] and gloss(m[2], self.code(m[1])):
                self.dropped.append((m[0], '(`%s`)' % m[1]))
                return '(`%s`%s)' % (m[1], self.gloss_mark(', ' + m[2]))
            return m[0]
        part = re.sub(r'(`([^`\n]+)`|»([^«»\n]+)«) \((?:"([^"\n]+)"|([^()\n]+))\)', after, part)
        return re.sub(r'\(`([^`\n]+)`, ([^()`\n]+)\)', inside, part)

    def path(self, p, encode=False):
        """A link path: every segment, and a file segment's stem, by name. Spaces are written %20 when the path was
        encoded or must be (a Markdown link without angle brackets)."""
        encode = encode or '%20' in p
        out = []
        for seg in unquote(p).split('/'):
            stem, dot, ext = seg.rpartition('.') if seg.endswith('.md') else (seg, '', '')
            out.append(self.words(stem) + (dot + ext if dot else ''))
        q = '/'.join(out)
        return q.replace(' ', '%20') if encode else q

    def text(self, t):
        fm, body = '', t
        if t.startswith('---\n') and '\n---\n' in t[4:]:
            end = t.index('\n---\n', 4) + 5
            fm, body = t[:end], t[end:]
            fm = re.sub(r'(?m)^(\s*(?:%s): *)(\S.*)$' % '|'.join(FIELDS), lambda m: m[1] + self.fields.get(m[2], m[2]), fm)
            fm = re.sub(r'(?m)^description: .*$', lambda m: re.sub(r'(?:\b\d\d-|(?<!\S)\.[a-z]+/)[^\s,;)]+', lambda x: self.words(x[0]), m[0]), fm)
        parts = re.split(r'(```.*?```)', body, flags=re.S)
        for i, part in enumerate(parts):
            if i % 2:  # fenced code is code throughout, unless its info string says `fixed`
                parts[i] = part if 'fixed' in part.split('\n', 1)[0].split() else self.code(part)
                continue
            part = self.unglossed(part)
            part = re.sub(r'(`+)([^`\n]+?)\1', lambda m: m[0] if len(m[1]) > 1 else m[1] + self.code(m[2]) + m[1], part)
            part = re.sub(r'»([^«»\n]+)«', lambda m: '»' + self.phrases.get(m[1], self.map.get(m[1], m[1])) + '«', part)
            part = re.sub(r'\[\[([^\]|#\n]+)([^\]\n]*)\]\]', lambda m: '[[' + self.path(m[1]) + m[2] + ']]', part)
            part = re.sub(r'\[([^\]\n]*)\]\((<?)([^)\s>]+)', lambda m: '[' + self.map.get(m[1], m[1]) + '](' + m[2] + self.path(m[3], not m[2]), part)
            # In the bank's own language an English word explains a name (`Emner` (topics)); rendered, it would be said twice.
            part = re.sub(r'(`([^`\n]+)`|»([^«»\n]+)«) \(([^()\n]+)\)',
                          lambda m: m[1] + self.gloss_mark(m[0][len(m[1]):]) if self.plain(m[2] or m[3]).lower() == m[4].lower() else m[0], part)
            parts[i] = part
        return fm + ''.join(parts)


OPEN, SEP, CLOSE = '\ue000', '\ue001', '\ue002'
MARK = re.compile(OPEN + '(.)' + SEP + '([^' + OPEN + CLOSE + ']*)' + CLOSE)
FIRST_SLOT = 0xF0000  # the slot number is one private-use character, so it is never a word


class RecordError(Exception):
    pass


class Recorder(Renderer):
    """A Renderer that marks every name it renders with its key path, and every gloss it leaves out with the gloss.
    record() turns the marks into the shown text and a list of places, so a bank can later put names back in any
    locale without the original text."""

    def __init__(self, root, src, dst):
        super().__init__(root, src, dst)
        self.slots = []
        keyed = name_keys(root, src, dst)
        fielded = name_keys(root, src, dst, protect=False)
        a = bank_schema.locale(root, src).get('phrases', {})
        self.map = {v: self._slot(('name', path, w)) for v, (w, path) in keyed.items()}
        self.fields = {v: self._slot(('name', path, w)) for v, (w, path) in fielded.items()}
        self.phrases = {v: self._slot(('name', ['phrases', k], self.phrases[v])) for k, v in a.items() if v in self.phrases}
        self._init_rx()

    def _slot(self, what):
        self.slots.append(what)
        return OPEN + chr(FIRST_SLOT + len(self.slots) - 1) + SEP + (what[2] if what[0] == 'name' else '') + CLOSE

    def plain(self, s):
        return MARK.sub(lambda m: m[2], s)

    def gloss_mark(self, removed):
        return self._slot(('gloss', removed))

    def places(self, marked):
        """The shown text and its places: [position, length, key path] for a name ([..., 'url'] when the name stands
        with %20 for spaces in a link) and [position, text] for a gloss left out."""
        out, places, at, pos = [], [], 0, 0
        for m in MARK.finditer(marked):
            out.append(marked[at:m.start()])
            pos += m.start() - at
            kind = self.slots[ord(m[1]) - FIRST_SLOT]
            if kind[0] == 'gloss':
                places.append([pos, kind[1]])
            else:
                shown, name = m[2], kind[2]
                if shown == name:
                    places.append([pos, len(shown), kind[1]])
                elif shown == name.replace(' ', '%20'):
                    places.append([pos, len(shown), kind[1], 'url'])
                else:
                    raise RecordError('a name was changed after it was rendered: %r' % shown)
                out.append(shown)
                pos += len(shown)
            at = m.end()
        out.append(marked[at:])
        text = ''.join(out)
        if OPEN in text or SEP in text or CLOSE in text:
            raise RecordError('a name was rendered inside another name')
        return text, places


def record(root, src, dst, text, python=False):
    """Render text from src to dst and return (shown text, places); see Recorder.places."""
    r = Recorder(root, src, dst)
    return r.places(r.python(text) if python else r.text(text))


def replay(root, text, places, lang, shown):
    """Put the names back into a shown text in the locale lang. A gloss left out comes back when lang is not the locale
    the text is shown in, since the name it explains is then not the gloss's own word again."""
    out, at = [], 0
    for place in places:
        pos = place[0]
        out.append(text[at:pos])
        if isinstance(place[1], str):
            if lang != shown:
                out.append(place[1])
            at = pos
        else:
            name = name_at(root, lang, place[2])
            out.append(name.replace(' ', '%20') if place[3:] == ['url'] else name)
            at = pos + place[1]
    out.append(text[at:])
    return ''.join(out)


def system_files(root):
    """The system text a bank renders: skills, AGENTS.md, CLAUDE.md and the rule notes in 00-System."""
    root = Path(root)
    files = sorted((root / '.claude/skills').rglob('*.md')) + [root / 'AGENTS.md', root / 'CLAUDE.md']
    files += sorted(p for p in (root / '00-System').glob('*.md'))
    return [p for p in files if p.is_file()]


def script_files(root):
    """The scripts whose docstrings and comments a bank renders. Tests keep theirs: they describe their own examples."""
    return sorted(p for p in (Path(root) / '.scripts').glob('*.py') if not p.name.startswith('test'))


def render_bank(root, src, dst, files=None, write=True):
    """Render the files in place; returns the changed paths."""
    r = Renderer(root, src, dst)
    changed = []
    for p in files if files is not None else system_files(root) + script_files(root):
        t = p.read_text(encoding='utf-8')
        n = r.python(t) if p.suffix == '.py' else r.text(t)
        if n != t:
            changed.append(p)
            if write:
                p.write_text(n, encoding='utf-8')
    return changed


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--from', dest='src', required=True)
    ap.add_argument('--to', dest='dst', required=True)
    ap.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument('--check', action='store_true', help='write nothing; list the files that would change')
    a = ap.parse_args()
    changed = render_bank(a.root, a.src, a.dst, write=not a.check)
    print(json.dumps({'changed': [p.relative_to(a.root).as_posix() for p in changed]}, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
