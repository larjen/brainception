#!/usr/bin/env python3
"""Export the bank's system layer as a blank brain that a new owner sets up with the skill set-up-bank.

The export copies only what 00-System/scripts/export_list.json allows, from the files Git tracks: scripts and tests, skills,
the hook, AGENTS.md and CLAUDE.md, the type registry, the locale files, the template sets and the rule notes. It never
copies anything in 03-Bank/ (the settings in bank.json, the bank's own pages: purpose, voice, registers, status pages,
system decisions), notes, sources, history or local environments. In the copy it

- removes this bank's traces from the rule notes' front matter (ai_history and history), and their former names (aliases and ids),
- gives the rule notes and the type registry the date of the export instead of this bank's dates,
- empties the domain list and the list of renamed notes in the type registry (a new bank starts without domains),
- removes references to this bank's improvement register, such as a number in parentheses after a rule; commands and
  test data that use a number as an example keep it,
- leaves out the locale texts that only the excluded scripts use,
- empties `common_names` in the copy of the export list, since the words show what this bank's notes are called,
- shows the system text (skills, rules, AGENTS.md) and the template sets in English, the shared system language, so a
  new owner meets one language whatever the exporting bank speaks,
- writes 00-System/export.json with the source locale and, when the text is shown in English, the checksum of each
  rendered file and the places of its names as key paths, so setup puts the new bank's names in at the same places and
  never renders back from English, and the copy holds no text in the source language,

- empties the tables of rule notes that fill up with this bank's note titles (Relation proposals),
- writes README.md, the page a person reads before the first start (the title from the list, what the brain needs, how
  to get Python on Windows, macOS and Linux, how to begin, what to try first and every skill in one line; when the list names a public `repository`, a text to paste
  into an agent that installs the brain from it, and export.json names the repository for setup), and LICENSE (MIT, with the neutral holder from the list); setup replaces the README
  with the bank's front page,
- gives the copy a version in export.json: the number in the export list (`version`, major.minor.revision; see
  versions.py) and a `build`, a checksum of what was copied; a bank whose list has no number yet gets the date and
  the checksum as its version, the form from before the brain had numbers,
- names in export.json, as `based_on`, the version this bank itself was installed from or last updated to, when it was
  installed from an export, so a bank that receives the copy can tell what was changed since that version,
- takes along, with `--notes <file>`, a short note on what was improved and why, as CONTRIBUTION.md; the note is text
  the owner hands over, so it is scanned like everything else,

and then scans the copy for the owner's name, each part of it, aliases and id, the Git remote and its account, the Git
author, the machine's user name, the bank folder's name and e-mail addresses (`finds`; the list's public repository
address is the one text allowed to name the account; a name is also found with a
genitive s and when broken over two lines), and for the
names of the bank's own notes: people, organisations, products, career, own words, projects, pieces and profiles
(`name_finds`). Names that are also ordinary words or well-known tools are under `common_names` in the export list. A
find of either kind gives exit code 1 and the place. The scan cannot find an example that is reworded, so the text must
still be read. The export writes only to a new folder outside the bank and never pushes.
Why: a copy is free to share, so it must hold the system and nothing of the owner. The owner's name alone is not enough:
the name of something the owner built or a customer can also show who the owner is.

Before the first file is copied the export checks that every selected file is on disk, is text (a file that cannot be
read cannot be scanned) and has no uncommitted changes, so the copy can be traced to one commit. The result names that
commit and `manifest_sha256`, one checksum over the whole copy; both go in the bank's log, never in the copy.

With `--zip <file>` the finished copy is also packed as one ZIP file, to hand improvements back to the bank the brain
came from or on to another bank. The file is written only when the scan found nothing, and never from a trial of
uncommitted work. update_bank.py reads such a file with `--check --from <zip>`.

The bank that publishes raises the number before it exports (`--bump`, then a commit). With `--previous <folder>` the
export compares the copy with the last published version and says which part the changes call for: minor when schema
names were changed or dropped or a file was added or removed, revision otherwise. It never calls for a major: that
part is raised only on the owner's word. A number that is not above the previous one, or a change of schema names
with only a new revision, is a find (`version_finds`): exit code 1, and the copy is not to be published.

  python3 00-System/scripts/export_bank.py --dest <new folder outside the bank>
  python3 00-System/scripts/export_bank.py --dest <new folder> --zip <new file>.zip [--notes <file>]   # improvements to hand over
  python3 00-System/scripts/export_bank.py --set-version 0.9.0          # give the brain its number in the export list, and stop
  python3 00-System/scripts/export_bank.py --bump major|minor|revision  # raise the number in the export list, and stop
  python3 00-System/scripts/export_bank.py --dest <new folder> --previous <folder with the last published version>
  python3 00-System/scripts/export_bank.py --dest <scratch folder> --working-tree     # a trial of uncommitted work, never to hand over
  python3 00-System/scripts/export_bank.py --manifest <export folder>                 # the folder's checksum, to compare with the log
  python3 00-System/scripts/export_bank.py --trial-name <export folder>               # an invented owner for the trial setup
"""
import explain_errors  # an error is explained in plain words above the traceback
import argparse
import datetime
import fnmatch
import hashlib
import json
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

import zipfile

import yaml

import bank_schema
import versions

ROOT = Path(__file__).resolve().parents[2]
LIST = '00-System/scripts/export_list.json'
# The program: what an export may copy, whatever the list says. Everything else is the bank's own.
PROGRAM_FOLDERS = ('00-System/', '.claude/skills/')
PROGRAM_FILES = ('AGENTS.md', 'CLAUDE.md', '.gitignore', '.gitattributes')
EXPORT = '00-System/export.json'
NOTES = 'CONTRIBUTION.md'
MAX_NOTES = 100 * 2 ** 10
EMAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
SAFE_EMAIL = re.compile(r'@(?:example\.(?:org|com|net)|anthropic\.com)$')


TITLED, retitle = bank_schema.TITLED, bank_schema.retitle  # in bank_schema, so setup needs no export module
BLANK_TITLE = 'Brain'


class ExportError(Exception):
    pass


