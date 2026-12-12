---
name: create-actor
description: Find or create people, organisations and products following the bank's rule for who gets a note – authors, senders, publishers and organisations behind studies – without duplicates. Use when a source or a statement has a sender, author or publisher.
---

# Create actor

## Contract

| | |
| --- | --- |
| Kind | block |
| Takes | a name with a role from a source or a statement |
| Delivers | a link to an existing or new person, organisation or product note |
| Object types | `person`, `organization`, `product` |
| Uses | `write-log`, `log-improvement`; afterwards `merge-duplicates` |
| Needs the owner's yes | no |
| Runs without the owner | yes |

## 1. Who gets a note?

A **person note** (`13-People/`, `Template – person.md`) is created for:
- the source's author or authors, journalists included, and
- people whose statements or research carry an extracted claim (`by`).

Other named people appear only as text in the source note.

An **organisation note** (`14-Organizations/`, `Template – organization.md`, `kind`: `company`, `media`, `public`, `research`, `association` or `unknown`, by main activity) is created for:
- the source's publisher (`publisher`). For a journal article the publisher is the journal (`kind: media`); the publishing house (Elsevier, Emerald, Sage …) is mentioned only as text in the source note. If both author and publisher are missing, no sender is created from a guess; the owner approves a sender or rejects the source, and
- organisations a claim is about or builds on, e.g. the university behind a study (`by` or `mentions`).

**A preprint on arXiv or another preprint server:** the publisher is the place of publication, so `publisher` is the preprint server (arXiv, `kind: research`), not the authors' employers. The institutions the authors give as affiliation are organisations behind the study: they go in the source's `mentions` (and in `by` on a statement only when the institution itself is the sender), and on the authors' person notes as `--affiliated-with` when the paper states it. When the paper has since been published in a journal or at a conference and the source is that version, the journal or the conference is the publisher, as for any article. Older sources that do it differently are corrected on use, not in a wave.
Why: with the employers as publisher, the same kind of source gets different senders from one ingestion to the next, and a company looks as if it published what its researchers posted.

A **product note** (`17-Products/`, `Template – product.md`) is created for named products a statement is about, with `maker` pointing to the company. A product is not an organisation.

## 2. Find before you create

Search on name and aliases, including spelling variants and abbreviations, before creating, so the same person or organisation does not get two notes: `python3 00-System/scripts/search.py "<name>" --type person` (or `organization`, `product`), and read `similar` in the dry run of step 3, which lists existing notes with a name or alias close to the new one. If the note exists, link to it. Names from transcripts may be misheard; verify the spelling in another source before the name becomes a note. For a YouTube video that other source is first the video's own description, which `fetch_transcript.py --queue` saves as `video_info.description` in the fetched file. If the identity is doubtful, do not create a new one; mention it to the owner and use `merge-duplicates` if two notes turn out to be the same. A name that does not identify the person or organisation unambiguously, e.g. a first name alone, gets `--identity-incomplete` (`identity: incomplete`).

**An existing note with a shorter or other name.** When a source documents that an existing note is the same person or organisation under a fuller or different name, e.g. »A. Hansen« from a reference list and »Anna Hansen« in a talk about the same book, do not create a second note and do not leave the short name alone. Verify the identity first, through the same work, the same source or the same affiliation; a similar name is not enough, and in doubt nothing is changed and the owner is told. Then give the note the name with the tool, first as a dry run:

```bash
python3 00-System/scripts/create_actor.py --existing "<the note's name>" --alias "<other spelling>" --basis "<which source documents the name, and where>" --actor-file <actor.json> [--apply]
python3 00-System/scripts/create_actor.py --existing "<A. Name>" --rename "<Full Name>" --basis "…" --actor-file <actor.json> [--apply]
```

- `--alias` (repeatable) is for another spelling, an abbreviation or a name in another language; the note keeps its name.
- `--rename` is for the full name of a note that carries initials or an incomplete name. The note gets the new file name and title, the old name stays in `aliases`, the `id` does not change, and every link to the old name is pointed at the new one. The dry run lists the files whose links change (`relinked`). If the note or one of them is closed without the owner (`closed_without_owner`: the owner's own notes, `00-System/`, `03-Bank/`, templates, the career branch), `--apply` needs `--owner-present` and is not run without the owner.
- Both write one `ai_history` entry with `--basis`, and refuse a name another actor note already carries; then the two notes are candidates for `merge-duplicates`.
- A rename follows the links in the numbered folders, as a merge does. Text in the hidden archive (`.archive/`) keeps the old name on purpose: it is history, it is not link-checked, and the old name is still found through the note's alias. The tool therefore writes nothing in `renamed` in `00-System/types.json`.
- After a rename, run `python3 00-System/scripts/refresh.py` and `python3 00-System/scripts/validate.py --changed`, and name the old and the new name in the log. `identity: incomplete` is removed only when the new name identifies them unambiguously; the tool does not touch it.
Why: a note under initials is not found by a search on the full name, and a second note for the same person splits the statements between two senders.

## 3. Write the note

Create the note with the tool, never by hand:

```bash
python3 00-System/scripts/create_actor.py --type person --name "<Name>" --role "<the role as the source states it>" --basis "<which source the name was read in, and where>" --actor-file <actor.json>            # dry run
python3 00-System/scripts/create_actor.py --type organization --kind <kind> --name "<Name>" --role "…" --basis "…" --actor-file <actor.json> --apply
python3 00-System/scripts/create_actor.py --type product --maker "<Organisation>" --name "<Name>" --role "…" --basis "…" --actor-file <actor.json> --apply
```

- `--role` is one or two sentences with roles and affiliations as the source states them. The tool adds the sentence »The role is described as the sources state it and has not been verified.«.
- `--affiliated-with "<Organisation>"` (repeatable) and `--maker` point to organisation notes that exist; create the organisation first. `--alias "<other spelling>"` is repeatable.
- The actor file is the one from `write-log`. `--basis` becomes the scope of the `ai_history` entry for the creation.
- The tool sets `id` (`<type>-<slug>`), `origin: agent`, `method: extracted`, the dates and `aliases`, and generates the type line and the navigation. It refuses a name or alias that an existing person, organisation or product already carries, and a file name any note already has.

The link to the source is not written in the actor's note: it comes from the source's `authors` or `publisher` and the statements' `by`, and the navigation shows it.

## Improvements

Record gaps and errors, including your own, with `log-improvement`.
