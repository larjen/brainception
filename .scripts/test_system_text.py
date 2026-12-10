#!/usr/bin/env python3
"""System text and scripts agree on names and values in every language, not only in the bank's own."""
import ast
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import bank_schema
import export_bank
import improvement_register
import render_locale
import run_tests
from validate import AI_ACTIONS

ROOT = Path(__file__).resolve().parents[1]
LIST = json.loads((ROOT / '.scripts/export_list.json').read_text(encoding='utf-8'))

# Files where Danish words are text and not values: search synonyms, and the renderer's list of words left alone in prose.
WORD_LISTS = {'search.py', 'render_locale.py'}
# Pages that exist in every bank, besides the rule notes and the pages named in the locale files.
PAGES = {'README', 'Purpose', 'Voice'}
EXAMPLES = {'A', 'B', 'x', 'Log', 'Start', '...'}  # names used as examples

# Danish that stays in an English bank: letters to check after OCR and Obsidian's menu.
DANISH_EXAMPLES = ('Bogmærk den aktive fane',)

# Danish words that could stand as keys and are not English words.
DANISH_IN_KEYS = set('''aendret afklaret afsnit antal beskrivelse beslutninger bilag billede dato dokument dybde ejer ejerens emne emner
    felt felter fil filer fodnote forekomster forfatter forfattere forslag fra gem grundlag hentet huller indhold kilde kilder koe
    laeseudgave mangler mappe mapper modspil navn noder noter oprydninger poster rester roedder sider sidesammenligning skift
    slettet soegeord stillinger sti stier tekst tekststed tidligere titel udgiver udgivet udsnit ukendt vaerdi vaerdier
    vaerktoej versioner'''.split())
# Danish words in folder names, also as a part of a name.
DANISH_FOLDERS = DANISH_IN_KEYS | set('''arbejde arkiv fuld historik indbakke kildemateriale kontroller kuratering lokal materiale modeller
    projekter samtaler skabeloner skrump tekstudtraek'''.split())


def system_texts():
    """The skills, rules and templates that an export contains."""
    rules = {ROOT / p for p in LIST['include'] if p.endswith('.md') and '*' not in p}
    templates = (ROOT / bank_schema.names(ROOT).folder('templates')).rglob('*.md')
    return sorted({*(ROOT / '.claude/skills').rglob('*.md'), *(p for p in rules if p.is_file()), *templates})


