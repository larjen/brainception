<!-- blank-brain-guide: set-up-bank replaces this page with the bank's front page -->
# Brainception

A knowledge bank for one owner, kept as Markdown notes in a folder and worked by an AI agent. This copy holds the system only: skills, rules, scripts, templates and the type registry. It holds no notes, sources or settings; they come when the owner sets it up.

Version 0.11.1 (build 854375ba).

## Install

Paste this into the Code tab of Claude Desktop, or into another AI agent that can run commands on your computer:

```text
Install the knowledge bank from https://github.com/larjen/brainception for me:
1. Check that Python 3.9 or later is installed, and tell me how to install it if it is missing. Check also whether Git is installed; Git is optional.
2. Ask me my first name and where the new bank is to live, and suggest a folder in my home folder named `<first name>-brainception`, in lower case with only a-z, 0-9 and hyphens (æ, ø and å become ae, oe and aa; other accents are dropped), so the name is safe on every system. With Git, clone the repository there; without Git, download the repository as a ZIP file and unpack it with Python (`python -m zipfile -e <file> <folder>`), which keeps the file names on every system; the ZIP file holds one top folder, and its content is what goes in the new folder.
3. Read AGENTS.md in that folder and run the skill set-up-bank there with me.
4. When it is done, tell me to open that folder for all later work with the bank.
```

The bank is set up on your computer and stays there. Nothing is pushed to this repository. To take a newer version later, ask the agent to update the bank: the skill `update-bank` fetches it, shows what changes and writes only the system files on your yes, never your notes. A bank installed before that skill existed gets it by copying `.scripts/update_bank.py` from this repository into the bank; the script runs there on its own, and the first update brings the rest.

## What it needs

- An AI coding agent that reads `AGENTS.md` or `CLAUDE.md` and the skills in `.claude/skills/`.
- Git is optional. With Git the bank keeps its history: a deleted file can be fetched back, checks cover only what changed, and the bank can be kept in a private GitHub repository if the owner wants. Without Git the bank works all the same; nightly maintenance and export need Git, and the bank can be put under Git later.
- Python 3.9 or later, and nothing else: no packages are installed. The one library the scripts use, PyYAML, comes with the brain as source in `.scripts/yaml/` (MIT). Where `python3` does not exist, as on many Windows machines, use `python` or `py`.
- Only for PDF sources, and only if the owner asks for it: one of two extra packages in a hidden folder. The light one, about 80 MB, reads a PDF's own text layer and builds with the same Python. The full one, about 2.2 GB, adds Docling and OCR for long, complex and scanned PDFs and needs Python 3.12 or newer (the agent also finds one installed by uv). The agent shows the for and against of each and fetches nothing without the owner's yes. Without them the bank works for everything else, and a package can be added or removed at any time.
- A Markdown reader such as Obsidian is useful for reading and overview. It is not required.

## Getting Python

Check first what is there: `python3 --version`, and on Windows also `python --version` and `py --version`. Version 3.9 or later is enough. Installing Python is the owner's own step: the agent says how and does not do it.

- **Windows.** Download the installer from https://www.python.org/downloads/ and run it; where it offers to add Python to PATH, say yes. Python from the Microsoft Store works too. Open a new terminal afterwards. A `python3` that prints nothing or opens the Microsoft Store means that no Python is installed: the command is only a shortcut to the store.
- **macOS.** On a Mac without the developer tools, `python3` runs nothing and a window offers to install the command line developer tools. A yes installs them, with Python and Git, and takes some minutes. The other way is the installer from https://www.python.org/downloads/; after it, run `Install Certificates.command` in the Python folder under Applications once, or fetching from the internet stops with a certificate error.
- **Linux.** Python is usually installed. If it is not, install the system package `python3` with the system's own package manager (on Arch the package is called `python`). On Debian and Ubuntu the extra packages for PDF sources also need the system package `python3-venv`.

## First start