def tracked(root):
    import vcs
    if not vcs.repository(root):
        # the bank works without Git, but the export copies only tracked files and names the commit it came
        # from, so a bank without Git cannot be exported until the owner puts it under Git.
        raise ExportError('the export needs Git: it copies only the files Git tracks and records the commit it was made from; '
                          'put the bank under Git first (git init, then a first commit)')
    r = subprocess.run(['git', 'ls-files', '-z'], cwd=root, capture_output=True, text=True, encoding='utf-8')
    if r.returncode:
        raise ExportError('not a Git repository: ' + r.stderr.strip())
    return [p for p in r.stdout.split('\0') if p]


def uncommitted(root, files):
    """The selected files that differ from the last commit, staged or not."""
    r = subprocess.run(['git', 'status', '--porcelain', '-z', '--', *files], cwd=root, capture_output=True, text=True, encoding='utf-8')
    if r.returncode:
        raise ExportError('git status failed: ' + r.stderr.strip())
    return sorted({x[3:] for x in r.stdout.split('\0') if x})


def selection(root, working_tree=True):
    """The relative paths the export copies. Entries in `exclude` are globs, like those in `include`; `spec['excluded_files']`
    holds the tracked files they match."""
    spec = json.loads((root / LIST).read_text(encoding='utf-8'))
    N = bank_schema.names(root)
    templates = bank_schema.TEMPLATES
    include = spec['include'] + [templates + '/*.md', templates + '/*/*.md']
    every = tracked(root)
    spec['excluded_files'] = [p for p in every if any(fnmatch.fnmatchcase(p, g) for g in spec['exclude'])]
    files = [p for p in every if any(fnmatch.fnmatchcase(p, g) for g in include) and p not in spec['excluded_files']]
    # Everything is checked before the first file is copied, so a refusal leaves the destination empty.
    missing = [p for p in files if not (root / p).is_file()]
    if missing:
        raise ExportError('tracked files are missing on disk: ' + ', '.join(missing))
    binary = []
    for p in files:
        try:
            (root / p).read_text(encoding='utf-8')
        except UnicodeDecodeError:
            binary.append(p)
    if binary:
        raise ExportError('the list would export files that are not text and cannot be scanned: ' + ', '.join(binary))
    if not working_tree:
        changed = uncommitted(root, files)
        if changed:
            raise ExportError('uncommitted changes in files the export copies; commit them first, so the export can be traced '
                              'to a commit: ' + ', '.join(changed))
    # Never, whatever the list says: anything in 03-Bank/ (settings, the bank's own pages and registers) and anything
    # in a content folder. The program is exactly this: 00-System/, the skills and four files at the root.
    bad = [p for p in files if not p.startswith(PROGRAM_FOLDERS) and p not in PROGRAM_FILES]
    if bad:
        raise ExportError('the list would export what must stay: ' + ', '.join(bad))
    # The modules name parts of what is copied; a line that matches nothing is a file that was renamed or removed.
    spec['module_files'] = {}
    for name, module in spec.get('modules', {}).items():
        stale = [g for g in module['files'] if not any(fnmatch.fnmatchcase(p, g) for p in files)]
        if stale:
            raise ExportError('module %s in the export list names nothing that is copied: %s' % (name, ', '.join(stale)))
        spec['module_files'][name] = sorted(p for p in files if any(fnmatch.fnmatchcase(p, g) for g in module['files']))
    return sorted(files), spec


def unused_texts(root, files, spec):
    """Locale texts that only excluded scripts use: no exported script or skill has the whole key, or a whole prefix of it
    (keys built as 'prefix_' + part), as a quoted string, and an excluded script does.
    Why: matching only the start of a string lets one key such as 'source_check_note' keep every source_ text."""
    read = lambda rels: ''.join((root / r).read_text(encoding='utf-8') for r in rels
                                if r.endswith(('.py', '.md')) and (root / r).is_file())  # an excluded file may be missing from the bank
    included, excluded = read(files), read(spec.get('excluded_files', spec['exclude']))
    used = lambda k, t: any(q + p + q in t for p in [k] + [k[:i + 1] for i, c in enumerate(k) if c == '_'] for q in '\'"')
    texts = bank_schema.locale(root, bank_schema.schema_locale(root)).get('texts', {})
    return sorted(k for k in texts if not used(k, included) and used(k, excluded))


def strip_front_matter(text, keys):
    """Remove top-level front matter keys with their indented lines."""
    if not text.startswith('---\n') or '\n---\n' not in text[4:]:
        return text
    end = text.index('\n---\n', 4)
    lines, out, skip = text[4:end].split('\n'), [], False
    for line in lines:
        top = re.match(r'([A-Za-z_]+):', line)
        if top:
            skip = top.group(1) in keys
        if not skip:
            out.append(line)
    return '---\n' + '\n'.join(out) + text[end:]


# References to the improvement register, in the forms the system text uses. A number in any other form is left alone.
_ID = re.escape(bank_schema.own_term('IMP')) + r'-\d{3,}'  # the source bank's register ids
_IDS = _ID + r'(?:(?:, | and | og |/|–)' + _ID + ')*'
REFERENCES = [(re.compile(rx), new) for rx, new in (
    (r'(?m)^[ \t]*# ' + _IDS + r'\.?\n', ''),                   # a comment line with nothing else
    (r'(?m)[ \t]+# ' + _IDS + r'\.?$', ''),                     # the same after code
    (r'(# |\"\"\")' + _IDS + ': ', r'\1'),                      # first in a comment or a docstring
    (r'(?m)^([ \t]+)' + _IDS + ': ', r'\1'),                    # first in a paragraph of a docstring
    (r'(?m)\n[ \t]*\(' + _IDS + r'\)(?=[.,;]?$)', ''),            # (number) alone on a line: its full stop joins the line above
    (r' ?\(' + _IDS + r'\)', ''),                               # (number)
    (r'\(' + _IDS + '[:,;] ', '('),                             # (number: reason)
    (r'[,;:]? ' + _IDS + r'(?=[):])', ''))]                      # (reason, number) and **Heading number:**


def strip_references(text):
    """Remove references to the bank's improvement register.
    Why: a new bank has its own register, so the numbers would point to nothing, or later to something else."""
    for rx, new in REFERENCES:
        text = rx.sub(new, text)
    return text


