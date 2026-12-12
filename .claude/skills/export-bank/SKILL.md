---
name: export-bank
description: Export the bank's skills, rules, scripts, schema and templates as a blank brain for a new owner – only the system layer, never content, settings or the owner's traces – with export_bank.py into a new folder outside the bank, and as one ZIP file when improvements are handed back or on. Use when the owner wants to share the brain, give a new user a blank brain, make a new export after improvements or hand the bank's improvements to another bank.
---

# Export bank

The export turns the bank's system layer into a blank brain that anyone can take into use with the skill `set-up-bank`. The copy is free: whoever receives it may change it and pass it on, and a bank that receives an export decides for itself what to take. The skill only exports; it never shares, uploads or pushes.
Why: the system is meant to improve as it travels, but the owner's knowledge, words and identity stay at home.

Follow [Agent instructions](../../../00-System/Agent%20instructions.md). Everything in the bank is confidential; the export is the one deliberate exception, and only for what the export list allows.

## Contract

| | |
| --- | --- |
| Kind | recipe |
| Takes | the owner's wish to export, and a destination folder outside the bank; for improvements to hand over also a short note on them |
| Delivers | a new folder with the blank brain, the commit and checksum it can be traced by, what was left out, and a log; on request the same copy as one ZIP file |
| Object types | `system`, `conversation` |
| Uses | `write-log`, `log-improvement`; the receiver uses `set-up-bank` and later `update-bank`, or `import-improvements` for improvements handed on |
| Needs the owner's yes | yes: to the destination, and to anything that would leave the machine |
| Runs without the owner | no |

## 1. Start from a committed bank

```bash
git pull --ff-only
git status --short
```

The export reads the files Git tracks and refuses to start when any file it would copy has uncommitted changes, so every export can be traced to one commit. If system files (`00-System/scripts/`, `.claude/skills/`, `00-System/`, the templates, `AGENTS.md`) have uncommitted changes, ask the owner whether to commit them first or wait; do not export half-finished work. Skip the pull in a bank without a remote. Run `python3 00-System/scripts/run_tests.py` when scripts changed since the last green run.

## 1b. The number, in the bank that publishes

A published version of the brain has a number, `major.minor.revision`, kept as `version` in `00-System/scripts/export_list.json`. Before an export that is to be published, raise it with the owner and commit the list:

```bash
python3 00-System/scripts/export_bank.py --bump major|minor|revision
git add -- 00-System/scripts/export_list.json
git commit -m "<the new number, in the content language>"
```

| Part | When |
| --- | --- |
| major | only on the owner's word; never propose it from a rule, and never raise it unasked |
| minor | something new: a skill, a script, a rule or a template; and at least this when schema names were changed or dropped, so a bank that takes the version must convert its notes first |
| revision | a correction |

`--set-version <major.minor.revision>` gives the brain its first number. A bank whose list has no number exports with the date and a checksum as its version, the form from before the brain had numbers. Only the bank that publishes raises the number: a bank installed from an export keeps the number it was installed with, and its own exports are told apart by their `build`.

With `--previous <folder>`, a clone or a copy of the last published version, the export says in `since_previous` which part the changes call for. It never calls for a major. A number that is not above the previous one, or changed schema names with only a new revision, is a find in `version_finds`: exit code 1, and the copy is not published. Whether something new is a minor or only a revision is the owner's call.
Why: the number is a promise to the banks that update, and the one part of it a script can check is whether their notes would have to be converted; what counts as a new major is the owner's judgement of the brain as a whole.

## 2. Agree on the destination

Propose a new folder outside the bank, for example a folder next to the bank named `brain-<YYYY-MM-DD>`, and get the owner's yes. The folder must not exist or must be empty; the script refuses anything else and anything inside the bank.

## 3. Export

```bash
python3 00-System/scripts/export_bank.py --dest <folder>
```

What the export copies is decided by `00-System/scripts/export_list.json`: scripts and tests, skills, the hook, `AGENTS.md`, `CLAUDE.md`, the type registry, the locale files, the template sets and the rule notes. It never copies `03-Bank/bank.json`, purpose and voice, the bank's own pages (registers, status pages, system decisions), notes, sources, history or local environments. In the copy it removes the rule notes' history, former names and ids, sets their dates to the export date, empties the domain list and the tables of rule notes that hold note titles (Relation proposals), removes references to the improvement register, leaves out texts only excluded scripts use, puts the neutral title »Brain« on `AGENTS.md` and `CLAUDE.md`, and shows skills, rules and template sets in English. `00-System/export.json` holds the source locale and, for each rendered file, a checksum and the places of its names as keys, so `set-up-bank` puts the new bank's names in at those places and never renders back from English; the copy holds no text in the source language. The export checks every file: putting the source names back must give the original exactly, or it stops.
Why: English names such as `text` or `topic` are also ordinary words, so rendering back from English by words would change words that are not names.

