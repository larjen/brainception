---
id: system-project-folders
type: system
origin: agent
method: generated
created: '2026-12-12'
updated: '2026-12-12'
---
# Project folders

Every project has its own folder: `36-Projects/<Title>/`. The main note is called `<Title>.md` and is the project note; the folder name is the project's title, which is unique in the bank, so there is no short id as in [[Source folders]]. All work with a goal, a next step and an end is a project, including improvements to the bank; `00-System/` and `03-Bank/` hold only what is never finished. The distinction, the test question *Can it be finished?* and the four kinds of project are in [[Ontology]] under "Projects and system work". Changes to these rules are recorded, with the owner's words, in [[System decisions]].

| Location in `36-Projects/<Title>/` | Content | Type |
| --- | --- | --- |
| `<Title>.md` | The project note: the owner's brief verbatim, goal (`goal`), status, next step (`next_step`) and where the work stopped (`paused_at`); for bank projects also phases and decisions | `project` with `kind` |
| Drafts and outlines | Texts in progress with `part_of` to the project | `piece` with status `idea` or `draft` |
| Conversation logs | Sessions about the project and sparring logs with `kind: dialogue`, all with `part_of` | `conversation` |
| `Material/` | Working files that are not notes; only when there is content | – |

Create subfolders only when they have content. Markdown links from a note in the folder to skills and scripts begin with `../../`, because the project folder is two levels below the root, and `close-project` gives them one more `../` when the folder is moved to the archive; wikilinks go by name and work unchanged, and an old link with a path to a moved note is registered in `renamed` in `00-System/types.json`. Inside the folder, `type` states the type; the validator allows only `project`, `piece` and `conversation` and requires exactly one project note with the folder's name. The folder is a workshop, not an archive: the bank grows with the products, not with the workshops.

## Logs have two homes

A conversation log belongs in the project folder when the session is about a project. `write-log` writes it there with `python3 00-System/scripts/traces.py new --category conversation --project "<Title>" …`, which sets `part_of`; a sparring also gets `--kind dialogue`. Other conversations with the owner, and sparring logs without a project, are in `34-Conversations/`; mechanical batches are in `.archive/history/conversations/` (Agent instructions point 7). The journal stays in `34-Conversations/Journal/`. `search.py` reads the whole bank, so search covers both places.

## The life of a project

1. **Creation.** When the owner starts on a text, a sparring or an improvement to the bank, the agent finds an existing project on the same subject or creates a new one. One project per sparring subject: a new session on the same subject adds a log to the project, and the project is closed when the subject is settled. The owner's brief is written in verbatim. The block `create-project` does this with `python3 00-System/scripts/projects.py find` and `create`, which writes the project note according to `00-System/templates/Template – project.md` with a stable id and regenerates the navigation.
2. **Work.** Drafts and logs are written in the folder with `part_of`. At the end of the session, `write-log` updates the project note with `python3 00-System/scripts/projects.py status --title "<Title>" --next-step … --where …`, which sets `next_step`, `paused_at` and `updated` and regenerates the navigation, so the project note is the point to resume from.
   **A new name**, only on the owner's word: `python3 00-System/scripts/projects.py rename --title "<Title>" --new-title "<New title>"` shows the plan and carries it out with `--yes "<the owner's words>" --apply`. When the plan lists notes under `closed_without_owner`, e.g. one of the owner's own notes that gets a link changed, `--apply` also needs `--owner-present`; a rename that fails midway is undone. The folder and the project note get the new name, the `id` is unchanged, the old title stays in `aliases`, links and `part_of` follow, and the old name and path are written in `renamed` in `00-System/types.json`. The block `create-project` describes it.
3. **Closing**, only on the owner's word, with three safeguards before the status becomes `completed` or `abandoned`: *the result moved out of the project* (finished texts move to `33-Writing/` and lose `part_of`; for a bank project the change is written in the rule, skill or script it concerns, and the date and the owner's words go in [[System decisions]]), *the owner's words* (a position in the brief becomes own words or an opinion according to `opinions` before the project is closed; a work order may go with the folder) and *links* (notes that point to the project in `related` or `part_of` are corrected, so the validator does not report broken links). The block `close-project` carries out the safeguards with `python3 00-System/scripts/projects.py close …`, which shows the plan without `--apply` and requires `--brief-settled`, the owner's yes verbatim and the log.
4. **Archiving.** The folder is moved to `99-Archive/Projects/<Title>/`. Links in logs and rules may stay; `empty-trash` counts links to deleted files as resolved via `.archive/deleted.json`.
5. **Deletion.** `empty-trash` proposes archived project folders at the monthly clean-up in the category `plan-and-proposal`, and the assessment requires that the outcome is in the bank. Nothing is deleted without the owner's yes to the concrete list, and files that the owner's own or endorsed notes, the improvement register or subject notes' metadata point to are kept. Everything deleted can be recovered from Git.

## Checks and overview

`python3 00-System/scripts/validate.py` checks the folder's types and the project note, reports an archived folder with a text in status `ready` or `published` as an error, and reports loose project notes directly in `36-Projects/` as a warning. `python3 00-System/scripts/browse_overviews.py` writes [[Project overview]] in `02-Overviews/` with active and paused projects by kind, goal, next step, texts and logs. `python3 00-System/scripts/bank_status.py` counts projects per kind under the layer »does« and reports finished projects that have not been archived. In the graph, projects and conversations are hidden by type and not by path ([[Source folders]]), so drafts with `develops` to statements are still visible.
