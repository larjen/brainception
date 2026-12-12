<!-- blank-brain-guide: set-up-bank replaces this page with the bank's front page -->
# Brainception

A knowledge bank that an AI agent keeps for you. You give it what you read, watch and think. It keeps the sources, writes down what they say with a citation checked against the original, and sets it beside what you think yourself. Everything is Markdown notes in a folder on your own computer.

Version 0.12.0 (build 73b26977).

## What you get

- **Sources kept whole.** Articles, PDFs, web pages, video subtitles and posts are saved unchanged, each with an edition made for reading.
- **Statements you can trace.** The agent extracts the central claims, findings, opinions and advice of a source. Each one names its sender and is tied to a citation that is checked against the original.
- **Your own opinions, kept apart.** What you think is recorded in your words and marked as yours. The agent writes its counterpoint beside it and never changes your wording.
- **Tensions.** Where two statements pull against each other, the bank says so instead of smoothing it over.
- **Projects.** One folder for each thing you write or think through, with the agent as sparring partner.
- **A trail.** Every task is logged, and with Git every change can be seen and undone.
- **Private by default.** The bank stays on your computer. Nothing is pushed or shared unless you ask.

This copy holds the system only: skills, rules, scripts, templates and the type registry. It holds no notes, sources or settings; they come when you set it up.

## Install

Paste this into the Code tab of Claude Desktop, or into another AI agent that can run commands on your computer:

```text
Install the knowledge bank from https://github.com/larjen/brainception for me:
1. Check that Python 3.9 or later is installed, and tell me how to install it if it is missing. Check also whether Git is installed; Git is optional.
2. Ask me my first name and where the new bank is to live, and suggest a folder in my home folder named `<first name>-brainception`, in lower case with only a-z, 0-9 and hyphens (æ, ø and å become ae, oe and aa; other accents are dropped), so the name is safe on every system. With Git, clone the repository there; without Git, download the repository as a ZIP file and unpack it with Python (`python -m zipfile -e <file> <folder>`), which keeps the file names on every system; the ZIP file holds one top folder, and its content is what goes in the new folder.
3. Read AGENTS.md in that folder and run the skill set-up-bank there with me.
4. When it is done, tell me to open that folder for all later work with the bank.
```

The agent asks for your name and the language of your notes, and sets the bank up on your computer. Nothing is pushed to this repository.

## What it needs

| | |
| --- | --- |
| **An AI coding agent** | One that can run commands and reads `AGENTS.md` or `CLAUDE.md` and the skills in `.claude/skills/`. |
| **Python 3.9 or later** | Nothing else: no packages are installed. The one library the scripts use, PyYAML, comes with the brain as source in `00-System/scripts/yaml/` (MIT). Where `python3` does not exist, as on many Windows machines, use `python` or `py`. |
| Git, optional | With Git the bank keeps its history: a deleted file can be fetched back, checks cover only what changed, and the bank can be kept in a private GitHub repository if you want. Without Git the bank works all the same; nightly maintenance and export need Git, and the bank can be put under Git later. |
| PDF support, optional | One of two extra packages in a hidden folder, only if you ask for it. The light one, about 80 MB, reads a PDF's own text layer and builds with the same Python. The full one, about 2.2 GB, adds Docling and OCR for long, complex and scanned PDFs and needs Python 3.12 or newer (the agent also finds one installed by uv). The agent shows the for and against of each and fetches nothing without your yes. Without them the bank works for everything else, and a package can be added or removed at any time. |
| A Markdown reader, optional | Obsidian or another reader is useful for reading and overview. |

## Getting Python

Check first what is there: `python3 --version`, and on Windows also `python --version` and `py --version`. Version 3.9 or later is enough. Installing Python is your own step: the agent says how and does not do it.

- **Windows.** Download the installer from https://www.python.org/downloads/ and run it; where it offers to add Python to PATH, say yes. Python from the Microsoft Store works too. Open a new terminal afterwards. A `python3` that prints nothing or opens the Microsoft Store means that no Python is installed: the command is only a shortcut to the store.
- **macOS.** On a Mac without the developer tools, `python3` runs nothing and a window offers to install the command line developer tools. A yes installs them, with Python and Git, and takes some minutes. The other way is the installer from https://www.python.org/downloads/; after it, run `Install Certificates.command` in the Python folder under Applications once, or fetching from the internet stops with a certificate error.
- **Linux.** Python is usually installed. If it is not, install the system package `python3` with the system's own package manager (on Arch the package is called `python`). On Debian and Ubuntu the extra packages for PDF sources also need the system package `python3-venv`.