1. Put the folder where the bank is to live, and give it the name the bank is to have, for example `<first name>-brainception` in lower case with only a-z, 0-9 and hyphens.
2. Open the folder with the agent and ask it to set up the bank. `AGENTS.md` sends it to the skill `set-up-bank`, which asks for the owner's name and the content language, makes the folders and the owner's pages, and with Git makes the first commit and asks whether the owner wants the bank in a private GitHub repository.
3. Setup replaces this page with the bank's own front page.

Everything in a bank is treated as confidential. Nothing is pushed or shared unless the owner asks.

## Skills

The agent picks the skill from the task; `00-System/Workflows.md` says which. The column Part says whether a skill is in the core or in a module.

| Skill | Part | What it does and when |
| --- | --- | --- |
| `assign-topics` | core | Give subject notes domains and topics following the theme structure – 1–3 subdomains in topics, the most important first, with domains derived – and run the classification queue. Use when a new source, a new statement or a tension needs topics, and before an ingestion or batch is finished. |
| `check-statement` | core | Block that checks one statement against the source's original – source_check, check_depth, confidence, sender and bound citation – and corrects overstated renderings with history. Called from source-check, extract-statements, re-checks and maintenance when a statement is to be verified. When the owner asks for a check of a source or a statement, use source-check, which calls this block. |
| `close-project` | housekeeping | Close a project on the owner's word with the three safeguards – finished pieces to 33-Writing, the owner's positions to opinions and links fixed – and move the folder to 99-Archive/Projects. Use when the owner says a project is finished, abandoned or should be archived. |
| `counterpoint` | core | Write the agent's counterpoint in the counterpoint section of the owner's own and endorsed notes – append only, marked as the agent's and without changing the owner's wording. Use when a new or checked statement challenges or supports something the owner stands behind, and when opinions creates a new note. |
| `create-actor` | core | Find or create people, organisations and products following the bank's rule for who gets a note – authors, senders, publishers and organisations behind studies – without duplicates. Use when a source or a statement has a sender, author or publisher. |
| `create-project` | core | Find or create the project when the owner starts on a piece, a sparring session, an improvement of the bank or a trial – one folder in 36-Projects with goal, next step and the owner's brief verbatim. Use at "I want to write about …", "let's spar about …" and before the first project log. |
| `create-source-note` | core | Create the source folder and source note for a new source – original unchanged in the source material folder with origin, file name, url_basis, shrinking and short source form – with create_source_note.py. Use in ingest-source after find-existing-source and before prepare-source. |
| `empty-trash` | housekeeping | Monthly deletion of clutter – old logs, completed plans, archived projects, old archive folders and unused registers – after the owner's yes to a concrete list, recorded and recoverable from Git, or moved to the trash folder in a bank without Git. Use when the owner wants to empty the trash, or when the clean-up is due. |
| `export-bank` | export | Export the bank's skills, rules, scripts, schema and templates as a blank brain for a new owner – only the system layer, never content, settings or the owner's traces – with export_bank.py into a new folder outside the bank, and as one ZIP file when improvements are handed back or on. Use when the owner wants to share the brain, give a new user a blank brain, make a new export after improvements or hand the bank's improvements to another bank. |
| `extract-statements` | core | Extract the central statements from a source that has been read – claims, findings, first principles, opinions and advice – with object type, sender, scope, source check and bound citation. Use in ingest-source, source-check and source-coverage when a statement is created or gets a new source. |
| `fetch-transcript` | fetchers | Fetch YouTube subtitles without rewriting for sources without an original and save them as material, after checking whether the bank already has them. Use when the owner wants to fetch transcripts, when a YouTube source lacks an original before a source check, or when a video is ingested. |
| `fetch-x-post` | fetchers | Fetch X posts without rewriting for sources without an original – through X's oEmbed and, for truncated posts, r.jina.ai with a cross-check – and save them as material. Use when the owner wants to fetch X posts, when an X source lacks an original, or when an X post is ingested. |
| `find-existing-source` | core | Check whether a file, a link or the sources in a folder already exist in the bank, also under another title or as another copy. Use for "does this source exist?", "what is missing from the folder?" and as the mandatory duplicate check before ingestion. A pure lookup changes nothing. |
| `find-overlooked-opinions` | journal | Go through saved conversations and own words for the owner's positions that are missing from the opinion notes. Use when the owner wants to find overlooked opinions or go through old conversations. Use opinions for a new statement and source-coverage for sources' views. |
| `find-statements` | core | Find the bank's statements that may relate to a statement or question, with broad word search on inflections, synonyms, English terms and the opposite statement across all domains. Use when searching for the same statement, support, counterarguments or tensions. |
| `import-improvements` | core | Take improvements to skills, rules and scripts from another bank's export into this bank – compare the version the contribution builds on, the contribution and the bank as it is, show the owner what the other bank changed, and merge only the files the owner names into the bank's own files, with import_bank.py. Use when the owner has received a ZIP file or a folder with another bank's improvements, asks what another bank changed, or wants to take some of it in. For a whole newer version of the brain, use update-bank. |
| `improve-bank` | improvement | Assess the improvement register and the bank's machine signals, and show the owner at most three recommendations for rules, skills and scripts with evidence, change and cost. Use when the owner asks what should be improved, wants to go through the register or wants to know whether improvements work. Carries out nothing without the owner's yes. For gaps in the bank's content, use maintain. |
| `ingest-source` | core | Ingest new sources into the bank – duplicate check, source note, reading edition, statements, counterpoint, tensions, actors, topics, opinion proposals, log and validation. Use when the owner asks to ingest sources now or to run the source queue. Files the owner merely sends are put in the queue with queue-source. |
| `journal` | journal | Keep the owner's personal journal with events, reflections, decisions and dated follow-up. Use when the owner wants to write a journal or diary, save a personal experience, follow up on a decision or look back on a period. |
| `link-notes` | core | Choose and write the connection between two notes from the relation registry, with test questions, one reasoning line per connection and proposals instead of direct connections to the owner's own notes. Use in every task that connects notes. |
| `log-improvement` | core | Shared block that records gaps and errors, including the agent's own, in 00-System/Improvements.md without changing the bank. Used by every skill at the end, and when an agent discovers an error or a rule gap or gets a correction from the owner. Whether a wish or a correction from the owner is a repetition is decided first with recurring-needs. |
| `maintain` | maintenance | Curate the bank's content in small, safe batches – source check, check depth, duplicates, tensions, statements without a source – also nightly without the owner. Use when the owner wants to curate or maintain the bank, or asks what the bank is missing or how it stands. For gaps in rules, skills and scripts, use improve-bank. |
| `manage-packages` | core | Show, add, check and remove the bank's extra packages – pdf-light and pdf-full – with a short for and against for each, and only on the owner's yes. Use when the owner asks what can be added to the bank, wants PDF support, wants to free disk space or remove a package, and from set-up-bank and prepare-source when a package is offered. |
| `merge-duplicates` | housekeeping | Find and merge duplicate notes and PDFs – people, organisations, sources, statements and topics – with verified identity and every origin kept. Use when the owner wants to clean up duplicates, or when two notes about the same thing, the same URL or the same PDF turn up. |
| `ocr-image` | pdf | Read text in images or selected PDF pages with local OCR and keep engine, version, positions and raw result. Use for scanned text, text in images and checking PDF extracts. Use source-check to assess statements; OCR is not a subject-matter source check. |
| `opinions` | core | Record, confirm, change and find the owner's own statements and own words, marked as the owner's. Use when the owner says what the owner thinks ("I think", "I agree"), answers an opinion proposal, wants to change an opinion or asks what the owner thinks. |
| `prepare-source` | core | Check source material and prepare the reading edition in the source's folder – PDF with local Docling or, for short browser printouts and in a bank without the full PDF package, the text layer, preserved raw layers, page check and version preservation; other formats with the existing extract. Use source-check to verify statements. |
| `queue-source` | core | Put a file or URL the owner wants in the bank into the source queue 01-Inbox/Queue for later ingestion. Use when the owner sends a file or a link as a source, also without a message, or asks what is in the queue. Use ingest-source for "ingest now" or "run the queue". |
| `recurring-needs` | improvement | Decide whether a wish, a question or a process correction from the owner is a repetition, and record it as a candidate for a new or improved skill. Use at the second independent occurrence of the same practical need, at repeated process corrections, or when the owner asks about recurring needs and possible skills. The item itself is written with log-improvement. |
| `review-night-run` | maintenance | Review a night's maintenance on main together with the owner – report, rule check and at least three spot checks of the night's decisions against the sources – and fix or roll back only on the owner's yes. Use when the owner asks what the night run found, or wants to review a night. |
| `set-up-bank` | core | Set up a blank brain for its new owner on first start – ask the owner's name and the content language, run setup_bank.py, offer the extra packages with their for and against, check and log, and with Git make the first commit and offer a private GitHub repository. Use when 00-System/bank.json is missing, or when the owner asks to set up the bank. |
| `shrink-pdf` | pdf | Shrink large PDF copies of online sources without changing text or page count, and record the replacement in the source note and the register of shrunk attachments. Use when the owner wants to shrink or compress PDFs, or when new PDFs take up a lot of space. |
| `source-check` | maintenance | Check statements against the source's original, correct overstated renderings with traceability, run counterpoint and triage affected tensions. Use when the owner asks for a source check or quality assurance, asks whether a statement holds, and before a statement carries a point. Each statement is checked with the block check-statement. |
| `source-coverage` | maintenance | Check whether an existing source's central claims, opinions, arguments and caveats are in the bank, and fill documented gaps. Use when the owner asks whether everything important has been extracted. Use source check for correctness and ingest-source for new sources. |
| `tension` | core | Create and triage tensions between statements – new candidates, contributions to existing tensions and decisions as rejected or confirmed by agent. Use when link-notes finds a dilemma or a possible contradiction, in source checks and in the maintenance tension queue. |
| `tidy-history` | housekeeping | Move old history out of active notes to the hidden archive .archive/history/ without deleting – older source checks, AI wordings, merge sections and link lists. Use when the owner wants to tidy up history, or when notes are heavy with old check sections. |
| `update-bank` | core | Take a newer version of the brain into a bank that was installed from an export – fetch it from the bank's own repository or a copy the owner has, prepare it without running it, show the owner what changes in scripts, skills, rules and schema, and write only the system layer on the owner's yes, with a backup and a rollback. Use when the owner asks to update the bank, asks whether a newer version exists, or has received a new export. |
| `write-log` | core | Shared block for traces – conversation and batch logs in the right place, the actor file for ai_history and replaced text in the note's history file. Use in every task that logs work, records ai_history or replaces text in a note. |

## Modules

The core is setup, sources, statements, opinions, projects, logs and the check. The modules below are the parts a bank can live without. All of them are in this copy; the tests, the type registry and the locale files are shared, so removing a module takes more than deleting its files.

| Module | What | Files |
| --- | --- | --- |
| pdf | PDF sources with a page check, OCR and shrinking. Needs the local docling and ocr environments (Python 3.12 or newer). | 22 |
| fetchers | Fetching YouTube subtitles, X posts and web pages as source material. Uses the internet. | 5 |
| career | Career notes and the career overview. | 2 |
| maintenance | Curation in batches, also at night, with source check, source coverage and the review of a night run. | 9 |
| housekeeping | Merging duplicates, moving old history, the monthly clean-up and closing projects. | 7 |
| improvement | Going through the improvement register and recurring needs with the owner. | 3 |
| journal | The personal journal and the search for overlooked opinions in old conversations. | 2 |
| export | Passing the system on as a blank brain. | 3 |

## Licence

MIT; see `LICENSE`. The copy may be used, changed and passed on.
