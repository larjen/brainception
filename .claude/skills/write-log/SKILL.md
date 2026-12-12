---
name: write-log
description: Shared block for traces – conversation and batch logs in the right place, the actor file for ai_history and replaced text in the note's history file. Use in every task that logs work, records ai_history or replaces text in a note.
---

# Write log and history

Traces are written in the right place from the start. This block is the only place the rules are written; other skills refer here. The Git state is fetched by the task that calls the block (Agent instructions point 9).
Why: a trace written in the right place from the start means the bank never has to be tidied up afterwards.

## Contract

| | |
| --- | --- |
| Kind | block |
| Takes | a task to be logged, or text that is replaced in a note |
| Delivers | a log in the right place, an actor file and the note's history file |
| Object types | `conversation`, `system` (history) |
| Uses | `log-improvement`; first `create-project`, afterwards `close-project`, the night's report follows `maintain` |
| Needs the owner's yes | no |
| Runs without the owner | yes |

## Where does the trace belong?

| Trace | Place | When |
| --- | --- | --- |
| Conversation log about a project | `36-Projects/<Title>/<title>.md` with `part_of` | Sessions about a project: a text, sparring, a bank improvement; a sparring gets `kind: dialogue` ([Project folders](../../../00-System/Project%20folders.md)) |
| Conversation log | `34-Conversations/<title>.md` | Other work the owner asked for in a conversation: the owner's words, the agent's interpretation, decisions, answers and opinion proposals. Also the night's report `Maintenance – <date>` (`maintain`, step 6), because the owner reviews it; the night does not write a batch log beside it |
| Batch log | `.archive/history/conversations/<title>.md` | Mechanical batches without new words from the owner: source check and deviation batches, re-checks, clean-up |
| Replaced text in a note | `.archive/history/notes/<note-id>.md` | When a new check, correction, triage or merge replaces text in the note |
| Current content | In the note | Current wording, counterpoint and other content sections; in a tension the latest triage reasoning as the body. The source check's result is in the fields, and its text moves to the history file (`tidy_history.py checks`) |

If in doubt between conversation and batch, use conversation. When a batch reveals something the owner must decide, write the question in the conversation log. If the session is about a project, find or create it first with `create-project`, and write the log in its folder with `--project`.

## 1. Create the log and the actor

```bash
python3 00-System/scripts/traces.py new --category conversation --title "<topic> – <agent> <YYYY-MM-DD>" --date <YYYY-MM-DD> \
  --agent "<agent>" --model "<model>" --model-id <id> --evidence "<where the model name is documented>" \
  [--domain <domain>] --owner-words "<the owner's words, verbatim>" --actor-out .local/work/actor-<topic>.json \
  [--project "<Title>"] [--kind dialogue]
```

`--domain` can be repeated and is needed as soon as the bank has a domain: `validate.py` rejects a conversation log without one. Only in a new bank without domains is it left out; the log gets its domain later with `python3 00-System/scripts/traces.py domain --log <log.md> --domain <key> --date <YYYY-MM-DD>`. `--project` puts the log in the project folder with `part_of` to the project; `--kind dialogue` marks a sparring log. The title names the agent (e.g. "Claude" or "Codex"). Agent, model and version are written as they are actually documented in the run; otherwise `unknown` with an explanation in `--evidence`. The actor file contains `log` as a wikilink to the log; use it for all `ai_history` entries in the task. A batch log gets a wikilink with the full path, because it lies in a hidden folder; the validator follows it.

## 1b. Model traceability (`ai_history`)

Follow [Ontology – Model traceability for AI work](../../../00-System/Ontology.md#model-traceability-for-ai-work). For new extractions, checks, counterpoints, triage, merges or subject links, add one entry per action to `ai_history` on each affected note. Store the documented model and version from the actual run; otherwise `unknown` with an explanation. State the specific sections or the relations' fields, target ids and changes in `scope`. Keep earlier entries, also when merging. Pure redirection of links must not appear as a new subject extraction or a new assessment. The recording gives no permission to change notes that this workflow otherwise protects. The actor file from step 1 gives agent, model, version, model id, basis and log for each entry.

## 2. Extend the log as you go

```bash
python3 00-System/scripts/traces.py add --log <path-to-log.md> --heading "<Source 2 – …>" --text-file <section.md>
```

Keep the owner's words, the agent's interpretation and decisions apart (Agent instructions point 7). Use tables for checks: statement, before, after and reason. End with check results and the next step. Existing text in the log is not changed.

## 3. Replace text in a note

When something in a note is replaced – a corrected wording, a new source check that supersedes an older one, a new triage, a merge:

1. Save the text being replaced verbatim in a work file in `.local/work/`, with the heading as in the note.
2. Edit the note so it shows only what is current.
3. Run `python3 00-System/scripts/traces.py history --note <note.md> --text-file <work file> --date <YYYY-MM-DD> --actor-file <actor.json>`.

The script refuses if the text still stands in the note, and never touches own and endorsed notes. The first time, the note gets `history:` in its frontmatter. The body gets no link.
Why: the archive is hidden in Obsidian, so a link in the body would be dead.

Merges with `00-System/scripts/merge_notes.py … --actor-file <actor.json>` move their own traces. The move is not a subject assessment; the subject action is recorded as usual in the note's `ai_history`.

## 4. Update the project

If the log is about a project, bring the project note up to date before the session ends, so it is the point to resume from:

```bash
python3 00-System/scripts/projects.py status --title "<Title>" --next-step "<next step>" --where "<where the work stopped>" [--status active|paused]
```

The script sets `next_step`, `paused_at`, `status` and `updated` and rebuilds the navigation and the project overview, so the overview is committed with the project note and not left stale. A project note changed by hand does not get that: run `python3 00-System/scripts/refresh.py` before the commit, as step 5 says. If the project is finished, use `close-project`.

## 5. Finish

Run `python3 00-System/scripts/refresh.py`, which rebuilds the overviews and the navigation the changes affect in one command. Then `python3 00-System/scripts/validate.py --changed` must give 0 errors; it checks that `ai_history` points to a conversation log, also in the archive, and that every `history:` belongs to the note. Commit the log together with the work it describes. Add the files by name, and check right before the commit that only the task's own files are included; the rule is in `AGENTS.md` under "Do not touch the other agent's uncommitted files".

## Improvements

Record gaps and errors, including your own, with `log-improvement`.