## Setting it up by hand

The text under Install does these steps for you. With a copy of the folder already on your computer:

1. Put the folder where the bank is to live, and give it the name the bank is to have, for example `<first name>-brainception` in lower case with only a-z, 0-9 and hyphens.
2. Open the folder with the agent and ask it to set up the bank. `AGENTS.md` sends it to the skill `set-up-bank`, which asks for your name and the content language, makes the folders and your own pages, and with Git makes the first commit and asks whether you want the bank in a private GitHub repository.
3. Setup replaces this page with the bank's own front page.

## Things to try first

Open the bank's folder with the agent and say what you want in your own words. Some places to begin:

| Say | What happens |
| --- | --- |
| "Put this in the bank", with a file or a link | The source is put in the queue for ingestion. |
| "Ingest the queue now" | Each source gets its note and a reading edition, and its central statements are extracted, given topics and checked for tensions with what the bank already holds. |
| "I think …" | Your opinion is recorded in your words, as yours. |
| "What do I think about …?" | The agent finds your own opinions and the statements around them. |
| "Does this statement hold?" | The statement is checked against the source's original, and an overstated rendering is corrected with its history kept. |
| "I want to write about …" | A project folder is made with your brief, a goal and a next step. |
| "What is the bank missing?" | The agent shows where sources are unchecked, statements lack a source and duplicates wait. |

## Updating

Ask the agent to update the bank. The skill `update-bank` fetches the newer version, shows what changes and writes only the system files on your yes, never your notes. A bank from before version 0.12 has a folder `.scripts/` and is converted to the new layout first: ask the agent to follow "A bank in the old layout" in `.claude/skills/update-bank/SKILL.md` of this repository.

## Skills

The agent picks the skill from the task, so you never have to name one. `00-System/Workflows.md` says which skill a task goes to, and the whole text of a skill, with when it is used, is in `.claude/skills/<skill>/SKILL.md`.