def neutral_head(text, title, date):
    """A rule note's front matter with an id made from its title, the date of the export, and without aliases.
    Why: the ids and aliases are the pages' former names in this bank, and its dates are this bank's history; links in a
    new bank use the titles."""
    text = strip_front_matter(text, {'aliases'})
    head, sep, body = text.partition('\n---\n')
    text = re.sub(r'(?m)^(created|updated): .*$', lambda m: "%s: '%s'" % (m[1], date), head) + sep + body
    return re.sub(r'(?m)^id: system-.*$', 'id: ' + bank_schema.page_id(title), text, count=1)


def traces(root):
    """Words that identify this bank's owner: the person note's id, title and aliases, the remote and its account."""
    words = set()
    owner = bank_schema.owner(root)
    if owner:
        words.add(owner)
        for p in (root / bank_schema.names(root).folder('people')).glob('*.md'):
            t = p.read_text(encoding='utf-8')
            if re.search(r'(?m)^id: %s$' % re.escape(owner), t):
                words.add(p.stem)
                m = re.search(r'(?m)^aliases:\n((?:- [^\n]*\n)+)', t)
                words |= {a[2:].strip().strip('\'"') for a in (m.group(1).splitlines() if m else [])}
                # Each part of the owner's name on its own, when it is long enough not to be an ordinary short word.
                words |= {part for part in re.split(r'[\s,]+', p.stem) if len(part) >= 4}
    git = lambda *a: subprocess.run(['git', *a], cwd=root, capture_output=True, text=True, encoding='utf-8').stdout.strip()
    # The remote as the settings have it and as Git has it: a remote added later with git is not in the settings.
    for remote in {bank_schema.settings(root).get('remote'), git('remote', 'get-url', 'origin')}:
        if remote:
            words.add(remote.removesuffix('.git'))
            m = re.search(r'[:/]([^/:]+)/[^/]+?(?:\.git)?$', remote)
            if m:
                words.add(m.group(1))
    # What the machine calls the owner and the bank: the Git author, the user name and the bank folder's name.
    words |= {git('config', 'user.name'), Path.home().name, Path(root).resolve().name}
    return sorted(w for w in words if len(w) >= 3 and w.lower() not in COMMON_FOLDER_NAMES)


# Folder and user names that say nothing about an owner; a bank in a folder called this is not scanned for the word.
COMMON_FOLDER_NAMES = {'bank', 'brain', 'vault', 'notes', 'user', 'home', 'root', 'admin', 'work', 'workspace', 'main', 'test', 'tmp'}

NAMED = ('people', 'organizations', 'products', 'career', 'own_words', 'projects', 'pieces', 'profile')


def content_names(root):
    """The titles and aliases of the bank's own notes that can show who the owner is. Only names with a capital letter
    and at least four characters; shorter names and names in lower case are mostly ordinary words."""
    import note_io
    N, names = bank_schema.names(root), set()
    folders = [N.folder(k) for k in NAMED] + [N.folder('archive') + '/' + N.sub('archived_projects')]
    for folder in folders:
        for p in (Path(root) / folder).rglob('*.md'):
            try:
                data = note_io.load(p.read_text(encoding='utf-8'))[0]
            except (ValueError, yaml.YAMLError):
                data = {}
            names |= {p.stem} | {a for a in data.get('aliases') or [] if isinstance(a, str)}
    names = {unicodedata.normalize('NFC', n).strip() for n in names}
    return sorted(n for n in names if len(n) >= 4 and n != n.lower())


def parts_of(dest):
    """(place, text) for every text file in the copy."""
    for p in sorted(Path(dest).rglob('*')):
        if not p.is_file():
            continue
        try:
            text = p.read_text(encoding='utf-8')
        except UnicodeDecodeError:
            continue
        yield p.relative_to(dest).as_posix(), text


def scan(dest, words, allowed=()):
    """Finds of the words (whole words, any case) and of e-mail addresses in the copy: ['file:line: word']. The texts in
    `allowed` (the public repository's address, which the README must name) are blanked first, and only they."""
    finds = []
    # A name may be followed by a genitive s (»Kims bank«, "Kim's bank") and may be broken over two lines.
    pattern = lambda w: r'\s+'.join(map(re.escape, w.split()))
    rx = re.compile(r"(?<!\w)(%s)(?:['’]?s)?(?!\w)" % '|'.join(map(pattern, sorted(words, key=len, reverse=True))), re.I) if words else None
    for where, content in parts_of(dest):
        for a in filter(None, allowed):
            content = re.sub(re.escape(a), lambda m: ' ' * len(m[0]), content, flags=re.I)
        hits = [(content.count('\n', 0, m.start()) + 1, ' '.join(m[1].split())) for m in rx.finditer(content)] if rx else []
        hits += [(i, e) for i, line in enumerate(content.splitlines(), 1) for e in EMAIL.findall(line) if not SAFE_EMAIL.search(e)]
        finds += ['%s:%d: %s' % (where, i, h) for i, h in sorted(hits)]
    return finds


def scan_names(dest, names, common=()):
    """Finds of the bank's own names in the copy (whole words, the same case): ['file:line: name'].
    A common name is matched too, so a name is not found inside a longer common name, and is then left out.
    Why the same case: a career note can have a job title as its name, and the same word in lower case says nothing about the owner.
    The whole text is searched first, because a bank has thousands of names and most are nowhere in the copy."""
    parts = [(where, unicodedata.normalize('NFC', text)) for where, text in parts_of(dest)]
    everything = '\n'.join(text for _, text in parts)
    names = {n for n in names if n not in common and n in everything}
    if not names:
        return []
    rx = re.compile(r'(?<!\w)(%s)(?!\w)' % '|'.join(map(re.escape, sorted(names | set(common), key=len, reverse=True))))
    return ['%s:%d: %s' % (where, i, m[1]) for where, text in parts for i, line in enumerate(text.splitlines(), 1)
            for m in rx.finditer(line) if m[1] not in common]