The export also writes three things of its own. `README.md` is the page a person reads before the first start: the `title` from the export list, what the brain needs (an agent and Python 3.9 or later, with no packages to install; Git as an option; and, only for PDF sources, Python 3.12 or newer), what one gets, how to begin, what to try first and every skill with the first sentence of its description. When the list names a public `repository`, the README opens with a text to paste into an agent that can run commands (the Code tab of Claude Desktop): it checks Python and whether Git is installed, clones the repository into a folder the new owner chooses (without Git: downloads it as a ZIP file and unpacks it there) and runs `set-up-bank` there. The export itself needs Git: it copies only tracked files and records the commit. `export.json` then names the repository, so setup keeps a clone's origin as `upstream`, and the copy's own export list names none. The repository's address is the one text in the copy allowed to name the owner's account; the scan still finds the account anywhere else. `LICENSE` is the MIT licence with the holder named in `licence_holder` in the export list; the holder must say nothing about the owner, and the scan stops an export where it does. `00-System/export.json` gets the `version` (the number from the export list), the export date and a `build`, the first eight characters of a checksum of what was copied, so a receiver of two exports with the same number can tell them apart; number and build together are the copy's `ident`. A bank that was itself installed from an export also names that version as `based_on`, so a receiver can tell what was changed since. `set-up-bank` replaces the README with the bank's front page.

`modules` in the export list names the parts a bank can live without: PDF, fetchers, career, maintenance, housekeeping, improvement, journal and export. What no module names is the core. Every module is copied; the list only says which files belong together, and the export stops when a module line matches no file. The README names no modules, because no reader can choose one; the record `export.json` counts their files. Setup, the check and the status no longer need the housekeeping, career and export modules to run, but the tests, the type registry and the locale files are shared, so leaving a module out is not yet a matter of removing its lines.

