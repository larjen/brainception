---
name: create-project
description: Find or create the project when the owner starts on a piece, a sparring session, an improvement of the bank or a trial – one folder in 36-Projects with goal, next step and the owner's brief verbatim. Use at "I want to write about …", "let's spar about …" and before the first project log.
---

# Create project

All work with a goal, a next step and an end is a project in its own folder ([Project folders](../../../00-System/Project%20folders.md)). The block makes sure the work starts in the folder, so drafts and logs are not scattered. One project per topic: a new session on the same topic adds a log to the existing project.

## Contract

| | |
| --- | --- |
| Kind | block |
| Takes | the topic, the owner's verbatim brief, kind (`text`, `dialogue`, `bank`, `experiment`) and date |
| Delivers | the existing project on the topic, or a new folder `36-Projects/<Title>/<Title>.md` with a stable id, `kind`, `goal`, `next_step`, `paused_at`, domains and navigation |
| Object types | `project` |
| Uses | `assign-topics`, `write-log`, `log-improvement`; positions go to `opinions`, a queue of files to `queue-source` |
| Needs the owner's yes | no, when the owner has said that a piece, sparring session or improvement is starting; yes to `goal` if the agent words it |
| Runs without the owner | no |

## 1. Find an existing project

```bash
python3 00-System/scripts/projects.py find --words "<word stem>" [--words "<synonym>"]
```

Search with word stems and synonyms for the topic. The words are alternatives: a project is shown when it holds at least one of them, and `matched` says which. The response shows active, paused and archived projects with goal and next step. If there is an active or paused project on the topic, use it: write the log there with `write-log` and update it with step 4. An archived project is reopened only if the owner asks for it; otherwise the new work is a new project that points to the old one with `related`.

**The project gets a new name.** When the owner asks for an existing project to be renamed, for example because the aim has become sharper, do not create a new project and do not move the folder by hand. Show the plan, and carry it out only on the owner's word:

```bash
python3 00-System/scripts/projects.py rename --title "<Title>" --new-title "<New title>"
python3 00-System/scripts/projects.py rename --title "<Title>" --new-title "<New title>" --yes "<the owner's words, verbatim>" [--owner-present] --apply
```

The plan lists the notes whose links change (`relinked_outside_folder`), which of them are the owner's own or endorsed notes (`owners_notes_with_changed_link`) and which are closed without the owner at all (`closed_without_owner`: the owner's notes, `00-System/`, `03-Bank/`, templates, the career branch); there only the link to the project changes, never the owner's wording. When `closed_without_owner` is not empty, show the owner those notes by name before asking, and give `--owner-present` only when the owner's yes was given after seeing them; without it `--apply` refuses, and the rename is never run without the owner. Every step is checked before the first file changes, and if a step still fails, the tool puts back what it wrote and moves the folder back, and says the rename was undone; check `git status` and try again when the cause is removed, never finish the rename by hand. The tool moves the folder and the project note, keeps the `id`, keeps the old title in `aliases`, adds a dated section with the old name and the owner's words, redirects links and `part_of`, and writes the old name and path in `renamed` in `00-System/types.json`, so links in the hidden archive still resolve. It does not touch goal, next step or the owner's brief: if the rename comes with a new aim, add the owner's new words under their own dated »Owner's words« heading and set the new goal afterwards, and keep the earlier goal in the note. An archived project is not renamed. The registry has changed, so the next `validate.py --changed` is a full run; commit the registry with the rename.
Why: a rename by hand has to remember the folder, the note, `part_of`, the links and the registry, and one forgotten step leaves broken links.

## 2. Decide kind and goal

| `kind` | What | Output |
| --- | --- | --- |
| `text` | An article or a post | A piece in `33-Writing/` |
| `dialogue` | A topic or a dilemma the owner thinks through with the bank, interview rounds included | Opinions, own words and a log |
| `bank` | An improvement of the bank, a plan or a set of sources to be fetched and ingested in batches | Changes to rules, skills and scripts; sources in the bank |
| `experiment` | A bounded trial | A report or a decision |

If a `bank` project changes rules that existing notes must meet, the project note gets the section `## Cost and ongoing curation`. It says how many notes are affected, what it costs to bring them up to the standard, and which standard is registered in `03-Bank/curation/standards.json`. The default choice is ongoing curation, and a wave requires the owner's separate choice ([Workflows](../../../00-System/Workflows.md#ongoing-curation-and-fix-on-use)).
Why: a new rule has a price for the existing notes, and the owner should see it before choosing how to pay it.

The goal (`goal`) says what is finished. If the owner has said it, use the owner's words; if the agent words it, show it to the owner in one line before the folder is created. The next step (`next_step`) is the first concrete action. A queue of files or links is not a project; it goes in `01-Inbox/Queue/` with `queue-source`, and a project can point to queue entries it is waiting for.

## 3. Create the folder

```bash
python3 00-System/scripts/projects.py create --title "<Title>" --kind <kind> --domain <key> [--domain <key>] \
  --goal "<goal>" [--goal-by-owner] --next-step "<next_step>" [--where "<paused_at>"] --owner-words "<the owner's words, verbatim>" [--date <YYYY-MM-DD>]
```

The title is unique in the bank and becomes the folder's name; the script rejects a title another note already has. The owner's brief is written verbatim under »Owner's words«; it is a work order, not own words or an opinion, until `opinions` has recorded it. The domains follow the topic; subdomains in `topics` are set with `assign-topics` when the project is about a subject topic. `--goal-by-owner` says the goal is the owner's own words; without it the goal is marked as the agent's text. The script writes the project note following `00-System/templates/Template – project.md` and rebuilds the navigation and the project overview.

## 4. Start the work in the folder

The first log is written in the folder with `write-log` (`traces.py new --category conversation --project "<Title>"`, for sparring with `--kind dialogue`). Drafts (`piece` with status `idea` or `draft`) get `part_of` pointing to the project. At the end of the session, update the project:

```bash
python3 00-System/scripts/projects.py status --title "<Title>" --next-step "<next step>" --where "<where the work stopped>" [--status active|paused]
```

## 5. Finish

Commit the folder together with the first log. Answer the owner in one line with the project's name and next step. Record gaps and errors, including your own, with `log-improvement`; if there is nothing to record, say so in the log.
