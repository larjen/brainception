---
name: set-up-bank
description: Set up a blank brain for its new owner on first start – ask the owner's name and the content language, run setup_bank.py, offer the local environments, check, log and make the first commit. Use when 00-System/bank.json is missing, or when the owner asks to set up the bank.
---

# Set up bank

A blank brain is the system layer alone: scripts, skills, rules, locale files and template sets, as an export delivers it. This recipe makes it one owner's bank in one content language. It asks only two questions; everything else starts from default settings the owner can change later, and the purpose, the voice and the domains come in sparring and with the first sources.
Why: a new owner should be able to start in minutes, and everything personal is better said when there is something to say it about.

Follow [Agent instructions](../../../00-System/Agent%20instructions.md). Talk to the owner in the language the owner writes in until the content language is set, then in the content language.

## Contract

| | |
| --- | --- |
| Kind | recipe |
| Takes | a blank brain without `00-System/bank.json`; the owner's answers to two questions |
| Delivers | `bank.json`, folders, templates, the owner's person note and the bank's own pages in the content language, the link `.agents/skills`, a Git repository with the hook, a setup log and the first commit |
| Object types | `person`, `system`, `conversation` |
| Uses | `write-log`, `log-improvement`; afterwards `queue-source`, `opinions`, `journal` and `assign-topics` |
| Needs the owner's yes | yes: to the summary before setup, to building environments, and to every push |
| Runs without the owner | no |

## 1. Check that the bank is blank

```bash
python3 --version
python3 -c "import yaml; print(yaml.__version__)"
python3 .scripts/bank_schema.py
```

The scripts need Python 3.9 or later and the package PyYAML. Where `python3` does not exist, as on many Windows machines, use `python` or `py` in every command. If the second command fails, tell the owner that one package must be fetched from the internet, and install it only on the owner's yes: `python3 -m pip install --user -r .scripts/requirements.txt`. Without it neither setup, validation nor the test suite can run.
Why: installing fetches code from outside, so the owner decides, and setup refuses to start without the package.

A brain from an export has a `README.md` with what it needs and what is in it, a `LICENSE` and a `version` in `00-System/export.json`. Tell the owner the version. Setup replaces that README with the bank's front page; any other `README.md` is left as it is.

`"set_up": false` means the bank is blank. If it is `true`, stop: the bank is already set up, and setup never runs again on it. If the folder is a Git repository with commits, show `git log --oneline -3` and `git status --short` to the owner and ask before going on.
Why: setup in the wrong folder must do nothing.

## 2. Ask the two questions

Ask in one message:

1. **Your name**, as it should stand on your person note.
2. **The language of the bank's content**: the notes, the generated pages and the conversation. Skills and rules stay in English. Name the locales the bank has (`python3 .scripts/bank_schema.py` lists them under `locales`): with one of them, folders, field values and templates are in that language; with another language, they are in English and the content is in the chosen language.

The language is given as a two- or three-letter code (`da`, `en`, `sv`). Do not ask for more: the bank works without a remote, and the owner can ask later to add a GitHub repository (`git remote add origin <url>`); if the owner volunteers a purpose or domains, keep the words for the log and step 7.

## 3. Show the summary and get the yes

Show in a few lines: the owner's name and the person note's id (`person-<name-in-lowercase-with-hyphens>`), the content language, the schema locale (the content language if there is a locale for it, else `en`), and the folder names (the locale file's `folders` in `00-System/schema/<locale>.json`). Say also that the folder's own name becomes the bank's title in `AGENTS.md`, `CLAUDE.md` and `README.md`, and ask whether the owner wants to rename the folder first. Wait for the owner's yes.

## 4. Run setup

```bash
python3 .scripts/setup_bank.py --owner "<name>" --language <code>
```

The script writes `bank.json`, creates the folders, puts the template set in place, creates the owner's person note and the bank's own pages, creates `.agents/skills`, runs `git init`, sets `core.hooksPath` to `.githooks` and writes the overviews and the navigation. It never overwrites a note or a page that exists, but it renders the system text (skills, rules, scripts, `AGENTS.md`, `CLAUDE.md`) in the bank's locale, by putting each name back at the place the export recorded: `rendered` lists those files. A rendered file that was changed after the export stops setup before the first write; show the owner the files it names. Show the owner the `written` list in short form, and any `skipped` files: they existed already and were left as they were. Tell the owner the `notes`: a bank cloned from the brain's public repository keeps that repository as `upstream`, where new versions come from, and never pushes there; where the system allows no links (Windows outside developer mode), `.agents/skills` is not made, and the skills are still in `.claude/skills/`. On `"error"`, show it and stop. The script checks the package, the template sets and the export's paths before it writes anything, and if a later step fails it removes `bank.json` again, so setup can run again once the cause is fixed.

## 5. Offer the local environments

The bank's PDF work, the full validation and the test suite run in local environments in the hidden `.local/`, which is never in Git. Building them fetches packages from the internet with pip and needs Python 3.12 for the PDF reader. Explain this in two lines and ask. With the owner's yes:

```bash
python3 .scripts/local_env.py --init
python3 .scripts/local_env.py --build docling --python <path to a Python 3.12>
python3 .scripts/local_env.py --status
```

Find a Python 3.12 with `command -v python3.12`; if there is none, tell the owner and go on without it. Without the environments the bank works for notes, text sources and their statements, but PDFs cannot be prepared. `validate.py` then cannot check PDF reading editions or bound citations: it reports that as an error from the first note that has one, and not before; say so.
Why: building fetches code from outside, so the owner decides; the bank must still be usable without it.

## 6. Check

```bash
python3 .scripts/bank_schema.py --check
python3 .scripts/validate.py
```

Show every error to the owner; do not hide or explain away any. Errors in the rule notes from the exported bank are recorded with `log-improvement`, so the next export can fix them.

## 7. Log and commit

Write a setup log with `write-log` (`python3 .scripts/traces.py new --category conversation --title "<Set up the bank> – <agent> <YYYY-MM-DD>" …`, the title in the content language) with the two questions and the owner's answers verbatim, the summary, what setup wrote, the environments and the check. Words the owner volunteered about purpose or domains go in the log as the owner's words; they are not opinions or domains until the owner confirms them later.

Then make the first commit. The repository is new and holds only the blank brain and what setup wrote, so every file is added: run `git status --short`, check that nothing outside the bank's own files is listed, and add the untracked files by name:

```bash
git ls-files --others --exclude-standard -z | xargs -0 git add --
git status --short
git commit -m "<Set up the bank, in the content language>"
```

The commit changes `.scripts/`, so the hook runs the test suite first. If it stops the commit, show the owner the failing tests and record them with `log-improvement`; never bypass the hook with `--no-verify`.
Why: the test gate is a control, and a new bank should learn early whether its scripts work.

The bank has no remote yet. If the owner later adds one, push only on the owner's yes.

## 8. Next steps for the owner

Tell the owner in a few lines what the bank can do now and how to begin: send a file or a link to put it in the source queue (`queue-source`), say what they think (`opinions`), or write in the journal (`journal`). [Purpose](../../../00-System/Purpose.md) and [Voice](../../../00-System/Voice.md) are filled in later in sparring with the owner, and the first domain is proposed when the first sources need one and created with `assign-topics` (`python3 .scripts/add_domain.py`) on the owner's yes. A log written before the first domain exists has `domains: []`; the tool lists such notes as `without_domain`, and they get a domain then with `python3 .scripts/traces.py domain --log <log.md> --domain <key> --date <YYYY-MM-DD>`. Record gaps and errors, including your own, with `log-improvement`.