MIT = """MIT License

Copyright (c) %(year)s %(holder)s

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

GUIDE_MARK = '<!-- blank-brain-guide: set-up-bank replaces this page with the bank\'s front page -->'


def skill_rows(dest):
    """(name, description) of every skill in the copy, from the front matter."""
    rows = []
    for p in sorted((Path(dest) / '.claude/skills').glob('*/SKILL.md')):
        head = p.read_text(encoding='utf-8').split('---', 2)
        data = yaml.safe_load(head[1]) if len(head) == 3 else {}
        rows.append((p.parent.name, ' '.join(str((data or {}).get('description', '')).split())))
    return rows


def first_sentence(text):
    """What a skill does: its description up to the first full stop. The rest, when to use it, is in the skill itself."""
    return re.split(r'(?<=[a-zæøå0-9)])\. (?=[A-Z])', text, 1)[0].rstrip('.') + '.'


def guide(dest, spec, version, based_on=None, build=None):
    """The page a person reads before the first start: what this is, what it is for, how the bank reaches that purpose,
    what it asks, what it needs, how to begin, what to try first and every skill in one line. Written in English, the shared system language, from the copy itself, so it
    never names more than the copy holds. The modules of the export list are not on the page: every one of them is in
    every copy, so they are no choice a reader has."""
    cell = lambda s: s.replace('|', '\\|')
    repository = spec.get('repository')
    folder_suffix = re.sub('[^a-z0-9]+', '-', (spec.get('title') or 'brain').lower()).strip('-') or 'brain'
    lines = [GUIDE_MARK, '# %s' % (spec.get('title') or 'Blank brain'), '',
             '**A knowledge bank kept by your AI agent, built to grow with emerging, more capable AI models.**', '',
             'Build on what you know. Get into what you don\'t. See what you weren\'t looking for.', '',
             'You give the bank what you read, watch and think. The agent keeps the notes in order: every source is kept, '
             'every statement is tied to where it came from, and your own opinions stand beside them, so you can see how '
             'you relate to what the bank holds. Everything is Markdown in a folder on your own computer, made to be read '
             'and explored in Obsidian, where you can follow the relationships between the notes: what supports what, '
             'what contradicts it, what says the same, where an opinion came from and which opinion stands against it.', '',
             'Version %s%s.' % (version, ' (build %s)' % build if build else '') + (' Based on version %s.' % based_on if based_on else ''), '',
             '## What it is for', '',
             'The bank gathers your knowledge and your experience in one place, so that you can:', '',
             '- **Build on what you know.** What you have read and thought is there to look up, so you go deeper instead '
             'of starting over.',
             '- **Get into what you do not know, quickly.** Give the bank the sources on a new subject, and it shows who '
             'says what, where they disagree and how it meets what you already think.',
             '- **See connections you were not looking for.** A new statement is held against the whole bank, across '
             'subjects, and the bank says where it supports or contradicts something that is there.', '',
             '## How it works', '',
             'Two loops run in the bank. One makes the bank know more for every source. The other makes the agent work '
             'better for every task.', '',
             '### The bank learns the subject', '',
             '1. You send the agent a link or a file. It is put in a queue.',
             '2. The agent keeps the original unchanged and makes an edition for reading.',
             '3. It extracts the central statements of the source: claims, findings, opinions and advice. Each one names '
             'its sender and is tied to a citation that is checked against the original.',
             '4. It searches the bank for the same statement, for support and for counterarguments. Where two statements '
             'pull against each other, it records a tension instead of smoothing it over.',
             '5. It asks you at most three questions about what you think yourself. Your answer is recorded in your words, '
             'as yours, and the agent writes its counterpoint beside it.',
             '6. The next source meets a bank that knows more, about the subject and about you.', '',
             'An example: you give the bank an article that says remote teams get more done. The bank already holds a '
             'study that found the opposite for new employees, and your own opinion that trust takes time together. The '
             'agent links the three, records the tension and asks where you stand. The next time you write or decide '
             'something about remote work, you begin there.', '',
             '### The bank learns the work', '',
             '1. Every task ends with the agent writing down what went wrong or was missing, its own errors included.',
             '2. A gap that comes back is counted on the same item, and a wish you state twice becomes a candidate for a '
             'new skill.',
             '3. When you ask what should be improved, the agent shows at most three recommendations with the evidence, '
             'the change and what it costs.',
             '4. Nothing is changed without your yes. The agent proposes; you decide.', '',
             '### The brain keeps getting better', '',
             'The brain is two things kept apart: the program (skills, rules and scripts) and your data (notes, sources '
             'and your own words).', '',
             'The program is written for an AI agent, and it is built to grow with emerging, more capable AI models: a '
             'more capable model follows it better and finds more in it to improve.', '',
             'An improvement is nothing but updated program files. Your bank takes a newer version by replacing them, and '
             'hands its own improvements on by sending them. Your data never travels and is never touched, and you see '
             'what changes before a line is written.', '',
             '### The bank as a sparring partner', '',
             'The bank is also someone to think with. Ask the agent to spar with you about a dilemma, a decision or a '
             'text, and it answers from what the bank holds: your own words, the sources and the counterarguments, and '
             'it shows how thoroughly each piece of evidence has been checked. It says where it disagrees with you. The '
             'conversation is kept in a project, so you can take it up again.', '',
             '### Why you can trust what it holds', '',
             '- **Sources kept whole.** Articles, PDFs, web pages, video subtitles and posts are saved unchanged.',
             '- **Statements you can trace.** Every statement names its sender and its citation, and says how thoroughly '
             'it has been checked.',
             '- **Your words stay yours.** What you think is marked as yours and is never reworded. What the agent writes '
             'is marked as the agent\'s.',
             '- **A trail.** Every task is logged, and with Git every change can be seen and undone.',
             '- **Your files stay with you.** The bank is a folder on your computer. It pushes and shares nothing unless '
             'you ask.', '',
             '## What it asks of you', '',
             '- **An AI coding agent, and its usage.** Reading and checking a source is work for the agent and counts '
             'against your plan with its provider.',
             '- **Trust in your AI provider.** The bank is not private from the agent. What the agent reads and writes, '
             'your sources and your own words included, is sent to the AI provider you use and handled on its terms. Do '
             'not put in the bank what must not leave your computer.',
             '- **Your answers.** The agent asks what you think, and asks before it changes how it works. Maintenance is '
             'meant to take at most half an hour of your week.',
             '- **Patience at the start.** A new bank is empty. The connections come with what you put in.', '',
             'This copy holds the system only: skills, rules, scripts, templates and the type registry. It holds no notes, '
             'sources or settings; they come when you set it up.', '']
    if repository:
        # One text to paste into an agent that can run commands; it fetches the brain itself, so nothing is downloaded by hand.
        lines += ['## Install', '',
                  'The block below is the install script. You do not run it yourself: copy the whole block and paste it '
                  'into an AI agent that can run commands on your computer, for example the Code tab of Claude Desktop. '
                  'The agent does the rest.', '',
                  '```text',
                  'Install the knowledge bank from %s for me:' % repository, '',
                  '1. Check that I have Python 3.9 or later, and tell me how to get it if I do not. Git is optional.', '',
                  '2. Ask my first name and where the bank is to live. Suggest the folder `<first name>-%s` in my home '
                  'folder, in lower case with only a-z, 0-9 and hyphens.' % folder_suffix, '',
                  '3. Clone the repository into that folder. Without Git, download it as a ZIP file, unpack it with '
                  '`python -m zipfile -e <file> <folder>` and move what is in its one top folder into the new folder.', '',
                  '4. Read AGENTS.md in the folder, run the skill set-up-bank there with me, and tell me to open that '
                  'folder for all later work.',
                  '```', '',
                  'The agent asks for your name and the language of your notes, and sets the bank up in a folder on your '
                  'computer. Nothing is sent to this repository.', '']
    lines += [
             '## What it needs', '',
             '| | |', '| --- | --- |',
             '| **An AI coding agent** | One that can run commands and reads `AGENTS.md` or `CLAUDE.md` and the skills in '
             '`.claude/skills/`. |',
             '| **Python 3.9 or later** | Nothing else: no packages are installed. The one library the scripts use, PyYAML, '
             'comes with the brain as source in `00-System/scripts/yaml/` (MIT). Where `python3` does not exist, as on many Windows '
             'machines, use `python` or `py`. |',
             '| Git, optional | With Git the bank keeps its history: a deleted file can be fetched back, checks cover only '
             'what changed, and the bank can be kept in a private GitHub repository if you want. Without Git the bank '
             'works all the same; nightly maintenance and export need Git, and the bank can be put under Git later. |',
             '| PDF support, optional | One of two extra packages in a hidden folder, only if you ask for it. The light '
             'one, about 80 MB, reads a PDF\'s own text layer and builds with the same Python. The full one, about 2.2 GB, '
             'adds Docling and OCR for long, complex and scanned PDFs and needs Python 3.12 or newer (the agent also finds '
             'one installed by uv). The agent shows the for and against of each and fetches nothing without your yes. '
             'Without them the bank works for everything else, and a package can be added or removed at any time. |',
             '| A Markdown reader, optional | Obsidian or another reader is useful for reading and overview. |', '',
             '## Getting Python', '',
             'Check first what is there: `python3 --version`, and on Windows also `python --version` and `py --version`. '
             'Version 3.9 or later is enough. Installing Python is your own step: the agent says how and does not do it.', '',
             '- **Windows.** Download the installer from https://www.python.org/downloads/ and run it; where it offers to '
             'add Python to PATH, say yes. Python from the Microsoft Store works too. Open a new terminal afterwards. A '
             '`python3` that prints nothing or opens the Microsoft Store means that no Python is installed: the command '
             'is only a shortcut to the store.',
             '- **macOS.** On a Mac without the developer tools, `python3` runs nothing and a window offers to install '
             'the command line developer tools. A yes installs them, with Python and Git, and takes some minutes. The '
             'other way is the installer from https://www.python.org/downloads/; after it, run `Install Certificates.command` '
             'in the Python folder under Applications once, or fetching from the internet stops with a certificate error.',
             '- **Linux.** Python is usually installed. If it is not, install the system package `python3` with the '
             'system\'s own package manager (on Arch the package is called `python`). On Debian and Ubuntu the extra '
             'packages for PDF sources also need the system package `python3-venv`.', '',
             '## Setting it up by hand', '',
             ('The text under Install does these steps for you. ' if repository else '') +
             'With a copy of the folder already on your computer:', '',
             '1. Put the folder where the bank is to live, and give it the name the bank is to have, for example '
             '`<first name>-%s` in lower case with only a-z, 0-9 and hyphens.' % folder_suffix,
             '2. Open the folder with the agent and ask it to set up the bank. `AGENTS.md` sends it to the skill `set-up-bank`, '
             'which asks for your name and the content language, makes the folders and your own pages, and with Git '
             'makes the first commit and asks whether you want the bank in a private GitHub repository.',
             '3. Setup replaces this page with the bank\'s own front page.', '',
             '## Things to try first', '',
             'Open the bank\'s folder with the agent and say what you want in your own words. Some places to begin:', '',
             '| Say | What happens |', '| --- | --- |',
             '| "Put this in the bank", with a file or a link | The source is put in the queue for ingestion. |',
             '| "Ingest the queue now" | Each source gets its note and a reading edition, and its central statements are '
             'extracted, given topics and checked for tensions with what the bank already holds. |',
             '| "I think …" | Your opinion is recorded in your words, as yours. |',
             '| "Challenge my belief about …" | The agent finds your own opinion and the statements that support and '
             'contradict it, and writes its counterpoint beside your words. |',
             '| "Spar with me about …" | The agent finds the sources, your own words and the counterarguments, checks '
             'the decisive claims against the original and keeps the conversation in a project, so it can be resumed. |',
             '| "Does this statement hold?" | The statement is checked against the source\'s original, and an overstated '
             'rendering is corrected with its history kept. |',
             '| "I want to dive deep into …" | A project folder is made with your brief, a goal and a next step, and '
             'the agent gathers what the bank holds on the subject: sources, your own words, counterarguments and '
             'connections across subjects. |',
             '| "Update the bank" | The agent fetches the newer version, shows what changes and replaces only the '
             'program files on your yes. |',
             '| "Make a blank brain for a friend" | The program is exported to a new folder without your notes, sources '
             'or settings. Sharing it is your own step. |', '',
             '## Updating', '',
             'Ask the agent to update the bank. The skill `update-bank` fetches the newer version, shows what changes and '
             'writes only the system files on your yes, never your notes. A bank from before version 0.12 has a folder '
             '`.scripts/` and is converted to the new layout first: ask the agent to follow "A bank in the old layout" in '
             '`.claude/skills/update-bank/SKILL.md` of %s.' % ('this repository' if repository else 'a newer copy'), '',
             '## Skills', '',
             'The agent picks the skill from the task, so you never have to name one. `00-System/Workflows.md` says which '
             'skill a task goes to, and the whole text of a skill, with when it is used, is in `.claude/skills/<skill>/SKILL.md`.', '',
             '| Skill | What it does |', '| --- | --- |']
    lines += ['| `%s` | %s |' % (name, cell(first_sentence(text))) for name, text in skill_rows(dest)]
    lines += ['', '## Licence', '', 'MIT; see `LICENSE`. The copy may be used, changed and passed on.', '']
    return '\n'.join(lines)


def manifest(dest):
    """One SHA-256 over every file in an export: its sorted paths and their SHA-256. The same export gives the same value,
    so a folder can be compared with the value written in the bank's log when it was made."""
    import hashlib
    dest = Path(dest)
    lines = ['%s  %s' % (hashlib.sha256(p.read_bytes()).hexdigest(), p.relative_to(dest).as_posix())
             for p in sorted(dest.rglob('*')) if p.is_file()]
    return hashlib.sha256('\n'.join(lines).encode('utf-8')).hexdigest()


