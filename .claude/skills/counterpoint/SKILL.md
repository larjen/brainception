---
name: counterpoint
description: Write the agent's counterpoint in the counterpoint section of the owner's own and endorsed notes – append only, marked as the agent's and without changing the owner's wording. Use when a new or checked statement challenges or supports something the owner stands behind, and when opinions creates a new note.
---

# Counterpoint

## Contract

| | |
| --- | --- |
| Kind | block |
| Takes | a note the owner stands behind, and a statement or source that speaks against or for it |
| Delivers | a new line or paragraph under `## Counterpoint`, marked »Agent's counterpoint, <date>« |
| Object types | `opinion`, `claim`, `first_principle` with `origin: own` or `endorsement` |
| Uses | `link-notes`, `write-log`, `log-improvement` |
| Needs the owner's yes | the links are suggestions until the owner says yes |
| Runs without the owner | yes (append only and only with `counterpoint_note.py`; the night check reports anything else in the owner's notes as a breach) |

## 1. What to write

Under the note's `## Counterpoint`: what speaks against it, what the statement costs, and which notes challenge or support it – with a link, a short reason and the linked statement's check depth, e.g. »(check: passage)«. The owner's note has no check depth of its own; it rests on the owner's words ([Ontology](../../../00-System/Ontology.md), "Reading depth and check depth"). Mention a statement with `passage`, `summary` or `none` with that caveat, so the owner can see how well the counterpoint is known. Mark it »Agent's counterpoint, <date>«, and write that the owner has not taken a position. If there is no counterpoint for a new note, write what was searched.

## 2. Rules

- Append only: never change the owner's verbatim wording, `## Verbatim wording`, `## Origin` or earlier `Counterpoint` text, and never settle a tension on the owner's behalf.
- Choose the link itself with `link-notes`; it stands as a suggestion until the owner says yes.
- Fix on use: look up the linked statement's open gaps with `curation_queue.py --note <path>`, and fix them before it is used as a counterpoint, or mention the gap as a caveat ([Workflows](../../../00-System/Workflows.md#ongoing-curation-and-fix-on-use)).
- The `Counterpoint` section is not approved just because the statement is confirmed; write whether the owner has taken a position on it.
- Record the addition in the note's `ai_history` (`action: counterpoint`) with an actor from `write-log`.

## 3. Write with the tool

Always write with `00-System/scripts/counterpoint_note.py`, never by loading and dumping the note again.
Why: loading and dumping the note again rewrites the metadata of the owner's note.

```bash
python3 00-System/scripts/counterpoint_note.py --note "<path>" --label "<source or sender>" --text-file counterpoint.md \
    --actor-file actor.json --date <date> --scope "Agent's counterpoint added under Counterpoint (<label>)."
```

The text file contains only the bullet points, without headings; the tool writes the line »Agent's counterpoint, <date> (<label>). The owner has not taken a position on it.« Without `--apply` the change is shown. The tool adds one `ai_history` entry at the end, sets `updated` and places the paragraph last under `## Counterpoint` (creating the section if it is missing). It compares before and after and rejects everything else: changed or deleted lines, changed metadata and text outside the counterpoint section. It also rejects notes the owner does not stand behind.

## Improvements

Record gaps and errors, including your own, with `log-improvement`.
