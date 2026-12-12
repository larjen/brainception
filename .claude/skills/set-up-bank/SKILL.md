---
name: set-up-bank
description: Set up a blank brain for its new owner on first start – ask the owner's name and the content language, run setup_bank.py, offer the extra packages with their for and against, check and log, and with Git make the first commit and offer a private GitHub repository. Use when 03-Bank/bank.json is missing, or when the owner asks to set up the bank.
---

# Set up bank

A blank brain is the system layer alone: scripts, skills, rules, locale files and template sets, as an export delivers it. This recipe makes it one owner's bank in one content language. It asks only two questions; everything else starts from default settings the owner can change later, and the purpose, the voice and the domains come in sparring and with the first sources.
Why: a new owner should be able to start in minutes, and everything personal is better said when there is something to say it about.

Follow [Agent instructions](../../../00-System/Agent%20instructions.md). Talk to the owner in the language the owner writes in until the content language is set, then in the content language.

## Contract

| | |
| --- | --- |
| Kind | recipe |
| Takes | a blank brain without `03-Bank/bank.json`; the owner's answers to two questions |
| Delivers | `bank.json`, folders, templates, the owner's person note and the bank's own pages in the content language, the link `.agents/skills`, a setup log; with Git also a repository with the hook, the first commit and, if the owner wants, a private GitHub repository |
| Object types | `person`, `system`, `conversation` |
| Uses | `manage-packages`, `write-log`, `log-improvement`; afterwards `queue-source`, `fetch-transcript`, `opinions`, `journal`, `assign-topics` and `update-bank` |
| Needs the owner's yes | yes: to the summary before setup, to every extra package that is fetched, to creating a GitHub repository, and to every push |
| Runs without the owner | no |

## 1. Check that the bank is blank

```bash
python3 --version
python3 00-System/scripts/bank_schema.py
python3 00-System/scripts/vcs.py
```

The scripts need Python 3.9 or later and nothing else: no package is installed. The one library they use, PyYAML, comes with the brain as source in `00-System/scripts/yaml/`. Where `python3` does not exist, as on many Windows machines, use `python` or `py` in every command. On Windows without Python, `python3` is a shortcut to the Microsoft Store that prints nothing or opens the store: treat no answer as no Python. If there is no Python at all, or it is older than 3.9, stop and tell the owner so in plain words, with how to get Python for the owner's system (below); installing it is the owner's own step. If a script says the folder `00-System/scripts/yaml` is missing, the copy of the brain is incomplete: fetch it again, and install nothing in its place.
Why: a new owner should be able to start with Python alone, and a missing piece must be said at the first command, not worked around.

How the owner gets Python, by system:

- **Windows:** the installer from https://www.python.org/downloads/, with a yes where it offers to add Python to PATH, or Python from the Microsoft Store; then a new terminal, where `python --version` or `py --version` answers.
- **macOS:** on a Mac without the developer tools, `python3` runs nothing and a window offers to install the command line developer tools; a yes installs them, with Python and Git, and takes some minutes. The other way is the installer from https://www.python.org/downloads/; after it the owner runs `Install Certificates.command` in the Python folder under Applications once, or fetching from the internet stops with a certificate error.
- **Linux:** Python is usually installed; if not, the owner installs the system package `python3` with the system's own package manager (on Arch the package is called `python`). On Debian and Ubuntu the extra packages for PDF sources also need the system package `python3-venv`.

Why: a new owner who is not a developer needs the concrete step for their own machine, and an agent that guesses it may send them the wrong way.

Git is an option. `vcs.py` says whether it is installed (`git_installed`). Without it, tell the owner in two lines that the bank works without Git, and that Git adds history: a deleted file can be fetched back, checks cover only what changed, and the bank can be kept in a private GitHub repository. Ask whether the owner wants to install Git first; on a no, or no answer, go on without it. Installing Git is the owner's own step on the owner's machine; say how for the system, and do not install it yourself.
Why: a new owner should be able to start without a developer tool, but should know what Git would give before choosing.

A brain from an export has a `README.md` with what it needs and what is in it, a `LICENSE` and a `version` in `00-System/export.json`. Tell the owner the version. Setup records the checksum of every system file there, so the skill `update-bank` can later take a newer version without overwriting what the owner has changed. Setup replaces that README with the bank's front page; any other `README.md` is left as it is.