def empty_tables(text):
    """The text without the rows of its Markdown tables; the header and its rule stay."""
    out, in_table = [], False
    for line in text.split('\n'):
        if re.fullmatch(r'\|(?: *:?-+:? *\|)+ *', line):
            in_table = True
        elif in_table and line.startswith('|'):
            continue
        elif not line.startswith('|'):
            in_table = False
        out.append(line)
    return '\n'.join(out)


# Rule notes whose tables fill up with the bank's own note titles; the copy keeps the page and the empty table.
EMPTIED = bank_schema.EMPTIED  # in bank_schema, so an update keeps the rows the export empties


def rendered(dest, source, shown):
    """Render the system text in the copy from the source locale to the shown one, and return per file the checksum of
    the shown text and the places of its names as key paths (render_locale.record). Setup puts the names back in the new
    bank's locale from the places, so the copy carries no text in the source language. Every file is checked:
    putting the source names back must give the original exactly, or the export stops.
    Why: rendering back from English by words is not safe, since English names such as `text` are also ordinary words."""
    import render_locale
    out = {}
    for p in render_locale.system_files(dest) + render_locale.script_files(dest):
        original = p.read_text(encoding='utf-8')
        text, places = render_locale.record(dest, source, shown, original, python=p.suffix == '.py')
        rel = p.relative_to(dest).as_posix()
        if render_locale.replay(dest, text, places, source, shown) != original:
            raise ExportError('the names in %s cannot be put back exactly; the export would lose text' % rel)
        if places:
            p.write_text(text, encoding='utf-8')
            out[rel] = {'sha256': hashlib.sha256(text.encode('utf-8')).hexdigest(), 'places': places}
    return out


