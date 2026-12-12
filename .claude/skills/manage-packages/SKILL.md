---
name: manage-packages
description: Show, add, check and remove the bank's extra packages – pdf-light and pdf-full – with a short for and against for each, and only on the owner's yes. Use when the owner asks what can be added to the bank, wants PDF support, wants to free disk space or remove a package, and from set-up-bank and prepare-source when a package is offered.
---

# Manage packages

The bank itself needs Python and nothing else. An extra package is something fetched from the internet for a part the bank works without; today that is PDF sources. A package is installed only when the owner asks for it or says yes to an offer, and it can be removed again. The rule is in [Agent instructions](../../../00-System/Agent%20instructions.md) point 14.
Why: every package is a place where a new bank can break, and a download is the owner's decision, so the owner must be able to see what a package gives and costs before choosing.

## Contract

| | |
| --- | --- |
| Kind | block |
| Takes | the owner's question about packages, or an offer from `set-up-bank` or `prepare-source` |
| Delivers | the overview with for and against; with the owner's yes a package added and checked, or removed; the owner's answer in the log |
| Object types | `conversation` |
| Uses | `write-log`, `log-improvement`; called from `set-up-bank` and `prepare-source` |
| Needs the owner's yes | yes: to every package that is added and every package that is removed |
| Runs without the owner | yes (the overview only); nothing is added or removed without the owner |

## 1. See what is there

```bash
python3 00-System/scripts/local_env.py --packages
```

It fetches and changes nothing. Each package says whether it is `installed`, what is `missing` when it is only partly there, and its size: `on_disk_mb` is what it takes now, `measured_mb` what it took when measured on macOS.

## 2. Show the owner the overview

Show this, in the language the owner writes in, short, and with the sizes from step 1. Keep both columns: the owner chooses on the against as much as on the for. Do not recommend the largest package by default; say which one fits what the owner has said about their sources, or that the choice can wait.

| Package | Gives | For | Against |
| --- | --- | --- | --- |
| none | Everything except PDF sources: notes, opinions, the journal, web pages, text sources, YouTube subtitles, X posts, validation | Nothing to fetch, nothing that can break | A PDF source waits in the source queue |
| `pdf-light`, about 80 MB, Python 3.9 or newer | PDF sources from the PDF's own text layer, with page check, bound citations, validation of PDFs and shrinking | Small and built in about a minute. The same page check and the same hashes as the full package. Enough for articles and browser printouts with a clean text layer | Long PDFs with tables and columns come out worse: reading order and tables must be repaired by the agent from the page images, which takes time and usage. A scanned page is transcribed by the agent; that is marked, but it cannot be repeated by a machine. The reading edition is marked as made without Docling |
| `pdf-full`, about 2.2 GB, Python 3.12 or newer, adds `pdf-light` too | Docling and OCR on the owner's machine: page layout, tables and scanned pages read by models | The best raw text for long reports, tables, columns and scans. A machine extraction that gives the same text every time. Runs locally and costs no usage | A large download and 2.2 GB on disk. Needs Python 3.12, which may be one more download. Takes minutes to build. Tried only on one kind of machine: macOS on an ARM processor. Docling still makes errors, so the page check is needed all the same |

One measurement to give when the owner asks how much worse the text layer is: on one bank's 286 harder PDFs, the text layer was as close to the checked text as Docling on 60 % of the pages; on pages with tables it found 86 % of the words against Docling's 94 %. The easy PDFs were not in that count.

## 3. When to offer

- **At setup**, from [set-up-bank](../set-up-bank/SKILL.md): show the overview once. The owner chooses none, one of the packages, or to wait. Waiting is a full answer.
- **When a source needs it**, from [prepare-source](../prepare-source/SKILL.md): say which source and why (a PDF and no package; more than 12 pages, tables or columns, or a scanned page and only `pdf-light`), and say what happens on a no: without any package the PDF waits in the queue; with `pdf-light` it is prepared without Docling and marked.
- **When the owner asks** what can be added, or about disk space.

After a no, do not ask again in the same conversation. Offer again the next time a source needs the package, in one sentence.
Why: a no to a package is not a no for ever, but an owner who is asked at every PDF stops reading the question.

## 4. Add a package

Only on the owner's yes to that package.

```bash
python3 00-System/scripts/local_env.py --add pdf-light
```

For `pdf-full`, first find a Python 3.12 or newer. The search fetches nothing and also finds a Python installed by uv or the Windows launcher:

```bash
python3 00-System/scripts/local_env.py --find-python docling
python3 00-System/scripts/local_env.py --add pdf-full --python <the python found>
```

If the search finds none, show its `guidance`: fetching a Python is one more download and needs its own yes. `--add` builds the packages it needs first, fetches the models and ends with the check; its `ok` must be true, and `python3 00-System/scripts/local_env.py --status` shows the same check again. A package that is already there can be added again: only what is missing is fetched.

If a step fails, show the owner the error and say plainly what failed. Do not install the packages another way and do not go on as if the package were there (Agent instructions point 17). `--packages` shows what a failed build left; `--remove` takes it away.

## 5. Remove a package

Show the owner what is removed and how much space it frees (`on_disk_mb` from step 1), and what stops working:

- **`pdf-full` removed:** new long, complex and scanned PDFs are prepared without Docling and marked, or wait. Reading editions already made with Docling stay as they are and are still validated with `pdf-light`.
- **`pdf-light` removed:** no PDF source can be prepared, and validation says that the PDF checks were not carried out. `pdf-full` must be removed first.

On the owner's yes:

```bash
python3 00-System/scripts/local_env.py --remove pdf-full
```

It deletes the package's environment and models in the hidden local folder and nothing else: sources, reading editions, work files and settings stay, and the package can be added again later.

## 6. Log

Record the owner's answer, the package and the result of the check with `write-log`, also when the answer is no or wait.

## Improvements

Record gaps and errors, including your own, with `log-improvement`.