| Skill | What it does |
| --- | --- |
| `assign-topics` | Give subject notes domains and topics following the theme structure – 1–3 subdomains in topics, the most important first, with domains derived – and run the classification queue. |
| `check-statement` | Block that checks one statement against the source's original – source_check, check_depth, confidence, sender and bound citation – and corrects overstated renderings with history. |
| `close-project` | Close a project on the owner's word with the three safeguards – finished pieces to 33-Writing, the owner's positions to opinions and links fixed – and move the folder to 99-Archive/Projects. |
| `counterpoint` | Write the agent's counterpoint in the counterpoint section of the owner's own and endorsed notes – append only, marked as the agent's and without changing the owner's wording. |
| `create-actor` | Find or create people, organisations and products following the bank's rule for who gets a note – authors, senders, publishers and organisations behind studies – without duplicates. |
| `create-project` | Find or create the project when the owner starts on a piece, a sparring session, an improvement of the bank or a trial – one folder in 36-Projects with goal, next step and the owner's brief verbatim. |
| `create-source-note` | Create the source folder and source note for a new source – original unchanged in the source material folder with origin, file name, url_basis, shrinking and short source form – with create_source_note.py. |
| `empty-trash` | Monthly deletion of clutter – old logs, completed plans, archived projects, old archive folders and unused registers – after the owner's yes to a concrete list, recorded and recoverable from Git, or moved to the trash folder in a bank without Git. |
| `export-bank` | Export the bank's skills, rules, scripts, schema and templates as a blank brain for a new owner – only the system layer, never content, settings or the owner's traces – with export_bank.py into a new folder outside the bank, and as one ZIP file when improvements are handed back or on. |
| `extract-statements` | Extract the central statements from a source that has been read – claims, findings, first principles, opinions and advice – with object type, sender, scope, source check and bound citation. |
| `fetch-transcript` | Fetch YouTube subtitles without rewriting for sources without an original and save them as material, after checking whether the bank already has them. |
| `fetch-x-post` | Fetch X posts without rewriting for sources without an original – through X's oEmbed and, for truncated posts, r.jina.ai with a cross-check – and save them as material. |
| `find-existing-source` | Check whether a file, a link or the sources in a folder already exist in the bank, also under another title or as another copy. |
| `find-overlooked-opinions` | Go through saved conversations and own words for the owner's positions that are missing from the opinion notes. |
| `find-statements` | Find the bank's statements that may relate to a statement or question, with broad word search on inflections, synonyms, English terms and the opposite statement across all domains. |
| `import-improvements` | Take improvements to skills, rules and scripts from another bank's export into this bank – compare the version the contribution builds on, the contribution and the bank as it is, show the owner what the other bank changed, and merge only the files the owner names into the bank's own files, with import_bank.py. |
| `improve-bank` | Assess the improvement register and the bank's machine signals, and show the owner at most three recommendations for rules, skills and scripts with evidence, change and cost. |
| `ingest-source` | Ingest new sources into the bank – duplicate check, source note, reading edition, statements, counterpoint, tensions, actors, topics, opinion proposals, log and validation. |
| `journal` | Keep the owner's personal journal with events, reflections, decisions and dated follow-up. |
| `link-notes` | Choose and write the connection between two notes from the relation registry, with test questions, one reasoning line per connection and proposals instead of direct connections to the owner's own notes. |
| `log-improvement` | Shared block that records gaps and errors, including the agent's own, in 03-Bank/Improvements.md without changing the bank. |
| `maintain` | Curate the bank's content in small, safe batches – source check, check depth, duplicates, tensions, statements without a source – also nightly without the owner. |
| `manage-packages` | Show, add, check and remove the bank's extra packages – pdf-light and pdf-full – with a short for and against for each, and only on the owner's yes. |
| `merge-duplicates` | Find and merge duplicate notes and PDFs – people, organisations, sources, statements and topics – with verified identity and every origin kept. |
| `ocr-image` | Read text in images or selected PDF pages with local OCR and keep engine, version, positions and raw result. |
| `opinions` | Record, confirm, change and find the owner's own statements and own words, marked as the owner's. |
| `prepare-source` | Check source material and prepare the reading edition in the source's folder – PDF with local Docling or, for short browser printouts and in a bank without the full PDF package, the text layer, preserved raw layers, page check and version preservation; other formats with the existing extract. |
| `queue-source` | Put a file or URL the owner wants in the bank into the source queue 01-Inbox/Queue for later ingestion. |
| `recurring-needs` | Decide whether a wish, a question or a process correction from the owner is a repetition, and record it as a candidate for a new or improved skill. |
| `review-night-run` | Review a night's maintenance on main together with the owner – report, rule check and at least three spot checks of the night's decisions against the sources – and fix or roll back only on the owner's yes. |
| `set-up-bank` | Set up a blank brain for its new owner on first start – ask the owner's name and the content language, run setup_bank.py, offer the extra packages with their for and against, check and log, and with Git make the first commit and offer a private GitHub repository. |
| `shrink-pdf` | Shrink large PDF copies of online sources without changing text or page count, and record the replacement in the source note and the register of shrunk attachments. |
| `source-check` | Check statements against the source's original, correct overstated renderings with traceability, run counterpoint and triage affected tensions. |
| `source-coverage` | Check whether an existing source's central claims, opinions, arguments and caveats are in the bank, and fill documented gaps. |
| `tension` | Create and triage tensions between statements – new candidates, contributions to existing tensions and decisions as rejected or confirmed by agent. |
| `tidy-history` | Move old history out of active notes to the hidden archive .archive/history/ without deleting – older source checks, AI wordings, merge sections and link lists. |
| `update-bank` | Take a newer version of the brain into a bank that was installed from an export – fetch it from the bank's own repository or a copy the owner has, prepare it without running it, show the owner what changes in scripts, skills, rules and schema, and write only the system layer on the owner's yes, with a backup and a rollback. |
| `write-log` | Shared block for traces – conversation and batch logs in the right place, the actor file for ai_history and replaced text in the note's history file. |

## Licence

MIT; see `LICENSE`. The copy may be used, changed and passed on.