def based_on(root):
    """The version this bank was installed from or last updated to, or None in a bank that was not installed from an
    export. It is the name of a published version and says nothing about the owner."""
    try:
        version = json.loads((Path(root) / EXPORT).read_text(encoding='utf-8'))['version']
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return version if versions.valid(version) else None


def set_number(root, number=None, part=None):
    """Give the brain its number in the export list, or raise the named part of it. Writes only the list; the owner
    commits it before the export."""
    p = Path(root) / LIST
    spec = json.loads(p.read_text(encoding='utf-8'))
    current = spec.get('version')
    if part:
        if not versions.numbered(current):
            raise ExportError('the export list has no number to raise; give the first one with --set-version <major.minor.revision>')
        number = versions.bump(current, part)
    elif not versions.numbered(number):
        raise ExportError('not a number of the form major.minor.revision: %r' % number)
    elif versions.numbered(current) and versions.key(number) <= versions.key(current):
        raise ExportError('%s is not above the current %s' % (number, current))
    spec = {k: spec[k] for k in ('about', 'title')} | {'version': number} | {k: v for k, v in spec.items() if k not in ('about', 'title', 'version')} \
        if 'about' in spec and 'title' in spec else dict(spec, version=number)
    p.write_text(json.dumps(spec, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    return {'version': number, 'previous': current, 'written': LIST, 'next': 'commit the export list, then export'}


def compare_previous(dest, previous):
    """What the copy changed since the last published version, and whether its number says so: (result, finds)."""
    import update_bank
    dest, previous = Path(dest), Path(previous)
    old, new = (json.loads((t / EXPORT).read_text(encoding='utf-8')) for t in (previous, dest))
    own = {'README.md', 'LICENSE', EXPORT, NOTES}
    files = lambda t: {p.relative_to(t).as_posix() for p in t.rglob('*') if p.is_file() and '.git' not in p.relative_to(t).parts} - own
    a, b = files(previous), files(dest)
    schema = sorted({c for lang in bank_schema.available_locales(dest) if lang in bank_schema.available_locales(previous)
                     for c in update_bank.schema_changes(previous, dest, lang)})
    differ = sorted(rel for rel in a & b if (previous / rel).read_bytes() != (dest / rel).read_bytes())
    calls_for = 'minor' if schema or a ^ b else 'revision' if differ else None  # a major is the owner's word, never a rule
    result = {'previous_version': old.get('version'), 'calls_for': calls_for, 'schema_changes': schema,
              'added': sorted(b - a), 'removed': sorted(a - b), 'changed': len(differ)}
    finds = []
    if versions.numbered(old.get('version')):
        raised = versions.needed_bump(old['version'], new.get('version'))
        result['raised'] = raised
        if raised is None:
            finds.append('the version %s is not above the previous %s' % (new.get('version'), old['version']))
        elif schema and raised == 'revision':
            finds.append('schema names were changed or dropped, which calls for at least a new minor, but the number only raises '
                         'the revision: ' + '; '.join(schema))
    return result, finds


def read_notes(path):
    """The text of a note on what was improved, checked before the first file is copied."""
    path = Path(path).expanduser()
    if not path.is_file():
        raise ExportError('no such notes file: %s' % path)
    if path.stat().st_size > MAX_NOTES:
        raise ExportError('the notes file is larger than %d KiB; it is a short note, not a document' % (MAX_NOTES // 2 ** 10))
    try:
        return path.read_text(encoding='utf-8')
    except UnicodeDecodeError:
        raise ExportError('the notes file is not text and cannot be scanned: %s' % path)


def check_zip_target(root, dest, target):
    """Where the ZIP file may be written: a new file outside the bank and outside the copy it packs."""
    root, dest, target = Path(root).resolve(), Path(dest).resolve(), Path(target).expanduser().resolve()
    if target == root or target.is_relative_to(root):
        raise ExportError('the ZIP file must be outside the bank')
    if target == dest or target.is_relative_to(dest):
        raise ExportError('the ZIP file must be outside the folder it packs')
    if target.exists():
        raise ExportError('the ZIP file exists already: %s' % target)
    if not target.parent.is_dir():
        raise ExportError('the folder for the ZIP file does not exist: %s' % target.parent)
    return target


def pack(dest, target, top):
    """Pack an export folder as one ZIP file with a single top folder, and return the file's SHA-256. Links are left
    out; an export holds none. The mode of each file is kept, so the hook stays executable where the file is unpacked."""
    dest, target = Path(dest), Path(target)
    with zipfile.ZipFile(target, 'x', zipfile.ZIP_DEFLATED) as z:
        for p in sorted(dest.rglob('*')):
            if p.is_file() and not p.is_symlink():
                z.write(p, '%s/%s' % (top, p.relative_to(dest).as_posix()))
    return hashlib.sha256(target.read_bytes()).hexdigest()


def top_folder(title, version):
    """The folder a packed export unpacks to: the title in a form every file system takes, and the version."""
    return '%s-%s' % (re.sub('[^a-z0-9]+', '-', (title or 'brain').lower()).strip('-') or 'brain', version)


def export(root, dest, date=None, working_tree=True, notes=None, zip_file=None, previous=None):
    root, dest = Path(root).resolve(), Path(dest).resolve()
    if dest == root or dest.is_relative_to(root):
        raise ExportError('the destination must be outside the bank')
    if dest.exists() and any(dest.iterdir()):
        raise ExportError('the destination exists and is not empty')
    notes_text = read_notes(notes) if notes else None
    if previous and not (Path(previous) / EXPORT).is_file():
        raise ExportError('--previous is not an export of the brain: %s holds no %s' % (previous, EXPORT))
    if zip_file:
        if working_tree:
            raise ExportError('--zip packs a copy to hand over, and a trial of uncommitted work is never handed over')
        zip_file = check_zip_target(root, dest, zip_file)
    files, spec = selection(root, working_tree)
    number = spec.get('version')
    if number is not None and not versions.numbered(number):
        raise ExportError('`version` in the export list is not of the form major.minor.revision: %r' % number)
    date = date or datetime.date.today().isoformat()
    for rel in files:
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if rel.startswith('00-System/') and rel.count('/') == 1 and rel.endswith('.md'):  # a rule note
            text = strip_front_matter((root / rel).read_text(encoding='utf-8'), set(spec['strip_front_matter']))
            if rel in EMPTIED:
                text = empty_tables(text)
            target.write_text(neutral_head(text, target.stem, date), encoding='utf-8')
        else:
            shutil.copy2(root / rel, target)
        text = target.read_text(encoding='utf-8')
        if strip_references(text) != text:
            target.write_text(strip_references(text), encoding='utf-8')
    # The bank's name is the new owner's; setup puts the bank folder's name in the title.
    for rel in TITLED:
        retitle(dest / rel, BLANK_TITLE)
    # Sentences that only the excluded scripts write go with them.
    dropped = unused_texts(root, files, spec)
    for p in sorted((dest / bank_schema.LOCALES).glob('*.json')):
        loc = json.loads(p.read_text(encoding='utf-8'))
        loc['texts'] = {k: v for k, v in loc.get('texts', {}).items() if k not in dropped}
        p.write_text(json.dumps(loc, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    copied_list = json.loads((dest / LIST).read_text(encoding='utf-8'))
    copied_list['common_names'] = []  # a new bank names its own common words
    copied_list['repository'] = ''  # a new bank publishes, if ever, from its own repository
    (dest / LIST).write_text(json.dumps(copied_list, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    types = json.loads((dest / bank_schema.TYPES).read_text(encoding='utf-8'))
    types['domains'] = []
    types['renamed'] = {}
    types['relation_families']['reason_required_from'] = date  # the rule applies in a new bank from its start
    types['rule_start'] = {k: date for k in types.get('rule_start', {})}
    (dest / bank_schema.TYPES).write_text(json.dumps(types, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    source = bank_schema.schema_locale(root)
    meta = {'source_locale': source, 'exported': date}
    base = based_on(root)
    if base:
        meta['based_on'] = base  # a receiving bank compares the copy with this version to see what was changed
    if spec.get('title'):
        meta['title'] = spec['title']  # setup proposes the folder '<first name>-<title>' (setup_bank.folder_name)
    if spec.get('repository'):
        meta['repository'] = spec['repository']  # setup keeps a clone's origin as upstream when it is this repository
    if source != bank_schema.DEFAULT_LOCALE and bank_schema.DEFAULT_LOCALE in bank_schema.available_locales(dest):
        # Shown in English; setup puts the names back from their places, because rendering back from English is not safe
        # (English names such as `text` or `topic` are also ordinary words).
        import render_locale
        import setup_bank
        meta['rendered'] = rendered(dest, source, bank_schema.DEFAULT_LOCALE)
        setup_bank.arrange_templates(dest, bank_schema.DEFAULT_LOCALE)
        meta['shown_locale'] = bank_schema.DEFAULT_LOCALE
    # A licence, and one version over what was copied, so a receiver of two exports can tell them apart. The version is
    # the date and a checksum of the copy before these three files; the commit stays in the bank's log.
    if notes_text is not None:
        (dest / NOTES).write_text(strip_references(notes_text), encoding='utf-8')  # before the version, so it covers the note
    (dest / 'LICENSE').write_text(MIT % dict(year=date[:4], holder=spec.get('licence_holder') or 'The contributors'), encoding='utf-8')
    build = manifest(dest)[:8]
    if number:
        meta['version'], meta['build'] = number, build
    else:
        meta['version'] = '%s.%s' % (date, build)  # a bank whose export list has no number yet
    meta['modules'] = {name: len(files) for name, files in spec['module_files'].items()}
    # export.json keeps the order setup and the tests know: the places of the names last.
    meta = {k: meta[k] for k in sorted(meta, key=lambda k: k == 'rendered')}
    (dest / '00-System/export.json').write_text(json.dumps(meta, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    (dest / 'README.md').write_text(guide(dest, spec, meta['version'], base, meta.get('build')), encoding='utf-8')
    finds = scan(dest, traces(root), [spec.get('repository')])
    name_finds = scan_names(dest, content_names(root), set(spec.get('common_names', [])))
    r = subprocess.run(['git', 'rev-parse', '--verify', '--quiet', 'HEAD'], cwd=root, capture_output=True, text=True, encoding='utf-8')
    head = r.stdout.strip() if r.returncode == 0 else 'no commit'  # a new bank before its first commit
    name = versions.ident(meta['version'], meta.get('build'))
    compared, version_finds = compare_previous(dest, previous) if previous else (None, [])
    packed = {}
    if zip_file and not (finds or name_finds or version_finds):  # a copy with finds is not to be shared, so it is not packed
        packed = {'zip': str(zip_file), 'zip_sha256': pack(dest, zip_file, top_folder(spec.get('title'), name))}
    if previous:
        packed.update(since_previous=compared, version_finds=version_finds)
    return {'dest': str(dest), 'files': sum(p.is_file() for p in dest.rglob('*')), 'source_locale': meta['source_locale'], 'excluded': spec['exclude'],
            'excluded_files': spec['excluded_files'], 'texts_dropped': len(dropped),
            'version': meta['version'], 'build': meta.get('build'), 'ident': name, 'based_on': base, 'notes': notes_text is not None, **packed, 'modules': meta['modules'],
            # For the bank's own log, never for the copy: the commit the export was made from and one checksum over the copy.
            'commit': head + (' with uncommitted changes' if uncommitted(root, files) else ''), 'manifest_sha256': manifest(dest),
            'finds': finds, 'name_finds': name_finds}


SYLLABLES = ('ba', 'do', 'ke', 'lu', 'mi', 'no', 'ra', 'se', 'ti', 'vo', 'za', 'fe', 'gu', 'ha', 'jo', 'pe', 'ry', 'wi')


def trial_name(folder, rng=None, tries=200):
    """An invented owner name for the trial setup that occurs nowhere in the copy, in any case.
    Why: the trial bank's own export test scans for the owner's name and each part of it, so a name taken from a skill,
    a test or a rule is found as a trace, and the trial fails for a reason that is not in the export."""
    import random
    rng = rng or random.Random()
    text = '\n'.join(p.read_text(encoding='utf-8', errors='ignore') for p in sorted(Path(folder).rglob('*'))
                     if p.is_file() and '.git' not in p.parts).casefold()
    for _ in range(tries):
        parts = [''.join(rng.choice(SYLLABLES) for _ in range(3)).capitalize() for _ in range(2)]
        if all(part.casefold() not in text for part in parts):
            return ' '.join(parts)
    raise ExportError('found no invented name that is absent from %s' % folder)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--dest', type=Path, help='a new or empty folder outside the bank')
    ap.add_argument('--root', type=Path, default=ROOT)
    ap.add_argument('--working-tree', action='store_true',
                    help='copy the files as they are on disk, also with uncommitted changes; for trials and tests, never for an export to hand over')
    ap.add_argument('--notes', type=Path, metavar='FILE', help='a short note on what was improved and why; goes into the copy as %s and is scanned' % NOTES)
    ap.add_argument('--zip', dest='zip_file', type=Path, metavar='FILE', help='also pack the copy as this new ZIP file outside the bank; written only when the scan finds nothing')
    ap.add_argument('--previous', type=Path, metavar='FOLDER', help='the last published version, to say which part of the number the changes call for')
    ap.add_argument('--set-version', metavar='NUMBER', help='give the brain its number (major.minor.revision) in the export list, and stop')
    ap.add_argument('--bump', choices=versions.PARTS, help='raise that part of the number in the export list, and stop')
    ap.add_argument('--manifest', type=Path, metavar='FOLDER', help='print the checksum of an export folder, to compare with the log, and stop')
    ap.add_argument('--trial-name', type=Path, metavar='FOLDER', help='print an invented owner name that occurs nowhere in the export folder, and stop')
    a = ap.parse_args()
    if a.trial_name:
        print(json.dumps({'name': trial_name(a.trial_name)}, ensure_ascii=False, indent=1))
        return
    if a.manifest:
        print(json.dumps({'folder': str(a.manifest), 'manifest_sha256': manifest(a.manifest)}, indent=1))
        return
    if a.set_version or a.bump:
        try:
            print(json.dumps(set_number(a.root, a.set_version, a.bump), ensure_ascii=False, indent=1))
        except ExportError as e:
            print(json.dumps({'error': str(e)}, ensure_ascii=False, indent=1))
            sys.exit(1)
        return
    if not a.dest:
        ap.error('--dest is required')
    try:
        out = export(a.root, a.dest, working_tree=a.working_tree, notes=a.notes, zip_file=a.zip_file, previous=a.previous)
    except ExportError as e:
        print(json.dumps({'error': str(e)}, ensure_ascii=False, indent=1))
        sys.exit(1)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    sys.exit(1 if out['finds'] or out['name_finds'] or out.get('version_finds') else 0)


if __name__ == '__main__':
    main()
