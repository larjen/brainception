---
name: merge-duplicates
description: Find and merge duplicate notes and PDFs – people, organisations, sources, statements and topics – with verified identity and every origin kept. Use when the owner wants to clean up duplicates, or when two notes about the same thing, the same URL or the same PDF turn up.
---

# Curate duplicates

Follow [Agent instructions](../../../00-System/Agent%20instructions.md) point 5 and [Workflows](../../../00-System/Workflows.md) under "PDF duplicates" and "Merging notes".

## Contract

| | |
| --- | --- |
| Kind | block |
| Takes | duplicate candidates (notes or PDF files) |
| Delivers | one kept note or file with every origin |
| Object types | all types |
| Uses | `check-statement`, `link-notes`, `write-log`, `log-improvement`; called from `maintain` |
| Needs the owner's yes | when the identity is doubtful; for leftovers (step 2); for the owner's own notes and for a merge that redirects links in files closed without the owner (step 4) |
| Runs without the owner | yes, in batches through `maintain` |

## 1. Find candidates

- **Notes:** `python3 00-System/scripts/find_duplicates.py` (or `--type person`, `organization`, `source`, `claim`, `first_principle`, `opinion`, `product`, `topic`). It groups notes that share a name (without a hash suffix such as » (1a2b3c4d)«), a URL or an original PDF. It changes nothing. A feed or front-page address, which points at no single document, is not a basis; the notes that carry one are named under `urls_not_identifying`.
- **PDFs:** `python3 00-System/scripts/remove_pdf_duplicates.py` shows files with the same bytes or the same shrunk original. `validate.py` also reports them as errors.
- Work in batches, e.g. one type or ten groups at a time. Start with the groups that have the most grounds at once, e.g. both name and URL.

## 2. Verify identity

A candidate is not proof. Read all the notes in the group and their sources. Merge only when at least one of these holds and nothing speaks against it:

- the same URL or the same original PDF,
- for people: the same role, employer or the same kind of posts and style,
- for statements: the same statement with the same scope and the same object type. The same topic is not enough. Notes with several senders are kept as one when they really say the same thing; if there is a real difference, they must not be merged.

Names alone are not enough. Two people can have the same name, and two claims can look alike but say different things. If in doubt, leave them and mention the group to the owner with what speaks for and against.

**Not duplicates:** when the group has been read and the notes are different things, record it, so the group does not come back in every run:

```bash
python3 00-System/scripts/find_duplicates.py --decide <A.md> <B.md> [<C.md> …] --reason "<what separates them>" --log "[[<log>]]"
```

The notes must be the whole candidate group. The decision is written to `03-Bank/curation/duplicate-rulings.json`, bound to the notes' ids and the group's basis; the group reopens if its members or basis change. The register is never edited by hand. A group left in doubt gets no decision. Without the owner (through `maintain`) the register is closed: the group and the reason go under `## To the owner`.

**Leftovers before archiving or merging:** a person or organisation note can be a mistranscription, a group (such as »Others«) or a leftover after corrected sender edges. Before it is archived or merged:

- Find all references, also in the fields (`by`, `mentions`, `affiliated_with` etc.). Read them as parsed YAML, not only as a text search, so no edge is missed.
- Check the name form in the source itself, and for transcripts also against an independent source, e.g. the organiser's programme. If the name is a mistranscription, correct the name and the reference rather than archiving the note.
- Put the proposal to the owner with what you found. Archiving and merging such leftovers requires the owner's yes.

Source notes about the same PDF or URL can cover two different articles, e.g. when the same printout was saved twice with different titles. Compare the text itself.

## 3. Choose which note to keep

The kept note's wording and check fields always win in the tool, so the choice is made here, in this order:

1. **Statements:** keep the best-checked wording. If both are unchecked, check them against the original with the skill `check-statement` before you choose.
2. Otherwise keep the note with the cleanest name, normally the one without »(1a2b3c4d)«.
3. If they are equally clean, keep the one with the most backlinks or content.

The owner's own notes (`origin: own`, `own_words`, notes with `endorsement`) are never merged without the owner's approval; `merge_notes.py` refuses them without `--owner-present`.

## 4. Merge

- **Notes:** dry run `python3 00-System/scripts/merge_notes.py KEEP.md DUPLICATE.md [DUPLICATE.md …]`. Read the result, then run again with `--apply --reason "<what the identity rests on>" --actor-file <actor.json>`. The kept note inherits the duplicate's `materials`, `ai_history`, aliases, domains and relations. The text goes under `## Merged – <date>`, and all links are redirected. With `--actor-file <actor.json>` from `write-log`, the tool moves the merge trace, the duplicate's text included, to the kept note's history file instead of leaving it in the note.
- **The files it touches:** the dry run lists every file whose links would be redirected and marks those that are closed without the owner: the owner's own notes, `00-System/`, `03-Bank/`, the templates and the career branch. If the list, the kept note or a duplicate holds one, `--apply` is refused. With the owner in the session, add `--owner-present`; without the owner, leave the group and write it under `## To the owner` with the files that stopped it.
- **A note that is not an independent entity** (e.g. an invented figure in a source): `--only-origin` with the source note as the kept note. Other links become plain text.
- **PDFs:** `python3 00-System/scripts/remove_pdf_duplicates.py --apply`. It keeps the copy with the most readable name and registers the rest in `03-Bank/curation/pdf-duplicates.json`.

## 5. Follow-up for merged sources and statements

- **Sources:** two merged source notes often each have their own set of claims. Run `find_duplicates.py` for `claim`, `first_principle` and `opinion`, and merge the statements that say the same thing. Claims that only look alike are not merged; whether and how they should be connected is decided with `link-notes`, because similarity alone is no connection.
- **Tensions:** when a tension ends up with two sides that are the same claim, set it to `rejected` with the reason »same claim after merging«. Do not delete it.
- Read the kept note again, and read the duplicate's text in the history file (`history:`) against it. Add what the kept note lacks, remove repeated lines, and correct the text if it contradicts itself.

## 6. Check and log

1. `python3 00-System/scripts/validate.py` with 0 errors.
2. Log with the skill `write-log`: each merge with what the identity rests on, each recorded »not duplicates« decision, and the groups you left in doubt, with reasons. With the owner, it is a conversation log with the owner's words verbatim. Without the owner (through `maintain`) there are no owner words to quote; write the same in the night's report under `## Done`, and mention doubtful groups under `## To the owner`.
3. Commit in a bounded step with a message in the content language. Push only when the owner asks for it.

## Improvements

Record gaps and errors, including your own, with `log-improvement`.