class SystemText(unittest.TestCase):
    def setUp(self):
        self.render = render_locale.Renderer(ROOT, 'da', 'en')

    def test_fixed_values_are_not_rendered(self):
        self.assertEqual(self.render.text('Set `afvist` or ``afvist``.\n'), 'Set `rejected` or ``afvist``.\n')
        block = '```json fixed\n{"status": "kontrolleret"}\n```\n'
        self.assertEqual(self.render.text(block), block)
        self.assertIn('"checked"', self.render.text(block.replace(' fixed', '')))

    def test_scripts_look_up_schema_names(self):
        names = set(render_locale.name_map(ROOT, 'da', 'en', protect=False))
        excluded = {Path(p).name for p in LIST['exclude']}
        wrong = []
        for p in sorted((ROOT / '.scripts').glob('*.py')):
            if p.name.startswith('test') or p.name in excluded | WORD_LISTS:
                continue
            for n in ast.walk(ast.parse(p.read_text(encoding='utf-8'))):
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value in names:
                    wrong.append('%s:%d %s' % (p.name, n.lineno, n.value))
        self.assertEqual(wrong, [], 'look the name up with bank_schema (term() for a technical value, key or path)')

    def test_register_values_in_english_text(self):
        # The register's values follow the bank's language, so an English skill names the values an English bank accepts.
        values = bank_schema.locale(ROOT, 'en')['values']
        known = set(values['register_status'].values())
        for name in ('improve-bank', 'log-improvement'):
            text = self.render.text((ROOT / '.claude/skills' / name / 'SKILL.md').read_text(encoding='utf-8'))
            used = set(re.findall(r'--status ([^\s`"]+)', text))
            self.assertTrue(used, name)
            self.assertEqual(used - known, set(), name)
        table = re.findall(r'(?m)^\| `([^`]+)` \| ', text.split('| Kind | When |')[1].split('\n\n')[0])
        self.assertEqual(set(table), set(values['register_category'].values()))
        for word in values['register_consequence'].values():
            self.assertIn('`%s`' % word, text)

    def test_phrases_match_the_texts_scripts_write(self):
        da, en = (bank_schema.locale(ROOT, x) for x in ('da', 'en'))
        plain = lambda s: re.sub(r'<[^>]+>|\{[^}]+\}|…', '*', s).strip(' .')
        texts = {plain(v): plain(en['texts'][k]) for k, v in da['texts'].items()}
        for key, phrase in da['phrases'].items():
            if plain(phrase) in texts:
                self.assertEqual(plain(en['phrases'][key]), texts[plain(phrase)], key)
        self.assertIn(plain(da['phrases']['counterpoint_line']), texts)  # the comparison does find texts
        self.assertEqual(self.render.text('Write »Intet« or `Intet`, not Intet.'), 'Write »Nothing« or `Nothing`, not Intet.')

    def test_no_new_danish_in_english_text(self):
        # Danish letters are a sure sign; the exceptions are examples of Danish and headings quoted from Danish notes.
        _, spec = export_bank.selection(ROOT)
        found = []
        for p in system_texts():
            if bank_schema.names(ROOT).folder('templates') in p.parts:
                continue  # the template sets have their own languages
            text = export_bank.neutral_head(export_bank.strip_front_matter(p.read_text(encoding='utf-8'),
                                                                           set(spec['strip_front_matter'])), p.stem, '2026-01-01')
            text = re.sub(r'``[^`\n]+``', '', self.render.text(text))
            found += ['%s: %s' % (p.relative_to(ROOT).as_posix(), line.strip()[:120]) for line in text.splitlines()
                      if re.search('[æøåÆØÅ]', line) and not any(x in line for x in DANISH_EXAMPLES)]
        self.assertEqual(found, [], 'write it in English, or add the name or phrase to both locale files')

    def test_actions_in_ontology(self):
        text = self.render.text((ROOT / '00-System/Ontology.md').read_text(encoding='utf-8'))
        row = re.search(r'(?m)^\| `action` \| (.*?)\(', text)[1]
        self.assertEqual(set(re.findall(r'`([^`]+)`', row)), {self.render.map.get(x, x) for x in AI_ACTIONS})

    def test_terms_exist_and_agree(self):
        da, en = (bank_schema.locale(ROOT, x)['terms'] for x in ('da', 'en'))
        self.assertEqual({k for k in en if en[k] != k}, set())  # the key is the English word
        used = set()
        for p in (ROOT / '.scripts').glob('*.py'):
            for n in ast.walk(ast.parse(p.read_text(encoding='utf-8'))):
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == 'term' and isinstance(n.args[0], ast.Constant):
                    used.add(n.args[0].value)
        self.assertEqual(sorted(used - set(en)), [])
        for k, v in da.items():  # a folder has the same name in every path it is part of
            for k2, v2 in da.items():
                if k2.startswith(k.rstrip('/') + '/') and '/' in k:
                    self.assertTrue(v2.startswith(v.rstrip('/') + '/'), (k, k2))

    def test_names_stored_in_a_danish_bank_are_kept(self):
        # A Danish bank stores these words in its notes, page data and registers. A script that looks for another word misses
        # the data without an error, and a test that is renamed together with the script does not notice.
        stored = {'name': 'navn',  # the basis of saved duplicate rulings, e.g. 'navn: ...'
                  'transcript': 'transskription', 'original-file': 'originalfil', 'full-source-text': 'fuld-kildetekst',
                  'excerpt': 'uddrag', 'pdf-footer': 'pdf-sidefod', 'fetched': 'hentet', 'received': 'modtaget', 'split-off': 'udskilt',
                  'checked': 'kontrolleret', 'source-check': 'kildekontrol', 'extraction': 'udtraek', 'counterpoint': 'modspil',
                  'relations': 'relationer', 'merge': 'sammenlaegning', 'conversation': 'samtale', 'ongoing': 'loebende',
                  'source-extract-v3': 'kildeudtraek-v3', 'preserved': 'bevaret', '.local': '.lokal'}
        self.assertEqual({k: bank_schema.locale(ROOT, 'da')['terms'].get(k) for k in stored}, stored)
        used = ''.join(p.read_text(encoding='utf-8') for p in (ROOT / '.scripts').glob('*.py') if not p.name.startswith('test'))
        self.assertEqual([k for k in stored if "term('%s')" % k not in used], [])
        for lang in ('da', 'en'):  # prepare_sources.py finds a split-off article by the start of the text split_pages.py writes
            loc = bank_schema.locale(ROOT, lang)
            self.assertTrue(loc['texts']['split_pages_method'].startswith(loc['terms']['split-off']), lang)

    def test_data_keys_are_english_in_every_bank(self):
        # A value may be looked up with term(), a key may not: then the same field would have another name in each bank.
        label = {'check-depth', 'source-check', 'duplicates', 'inbox', 'relations', 'tensions',
                 'ongoing', 'confirmed', 'removed', 'unresolvable', 'other-type', 'conversation', 'batch', 'note-history', 'overruled', 'followed',
                 'reprioritised', 'transcript', 'environments.json', 'pdf-footer', 'pdf-header', 'pdf-host-page', 'pdf-text', 'pdf-doi', 'pdf-metadata', 'pdf-link', 'web-search', 'owner-link',
                 'kept', 'removed-section', 'extended', 'new'}  # values that also label a result: queues, outcomes, categories, roles and files
        wrong = []
        for p in sorted((ROOT / '.scripts').glob('*.py')):
            for n in ast.walk(ast.parse(p.read_text(encoding='utf-8'))):
                found = []
                if isinstance(n, ast.Subscript):
                    found = [getattr(n.slice, 'value', n.slice) if type(n.slice).__name__ == 'Index' else n.slice]
                elif isinstance(n, ast.Dict):
                    found = n.keys
                elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ('get', 'pop', 'setdefault'):
                    found = n.args[:1]
                for x in found:
                    if isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id == 'term' and x.args[0].value not in label:
                        wrong.append('%s:%d %s' % (p.name, x.lineno, x.args[0].value))
        self.assertEqual(wrong, [], 'write the key in English; only values are looked up')

    def test_no_danish_words_in_keys(self):
        # Names alone; a whole sentence is a text and not a key.
        split = lambda name: set(re.split('[_-]', name.lower().lstrip('-'))) if re.fullmatch(r'[\w-]+', name) else set()
        excluded, names = {Path(p).name for p in LIST['exclude']}, set()
        for p in sorted((ROOT / '.scripts').glob('*.py')):
            if p.name.startswith('test') or p.name in excluded:
                continue
            for n in ast.walk(ast.parse(p.read_text(encoding='utf-8'))):
                found = []
                if isinstance(n, ast.Dict):
                    found = n.keys
                elif isinstance(n, ast.Subscript):
                    found = [getattr(n.slice, 'value', n.slice) if type(n.slice).__name__ == 'Index' else n.slice]
                elif isinstance(n, ast.Call):
                    f = getattr(n.func, 'attr', getattr(n.func, 'id', ''))
                    found = n.args[:1] if f in ('get', 'pop', 'setdefault', 'add_parser') else n.args if f == 'add_argument' else []
                    if f == 'get':
                        found = n.args  # also the label used when the value is missing
                    names |= {(p.name, k.arg) for k in n.keywords if k.arg}
                elif isinstance(n, (ast.FunctionDef, ast.ClassDef)):
                    names.add((p.name, n.name))
                names |= {(p.name, x.value) for x in found if isinstance(x, ast.Constant) and isinstance(x.value, str)}

        def keys(where, data):
            for k, v in data.items() if isinstance(data, dict) else []:
                names.add((where, k))
                keys(where, v)
        for lang in bank_schema.available_locales(ROOT):
            keys(lang + '.json', bank_schema.locale(ROOT, lang))
        keys('types.json', json.loads((ROOT / bank_schema.TYPES).read_text(encoding='utf-8')))
        for p in (ROOT / bank_schema.names(ROOT).folder('templates')).rglob('*.md'):
            names |= {(p.name, k) for k in re.findall(r'(?m)^([^\s:#-][^\s:]*):', p.read_text(encoding='utf-8').split('\n---', 1)[0])}
        self.assertGreater(len(names), 1000)
        self.assertEqual(sorted((w, k) for w, k in names if split(k) & DANISH_IN_KEYS), [], 'write the key in English')

    def test_scripts_look_up_names_in_paths(self):
        # A folder that is only made in use is not seen after setup, so the code itself is read.
        da, en = (bank_schema.locale(ROOT, x) for x in ('da', 'en'))
        names = {v for s in ('folders', 'subfolders', 'files', 'career_folders', 'career_term_folders') for k, v in da[s].items()
                 if v != en[s][k]}
        names |= {v for k, v in da['terms'].items() if v != k and re.match(r'\d\d-|\.', v)}
        rx, excluded, wrong = render_locale.bounded(list(names)), {Path(p).name for p in LIST['exclude']}, []
        for p in sorted((ROOT / '.scripts').glob('*.py')):
            if p.name.startswith('test') or p.name in excluded:
                continue
            tree = ast.parse(p.read_text(encoding='utf-8'))
            docs = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef))
                    and n.body and isinstance(n.body[0], ast.Expr)}
            for n in ast.walk(tree):
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs \
                        and re.search(r'/|\*\.|\b\d\d-', n.value) and rx.search(n.value):
                    wrong.append('%s:%d %s' % (p.name, n.lineno, n.value[:80]))
        self.assertEqual(wrong, [], 'look the folder or file name up with bank_schema')

    def test_folders_named_in_rules_and_skills_are_english(self):
        # An agent makes the folders that the text names, so the rendered text must not name a Danish one.
        wrong = []
        for p in system_texts():
            if p.name.startswith(bank_schema.locale(ROOT, 'da')['files']['template'] + ' – '):
                continue  # the Danish templates
            for span in re.findall(r'`+([^`\n]+)`+', self.render.text(p.read_text(encoding='utf-8'))):
                if re.fullmatch(r'[^\s<>]+/', span) and set(re.split(r'[/_.-]', span.lower())) & DANISH_FOLDERS:
                    wrong.append('%s: %s' % (p.name, span))
        self.assertEqual(wrong, [], 'add the folder to both locale files, and write it in single backticks')

    def test_exported_file_names_are_english(self):
        # Templates have their names from the locale files; every other exported file has the same name in every bank.
        templates = bank_schema.names(ROOT).folder('templates') + '/'
        files = [f for f in export_bank.selection(ROOT)[0] if not f.startswith(templates)]
        self.assertGreater(len(files), 100)
        words = DANISH_FOLDERS | {'sidekontrol', 'saertilfaelde'}
        self.assertEqual([f for f in files if re.search('[æøåÆØÅ]', f) or set(re.split(r'[/_. -]', f.lower())) & words], [],
                         'give the file an English name')

    def exported_scripts(self):
        excluded = {Path(p).name for p in LIST['exclude']}
        return [p for p in sorted((ROOT / '.scripts').glob('*.py')) if not p.name.startswith('test') and p.name not in excluded]

    def test_scripts_define_the_options_they_read(self):
        # A renamed option that the code still reads by its old name stops the script only when that command is run.
        wrong = []
        for p in self.exported_scripts():
            tree = ast.parse(p.read_text(encoding='utf-8'))
            loops = {}  # flags made in a loop: for n in ('--yes', '--log'): parser.add_argument(n)
            for n in ast.walk(tree):
                if isinstance(n, ast.For) and isinstance(n.target, ast.Name) and isinstance(n.iter, (ast.Tuple, ast.List)):
                    loops.setdefault(n.target.id, set()).update(e.value for e in n.iter.elts if isinstance(e, ast.Constant))

            def flags(a):
                if isinstance(a, ast.Constant):
                    return {a.value}
                if isinstance(a, ast.Name):
                    return loops.get(a.id, set())
                if isinstance(a, ast.Call) and getattr(a.func, 'id', '') == 'term':
                    return {bank_schema.term(a.args[0].value)}
                if isinstance(a, ast.BinOp) and isinstance(a.op, ast.Add):
                    return {x + y for x in flags(a.left) for y in flags(a.right)}
                return set()
            defined = set()
            for n in ast.walk(tree):
                if isinstance(n, ast.Call) and getattr(n.func, 'attr', '') in ('add_argument', 'add_subparsers', 'set_defaults'):
                    keywords = {k.arg: k.value for k in n.keywords}
                    if n.func.attr == 'set_defaults':
                        defined |= set(keywords)
                    elif 'dest' in keywords:
                        defined.add(keywords['dest'].value)
                    else:
                        found = [flags(a) for a in n.args]
                        self.assertTrue(all(found), '%s:%d: an option the test cannot read' % (p.name, n.lineno))
                        long = [x for x in found if all(f.startswith('--') for f in x)]
                        defined |= {f.lstrip('-').replace('-', '_') for x in (long or found)[:1] for f in x}
            for f in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.Module))]:
                nodes = list(ast.walk(f)) if isinstance(f, ast.FunctionDef) else [x for s in f.body if not isinstance(s, (ast.FunctionDef, ast.ClassDef))
                                                                                  for x in ast.walk(s)]
                parsed = {t.id for n in nodes if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call)
                          and getattr(n.value.func, 'attr', '') == 'parse_args' for t in n.targets if isinstance(t, ast.Name)}
                inner = {id(x) for n in nodes if self.bound(n) & parsed for x in ast.walk(n)}  # another variable with the same name
                wrong += ['%s:%d %s' % (p.name, n.lineno, n.attr) for n in nodes if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
                          and n.value.id in parsed and n.attr not in defined and id(n) not in inner]
        self.assertEqual(sorted(set(wrong)), [], 'the script reads an option it does not define')

    @staticmethod
    def bound(node):
        """The names a lambda or a comprehension gives its own variables."""
        if isinstance(node, ast.Lambda):
            return {a.arg for a in node.args.args}
        targets = [g.target for g in getattr(node, 'generators', [])]
        return {x.id for t in targets for x in ast.walk(t) if isinstance(x, ast.Name)}

    @staticmethod
    def commands(tree):
        return [n.args[0].value for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, 'attr', '') == 'add_parser']

    def test_every_script_and_command_shows_its_help(self):
        # a script that does not know --help does its work instead, e.g. rewrites a page or runs the whole suite.
        runs, unsafe = [], []
        for p in self.exported_scripts():
            source = p.read_text(encoding='utf-8')
            if '__name__' not in source:
                continue
            tree = ast.parse(source)
            if not any(isinstance(n, ast.Constant) and n.value == '--help' or getattr(n, 'attr', '') == 'ArgumentParser' for n in ast.walk(tree)):
                unsafe.append(p.name)
            # A mode that is chosen with the first argument has its own parser: script.py --read <note> ...
            modes = [c.value for n in ast.walk(tree) if isinstance(n, ast.Compare) and ast.dump(n.left) == ast.dump(ast.parse('sys.argv[1]').body[0].value)
                     for c in n.comparators if isinstance(c, ast.Constant)]
            runs += [(p, tree, a) for a in [[]] + [[c] for c in self.commands(tree)] + [[m, 'x'] for m in modes]]
        self.assertEqual(unsafe, [], 'these scripts do not know --help, so none was run')

        def show(run):
            p, tree, args = run
            r = subprocess.run([sys.executable, str(p), *args, '--help'], cwd=ROOT, capture_output=True, text=True, encoding='utf-8', timeout=120,
                               stdin=subprocess.DEVNULL)
            first = (ast.get_docstring(tree) or p.name).splitlines()[0]
            if r.returncode or not ('usage:' in r.stdout or first in r.stdout):
                return '%s %s: exit %d %s' % (p.name, ' '.join(args), r.returncode, (r.stderr or r.stdout).strip()[-200:])
        with ThreadPoolExecutor(8) as pool:
            self.assertEqual([x for x in pool.map(show, runs) if x], [])
        self.assertGreater(len(runs), 60)

    def test_each_command_defines_the_options_it_reads(self):
        # the test above sees a script's commands as one, so an option from another command would hide a mistake.
        code = """if True:
            import argparse, json, runpy, sys
            def dump(self, *a, **k):
                subs = [x for x in self._actions if isinstance(x, argparse._SubParsersAction)][0]
                own = [x.dest for x in self._actions]
                print(json.dumps([subs.dest, {n: own + [x.dest for x in p._actions] for n, p in subs.choices.items()}]))
                sys.exit(0)
            argparse.ArgumentParser.parse_args = dump
            sys.argv = sys.argv[1:]
            runpy.run_path(sys.argv[0], run_name='__main__')"""
        wrong, seen = [], set()
        for p in self.exported_scripts():
            tree = ast.parse(p.read_text(encoding='utf-8'))
            if not self.commands(tree):
                continue
            r = subprocess.run([sys.executable, '-c', code, str(p)], cwd=ROOT / '.scripts', capture_output=True, text=True, encoding='utf-8', timeout=120)
            self.assertEqual(r.returncode, 0, p.name + r.stderr[-300:])
            dest, options = json.loads(r.stdout)
            blocks = []  # (command, the name its options have, its code)
            functions = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
            for n in ast.walk(tree):
                if isinstance(n, ast.If) and isinstance(n.test, ast.Compare) and getattr(n.test.left, 'attr', '') == dest:
                    blocks += [(c.value, n.test.left.value.id, n.body) for c in n.test.comparators if isinstance(c, ast.Constant)]
                if isinstance(n, ast.Dict) and n.keys and all(isinstance(k, ast.Constant) and k.value in options for k in n.keys):
                    blocks += [(k.value, functions[v.id].args.args[0].arg, functions[v.id].body) for k, v in zip(n.keys, n.values)
                               if isinstance(v, ast.Name) and v.id in functions]
            for command, name, body in blocks:
                seen.add((p.name, command))
                nodes = [x for s in body for x in ast.walk(s)]
                inner = {id(x) for n in nodes if name in self.bound(n) for x in ast.walk(n)}
                wrong += ['%s %s:%d %s' % (p.name, command, n.lineno, n.attr) for n in nodes if isinstance(n, ast.Attribute)
                          and isinstance(n.value, ast.Name) and n.value.id == name and n.attr not in options[command] and id(n) not in inner]
        self.assertEqual(sorted(set(wrong)), [], 'the command reads an option that only another command has')
        self.assertLessEqual({('empty_trash.py', 'delete'), ('improvement_register.py', 'occurrence'), ('traces.py', 'new')}, seen)

    def test_git_keeps_every_byte_on_a_computer_that_converts_line_endings(self):
        # with core.autocrlf, usual on Windows, Git would change files that have a saved hash, and new originals.
        def git(folder, *args):
            return subprocess.run(['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.org', *args], cwd=folder,
                                  capture_output=True, check=True, env=run_tests.test_env()).stdout
        files = {'10-Any/Source/Reading.md': b'a\nb\n', '11-Any/Note.md': b'a\nb\n', '.archive/h.md': b'a\n', '.githooks/pre-commit': b'#!/bin/sh\n',
                 '10-Any/Source/original.txt': b'a\r\nb\r\n'}
        with tempfile.TemporaryDirectory() as t:
            one, two = Path(t) / 'one', Path(t) / 'two'
            one.mkdir()
            git(one, 'init', '-q')
            for name, data in {**files, '.gitattributes': (ROOT / '.gitattributes').read_bytes()}.items():
                (one / name).parent.mkdir(parents=True, exist_ok=True)
                (one / name).write_bytes(data)
            git(one, '-c', 'core.autocrlf=true', 'add', '-A')
            git(one, 'commit', '-q', '-m', 'x')
            git(t, 'clone', '-q', '-c', 'core.autocrlf=true', str(one), str(two))
            for name, data in files.items():
                self.assertEqual(git(one, 'cat-file', 'blob', 'HEAD:' + name), data, name)
                self.assertEqual((two / name).read_bytes(), data, name)

    def test_names_in_script_descriptions_exist(self):
        # Names in `...` in docstrings must be in the code, a locale file, the type registry or a template.
        known, texts = set(), {}
        for p in sorted((ROOT / '.scripts').glob('*.py')):
            tree = ast.parse(p.read_text(encoding='utf-8'))
            docs = {id(n.body[0].value): n.body[0].value.value for n in ast.walk(tree)
                    if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and ast.get_docstring(n) is not None}
            texts[p.name] = '\n'.join(docs.values())
            for n in ast.walk(tree):
                known |= {getattr(n, k) for k in ('id', 'name', 'attr', 'arg') if isinstance(getattr(n, k, None), str)}
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
                    known |= set(re.findall(r'\w+', n.value))
        for p in [*(ROOT / bank_schema.LOCALES).glob('*.json'), ROOT / bank_schema.TYPES,
                  *(ROOT / bank_schema.names(ROOT).folder('templates')).rglob('*.md')]:
            known |= set(re.findall(r'\w+', p.read_text(encoding='utf-8')))
        wrong = ['%s: %s' % (p.name, x) for p in self.exported_scripts() for x in re.findall(r'(?<!`)`(\w+)(?:\(\))?`(?!`)', texts[p.name])
                 if x not in known]
        self.assertEqual(wrong, [], 'the description names something that does not exist')

    def test_placeholders_are_english(self):
        words, wrong = DANISH_FOLDERS | {'kildemappe', 'kildenote', 'køpost', 'overskrift', 'arbejdsmappe', 'aktoer', 'stamme', 'ord', 'side'}, []
        for p in self.exported_scripts() + [x for x in system_texts() if not x.name.startswith(
                bank_schema.locale(ROOT, 'da')['files']['template'] + ' – ')]:
            text = p.read_text(encoding='utf-8')
            for x in re.findall(r'<([^<>\n]{2,40})>', self.render.python(text) if p.suffix == '.py' else self.render.text(text)):
                if set(re.split(r'\W+|_', x.lower())) & words:
                    wrong.append('%s: <%s>' % (p.name, x))
        self.assertEqual(wrong, [], 'write the placeholder in English')

    @staticmethod
    def empty_sections(text):
        """Headings with nothing below them but another heading of the same or a higher level, or the end of the page."""
        text = re.sub(r'(?s)^---\n.*?\n---\n', '', text)
        rows = [l for l in re.sub(r'(?s)```.*?```', 'code', text).splitlines() if l.strip()]
        level = lambda l: len(re.match(r'#*', l)[0]) if re.match(r'#{1,6} ', l) else 0
        return [l for l, after in zip(rows, rows[1:] + ['# ']) if level(l) and 0 < level(after) <= level(l)]

    def test_no_section_is_empty(self):
        self.assertEqual(self.empty_sections('# A\n\n## B\n\n## C\ntext\n### D\n```\n# x\n```\n## E\n'), ['## B', '## E'])
        templates = bank_schema.names(ROOT).folder('templates')
        wrong = ['%s: %s' % (p.name, h) for p in system_texts() if templates not in p.parts for h in self.empty_sections(p.read_text(encoding='utf-8'))]
        self.assertEqual(wrong, [], 'write the section or remove the heading')

    def in_locale(self, lang, code):
        """What the code prints in a bank of that language. Why: the other tests run with the Danish names only."""
        r = subprocess.run([sys.executable, '-c', code], cwd=ROOT / '.scripts', capture_output=True, text=True, encoding='utf-8',
                           env=dict(os.environ, BANK_TEST_LOCALE=lang))
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_labels_for_saved_texts_use_the_values_notes_carry(self):
        code = ('import json, bank_schema as b; print(json.dumps([sorted(b.names().labels("material")), '
                'sorted(b.term(k) for k in ("transcript", "full-source-text", "excerpt"))]))')
        for lang in ('da', 'en'):
            labels, values = self.in_locale(lang, code)
            self.assertEqual(labels, values, lang)
        for lang in bank_schema.available_locales(ROOT):
            self.assertLessEqual(set(bank_schema.locale(ROOT, lang)['labels']['material']), set(bank_schema.locale(ROOT, lang)['terms']))

    def test_a_claim_to_have_seen_the_page_is_found_in_every_language(self):
        claims = ['Siden er set som billede.', 'Hele siden set.', 'The whole page was seen as an image.', 'I looked at the page image.',
                  'Page image viewed at 200 dpi.', 'The rendered page was inspected.']
        others = ['Sammenlignet som tekst med tekstlaget.', 'Compared as text with the text layer.', 'The page has no images.',
                  'The page was not seen as an image.', 'The page image was not viewed.', 'An image of a chart is missing from the text.']
        code = 'import json, pdf_contract as p; print(json.dumps([bool(p.SEEN_CLAIM.search(s)) for s in json.loads(%r)]))'
        for lang in ('da', 'en'):
            found = self.in_locale(lang, code % json.dumps(claims + others))
            self.assertEqual(dict(zip(claims + others, found)), {**dict.fromkeys(claims, True), **dict.fromkeys(others, False)}, lang)

    def test_the_owner_line_is_found_in_the_banks_own_language(self):
        # the owner line must be found in every locale; otherwise a bank counts it as the note's content.
        for lang in ('da', 'en'):
            line = '**' + bank_schema.locale(ROOT, lang)['phrases']['own_statement']
            code = 'import sys, classify_notes as c; print(repr(c.content_text(sys.argv[1] + chr(10) + "Content.")))'
            r = subprocess.run([sys.executable, '-c', code, line], cwd=ROOT / '.scripts', capture_output=True, text=True, encoding='utf-8',
                               env=dict(os.environ, BANK_TEST_LOCALE=lang))
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "'Content.'"), lang + r.stderr[-300:])

    def test_reading_is_documented_in_the_banks_own_language(self):
        danish, english = 'Hele teksten er læst.', ['The whole text was read.', 'I have read all 12 pages.', 'The source is read in full.']
        others = ['It was not read.', 'We have never read it.', 'The source has to be read.', 'The report is worth reading.', 'Read the source']
        code = ('import json, depth_levels as d; h = d.NAMES.heading("assessment"); '
                'print(json.dumps([d.documents_reading({}, "## %%s\\n\\n%%s\\n" %% (h, s)) for s in json.loads(%r)]))')
        lines = [danish, *english, *others]
        self.assertEqual(self.in_locale('en', code % json.dumps(lines)), [False] + [True] * len(english) + [False] * len(others))
        self.assertEqual(self.in_locale('da', code % json.dumps(lines)), [True] + [False] * (len(lines) - 1))

    def test_search_leaves_out_the_check_in_the_banks_own_language(self):
        code = ('import json, search as s; H = s.NAMES.heading; b = "# T\\n\\nClaim.\\n\\n## %s\\n\\nReviewer.\\n\\n## %s\\n\\nOlder.\\n\\n## Teams\\n\\nScope.\\n"'
                ' % (H("source_check"), H("history_documentation")); print(json.dumps(s.subject_text("T", {}, b).split()))')
        for lang in ('da', 'en'):
            self.assertEqual(self.in_locale(lang, code), ['t', 'claim.', 'scope.'], lang)

    def test_shrink_skill_names_the_files_the_scripts_use(self):
        text = (ROOT / '.claude/skills/shrink-pdf/SKILL.md').read_text(encoding='utf-8')
        shown_in = {'en': self.render.text(text)}  # an English bank's skill is already in English, and rendering changes nothing
        if bank_schema.settings(ROOT).get('schema_locale') == 'da':  # only a Danish bank has the Danish names
            shown_in['da'] = text
        for lang, shown in shown_in.items():
            terms = bank_schema.locale(ROOT, lang)['terms']
            for key, end in (('00-System/curation/shrunk-attachments.json', ''), ('.local/work/shrink', '/'), ('-candidate', '.json'),
                             ('-candidate-jpeg-', '')):
                self.assertIn(terms[key] + end, shown, lang)
            self.assertEqual([x for x in ('skrump', 'kandidat', 'billedtekst') if lang == 'en' and x in shown], [])

    def test_script_text_is_rendered_and_code_is_not(self):
        src = 'def f():\n    """Takes `transskription`, not del."""\n    return "transskription"  # kind transskription\n'
        self.assertEqual(self.render.python(src),
                         'def f():\n    """Takes `transcript`, not del."""\n    return "transskription"  # kind transcript\n')
        self.assertEqual(self.render.text('`docling-pages/NNN-kontrolleret.txt` `koe-fil-1a` `.lokal/arbejde/hentet/x`'),
                         '`docling-pages/NNN-checked.txt` `queue-file-1a` `.local/work/fetched/x`')
        for p in render_locale.script_files(ROOT):
            before, after = (ast.parse(x) for x in (p.read_text(encoding='utf-8'), self.render.python(p.read_text(encoding='utf-8'))))
            for tree in (before, after):
                for n in ast.walk(tree):
                    if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and ast.get_docstring(n) is not None:
                        n.body[0].value.value = ''
            self.assertEqual(ast.dump(before), ast.dump(after), p.name)

    def test_named_scripts_exist(self):
        missing = []
        for p in system_texts():
            for name in sorted(set(re.findall(r'(?<![\w-])([a-z][a-z0-9_]*\.py)\b', p.read_text(encoding='utf-8')))):
                if not (ROOT / '.scripts' / name).is_file():
                    missing.append('%s: %s' % (p.relative_to(ROOT).as_posix(), name))
        self.assertEqual(missing, [])

    def test_tools_are_named_where_an_agent_finds_them(self):
        # a tool that no skill, rule or other script names looks unused, and no agent knows it.
        known = {Path(p).name for p in LIST['exclude']}
        scripts = {p.name: p.read_text(encoding='utf-8') for p in (ROOT / '.scripts').glob('*.py') if not p.name.startswith('test')}
        texts = '\n'.join(p.read_text(encoding='utf-8') for p in system_texts() + [ROOT / 'AGENTS.md'])
        hidden = []
        for name, source in sorted(scripts.items()):
            if name in known or "__name__" not in source:
                continue  # not a tool that is run on its own
            used = re.compile(r'(?<!\w)%s\.py\b|^\s*(?:from|import)\s[^\n]*(?<!\w)%s(?!\w)' % (name[:-3], name[:-3]), re.M)
            if not used.search(texts) and not any(used.search(t) for other, t in scripts.items() if other != name):
                hidden.append(name)
        self.assertEqual(hidden, [])

    def test_exported_scripts_do_not_import_excluded_ones(self):
        excluded = {Path(p).stem for p in LIST['exclude']}
        wrong = []
        for p in sorted((ROOT / '.scripts').glob('*.py')):
            if p.stem in excluded:
                continue
            for n in ast.walk(ast.parse(p.read_text(encoding='utf-8'))):
                names = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module] if isinstance(n, ast.ImportFrom) else []
                wrong += ['%s: %s' % (p.name, m) for m in names if m in excluded]
        self.assertEqual(wrong, [])

    def test_links_name_no_content_note(self):
        files, spec = export_bank.selection(ROOT)
        pages = PAGES | EXAMPLES | {Path(p).stem for p in LIST['include'] if p.endswith('.md')}
        texts = {p.relative_to(ROOT).as_posix(): export_bank.strip_front_matter(p.read_text(encoding='utf-8'), set(spec['strip_front_matter']))
                 for p in system_texts()}
        dropped = set(export_bank.unused_texts(ROOT, files, spec))
        for lang in bank_schema.available_locales(ROOT):
            loc = bank_schema.locale(ROOT, lang)
            pages |= set(loc['files'].values())
            texts.update({'%s.json: %s' % (lang, k): str(v) for k, v in loc['texts'].items() if k not in dropped})
        for rel in files:
            if rel.startswith('.scripts/') and rel.endswith('.py') and not Path(rel).name.startswith('test'):
                for n in ast.walk(ast.parse((ROOT / rel).read_text(encoding='utf-8'))):
                    if isinstance(n, ast.Constant) and isinstance(n.value, str):
                        texts['%s:%d:%d' % (rel, n.lineno, n.col_offset)] = n.value
        wrong = []
        for where, text in texts.items():
            for target in re.findall(r'\[\[([^\[\]|#\n]+)[^\[\]\n]*\]\]', text):
                if target.strip() and target not in pages and not re.search(r'[<>{}%…/\\^"]', target):  # placeholders, patterns and example paths
                    wrong.append('%s: %s' % (where, target))
        self.assertEqual(wrong, [], 'an export holds no names of the bank\'s own notes; write the sentence without the link')


if __name__ == '__main__':
    unittest.main()