`"set_up": false` means the bank is blank. If it is `true`, stop: the bank is already set up, and setup never runs again on it. If the folder is a Git repository with commits, show `git log --oneline -3` and `git status --short` to the owner and ask before going on.
Why: setup in the wrong folder must do nothing.

## 2. Ask the two questions

Ask in one message:

1. **Your name**, as it should stand on your person note.
2. **The language of the bank's content**: the notes, the generated pages and the conversation. Skills and rules stay in English. Name the locales the bank has (`python3 00-System/scripts/bank_schema.py` lists them under `locales`): with one of them, folders, field values and templates are in that language; with another language, they are in English and the content is in the chosen language.

The language is given as a two- or three-letter code (`da`, `en`, `sv`). Do not ask for more now: GitHub is offered after the first commit (step 8), and if the owner volunteers a purpose or domains, keep the words for the log and step 7.

## 3. Show the summary and get the yes

Show in a few lines: the owner's name and the person note's id (`person-<name-in-lowercase-with-hyphens>`), the content language, the schema locale (the content language if there is a locale for it, else `en`), and the folder names (the locale file's `folders` in `00-System/schema/<locale>.json`). Say also that the folder's own name becomes the bank's title in `AGENTS.md`, `CLAUDE.md` and `README.md`. Get the folder name to propose with `python3 00-System/scripts/setup_bank.py --folder-name "<name>"`: the owner's first name and the brain's title, for example `<first name>-brainception`, in lower case with only a–z, 0–9 and hyphens. If the folder has another name, propose renaming it to that name before setup, and use the owner's answer; the owner may keep the folder's name or choose another. A rename happens before setup and with the agent outside the folder, since the agent's working folder moves with it; tell the owner to open the renamed folder afterwards. Wait for the owner's yes.
Why: the name must be safe on every operating system and file system, and the owner should recognise the bank as their own.

## 4. Run setup

```bash
python3 00-System/scripts/setup_bank.py --owner "<name>" --language <code>
```

The script writes `bank.json`, creates the folders, puts the template set in place, creates the owner's person note and the bank's own pages, creates `.agents/skills`, and with Git runs `git init` and sets `core.hooksPath` to `00-System/hooks`; then it writes the overviews and the navigation. `git` in the result says whether the bank is under Git; without Git a note says what the bank lacks, and you tell the owner. It never overwrites a note or a page that exists, but it renders the system text (skills, rules, scripts, `AGENTS.md`, `CLAUDE.md`) in the bank's locale, by putting each name back at the place the export recorded: `rendered` lists those files. A rendered file that was changed after the export stops setup before the first write; show the owner the files it names. Show the owner the `written` list in short form, and any `skipped` files: they existed already and were left as they were. Tell the owner the `notes`: a bank cloned from the brain's public repository keeps that repository as `upstream` and never pushes there (new versions are taken with the skill `update-bank`, also in a bank without Git); where the system allows no links (Windows outside developer mode), `.agents/skills` is not made, and the skills are still in `.claude/skills/`. On `"error"`, show it and stop. The script checks the package, the template sets and the export's paths before it writes anything, and if a later step fails it removes `bank.json` again, so setup can run again once the cause is fixed.

## 5. Offer the extra packages

First create the local folder; it fetches nothing and needs no question:

```bash
python3 00-System/scripts/local_env.py --init
```

Then show the owner the short overview from [manage-packages](../manage-packages/SKILL.md) step 2: what the bank does with no package, what `pdf-light` and `pdf-full` give, and the for and against of each, with their sizes. Make it plain that the packages concern PDF sources only and that everything else works now: notes, opinions, the journal, web pages, text sources and their statements, YouTube subtitles with `fetch-transcript`, validation and the test suite (the tests that need PDF packages are skipped). The owner chooses none, one of the packages, or to wait; say that the choice can be changed at any time, that a package can be removed again, and that the agent offers a package the first time a source needs it.
Why: a download is the owner's decision, the owner can only choose when the against is shown beside the for, and a no to PDFs must not be read as a no to the bank.

With the owner's yes to a package, add and check it as `manage-packages` step 4 says. On a no, on wait, or if a step fails, go on without it: say what failed, and repeat that a package can be added later. Record the answer in the setup log (step 7).

## 6. Check

```bash
python3 00-System/scripts/bank_schema.py --check
python3 00-System/scripts/validate.py
```

Show every error to the owner; do not hide or explain away any. Errors in the rule notes from the exported bank are recorded with `log-improvement`, so the next export can fix them.

## 7. Log, and commit with Git

Write a setup log with `write-log` (`python3 00-System/scripts/traces.py new --category conversation --title "<Set up the bank> – <agent> <YYYY-MM-DD>" …`, the title in the content language) with the two questions and the owner's answers verbatim, the summary, what setup wrote, the answer about PDF support and the check. Words the owner volunteered about purpose or domains go in the log as the owner's words; they are not opinions or domains until the owner confirms them later.

Without Git, the bank is ready once the log is written: skip the rest of this step and step 8.

With Git, make the first commit. It holds everything setup touched: the new files, and in a bank cloned from the brain's repository also the system files setup rendered in the bank's language and the template set it moved. Stage them with the bank's own command, which adds each file by name and works the same on every system:

```bash
git status --short
python3 00-System/scripts/vcs.py --stage-setup
git status --short
git commit -m "<Set up the bank, in the content language>"
```

Before staging, check in the first `git status --short` that nothing outside the bank's own files is listed. The command prints how many files were new, changed and deleted; `left_unstaged` must be empty, and the second status must show every line staged. After the commit, `git status --short` must be empty: if a file is left, show it to the owner and record it with `log-improvement`. The command refuses once the bank's settings file is committed, so it is never a way to stage another task's files.
Why: a first commit that takes only the new files leaves the bank with system files that look like another agent's unfinished work, and no later task may touch those.

The commit changes `00-System/scripts/` in a cloned bank, so the hook checks the scripts first. When they are exactly as setup wrote them, it runs a short check that takes a few seconds (each script compiles, and the schema is checked) and says that the whole test suite was not run; tell the owner that, and that `python3 00-System/scripts/run_tests.py` runs the suite, which takes some minutes, whenever the owner wants. If a script was changed by hand before the commit, the hook runs the whole suite; tell the owner before it starts. If the hook stops the commit, show the owner what failed and record it with `log-improvement`; never bypass the hook with `--no-verify`.
Why: the scripts were tested before they were published and setup changes only names in their comments, so a new owner should not wait minutes for the first commit; every later change to a script still meets the whole suite.

## 8. Offer a private GitHub repository

Only with Git. Ask one question: does the owner want the bank kept in a private repository on GitHub? Say what it gives (a copy off the machine, and the same bank on several machines) and what it costs (the notes lie on GitHub's servers, in a repository only the owner can see). A no is fine and can be changed at any time; the bank works the same without a remote.
Why: the bank is confidential, so its content leaves the machine only when the owner has chosen it.

On a yes, with the GitHub CLI logged in (`gh auth status`), create the repository as private and push the first commit:

```bash
gh repo create <name> --private --source . --remote origin --push
```

Propose the folder's name as `<name>`, and use the owner's answer. Without the GitHub CLI, the owner creates an empty private repository on github.com and gives you its URL; then run `git remote add origin <url>` and, on the owner's yes, `git push -u origin main`. Never create a public repository. Add the answer and the repository's URL to the setup log; the export finds the remote in Git, so `bank.json` need not change.

If the owner later asks for GitHub, follow the same step. Push only on the owner's yes.

## 9. Next steps for the owner

Tell the owner in a few lines what the bank can do now and how to begin: send a file or a link to put it in the source queue (`queue-source`), say what they think (`opinions`), or write in the journal (`journal`). [Purpose](../../../03-Bank/Purpose.md) and [Voice](../../../03-Bank/Voice.md) are filled in later in sparring with the owner, and the first domain is proposed when the first sources need one and created with `assign-topics` (`python3 00-System/scripts/add_domain.py`) on the owner's yes. A log written before the first domain exists has `domains: []`; the tool lists such notes as `without_domain`, and they get a domain then with `python3 00-System/scripts/traces.py domain --log <log.md> --domain <key> --date <YYYY-MM-DD>`. Record gaps and errors, including your own, with `log-improvement`.