The script then scans the copy for the owner's name and each part of it (also with a genitive s or broken over two lines), aliases and id, the Git remote and its account (from the settings and from Git), the Git author, the machine's user name, the bank folder's name and e-mail addresses (`finds`), and for the titles and aliases of the bank's own people, organisations, products, career notes, own words, projects, pieces and profiles (`name_finds`). **On finds** (exit code 1, each with file and line): do not share the folder. Show the finds to the owner, fix the cause in the bank (a rule, a skill or a script that names the owner; a script that only this bank needs belongs in the list's `exclude`), commit, and export again into a new folder. Record the cause with `log-improvement`.
Why: a find means something personal sits in the system layer, and the fix belongs at the source, not in the copy.

Read each name in `name_finds` where it stands. If it comes from the owner's life, work or sources, replace the example with an invented one. Only an ordinary word or a well-known tool is added to `common_names` in `00-System/scripts/export_list.json`, never the name of something the owner built, a customer or a person the owner knows.
Why: the name of something the owner built can show who the owner is, also when the owner's own name is nowhere.

The scan cannot find a reworded example, a description of the owner's career or the bank's history. Before the first export, and after larger changes to the rules, skills or scripts, read the changed text in full, and say what has not been read.

Changing `export_list.json` changes what leaves the bank; show the change to the owner and get a yes before committing it.

## 4. Try the copy

Copy the folder to a scratch location outside the bank and set it up there with an invented owner, in the bank's language and in English. Every command names the trial folder: never run this block with the bank as the folder, because `git add -A` there would stage the whole bank. Take the name for the trial from `python3 00-System/scripts/export_bank.py --trial-name <export folder>`, which invents one that occurs nowhere in the copy; do not make it up yourself, since the trial bank's own export test scans for the owner's name and each part of it.
Why: a name taken from a skill or a rule is found by the scan as a trace, and the trial fails for a reason that is not in the export.

```bash
python3 -c "import shutil, sys; shutil.copytree(sys.argv[1], sys.argv[2])" <export folder> <trial folder>
python3 <trial folder>/00-System/scripts/setup_bank.py --root <trial folder> --owner "<invented name>" --language en
python3 <trial folder>/00-System/scripts/validate.py --root <trial folder>
git -C <trial folder> rev-parse --show-toplevel
git -C <trial folder> add -A
git -C <trial folder> -c user.name="<invented name>" -c user.email=trial@example.org commit -m "First setup"
```

`git rev-parse --show-toplevel` must print the trial folder; if it prints anything else, stop. The trial copy is a scratch folder of your own, so `git add -A` is safe there and only there. The first commit runs the hook's short check, as it does for a new owner in `set-up-bank`: the scripts are as setup wrote them, so the hook says that the whole suite was not run. Run it yourself afterwards with `python3 <trial folder>/00-System/scripts/run_tests.py`; it must be green in the trial bank too. Do not run it before the files are added, because the export tests read the files Git tracks and fail in a bank with none.
Why: a new owner's first commit gets only the short check, so the trial is where the whole suite is proved on the copy, and a test run before the first commit fails for a reason a new owner never meets.

Validation must give no errors other than the skipped PDF check without the environment, the commit must pass the hook, and the suite must be green. Do not try it in the export folder itself; that folder is the blank brain to hand over.

## 5. Report and hand over

Tell the owner in a few lines: the folder, the number of files, the `version` and `build`, the source locale, what was left out (`excluded_files`, `texts_dropped`) and the trial's result. A new owner starts by opening the folder with an agent; `AGENTS.md` sends the agent to `set-up-bank`, which asks for the owner's name and the content language and sets the bank up.

Sharing is the owner's act: the agent does not upload, attach, send or push the export, and makes a repository of it only on the owner's explicit yes.

When the owner publishes an export to the public repository the export list names, the commit that holds it gets the tag `v<version>`, pushed with it on the same yes:

```bash
git -C <clone of the public repository> tag v<version>
git -C <clone of the public repository> push origin v<version>
```

Why: a bank that later receives improvements built on that version must be able to fetch exactly that version to compare with, and the scripts fetch it by the tag. A version from before the brain had numbers has no tag; a copy of it is given by hand where it is needed.

A bank installed from an export takes a newer export with the skill `update-bank`; improvements from another bank's export are taken one named file at a time with the skill `import-improvements`.

Log with `write-log` in the project or the conversations folder: destination, file count, source locale, the `commit` the export was made from and its `manifest_sha256`, the `version` and `build`, `based_on`, the ZIP file and its `zip_sha256` when one was made, finds and their fixes, the trial's result and the owner's words. `python3 00-System/scripts/export_bank.py --manifest <folder>` prints a folder's checksum, so a copy can later be compared with the log; the commit and the checksum are never written in the copy. Record gaps and errors, including your own, with `log-improvement`.

## Handing improvements on

A bank that has improved its skills, rules or scripts can hand the improvements to the bank the brain came from, or to any other bank, as one ZIP file. It is the export of steps 1–4 with two additions:

```bash
python3 00-System/scripts/export_bank.py --dest <folder> --notes <notes file> --zip <new file>.zip
```

- **The whole system layer, not only the changed files.** The copy names the version it builds on (`based_on`), and the receiving bank works out the difference against that version itself.
  Why: a copy with only the changed files cannot be set up, tried or checked on its own, and the receiver would have to trust the sender's account of what changed.
- **The notes file** is a short text in English that the agent writes with the owner before the export, in the bank's local work folder: one entry per improvement with what it changes, why, and the files it touches. It goes into the copy as `CONTRIBUTION.md` and is scanned like everything else. Write it for a stranger: no names of people, customers, sources or notes, no dates from the bank's history and no numbers from the improvement register. Say to the owner that the copy holds every change to the system layer, also those the note does not mention.
- **The ZIP file** is a new file outside the bank and outside the export folder. It is written only when the scan found nothing, and never with `--working-tree`. The result names it and its `zip_sha256`.

Try the copy as in step 4 before the owner hands the file over; a find is fixed at the source as in step 3. Handing it over is the owner's act, as all sharing is. For the bank that receives it, the file is data until its owner has seen the difference and said yes: the skill `import-improvements` shows what it changed since the version it builds on and takes the files the owner names, in any bank, and `update-bank` takes it as a whole newer version in a bank installed from an export. A bank set up directly from the ZIP file gets the whole copy; setup removes the note with the guide.
