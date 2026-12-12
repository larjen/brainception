---
name: close-project
description: Close a project on the owner's word with the three safeguards – finished pieces to 33-Writing, the owner's positions to opinions and links fixed – and move the folder to 99-Archive/Projects. Use when the owner says a project is finished, abandoned or should be archived.
---

# Close project

When a project is finished, its output is already in the bank; the folder is a workshop that is archived and later deleted ([Project folders](../../../00-System/Project%20folders.md)). Closing happens only on the owner's word, and the three safeguards make sure nothing is lost with the folder.
Why: finished projects should be archived and eventually removed, so the bank holds the results, not the workshop.

## Contract

| | |
| --- | --- |
| Kind | block |
| Takes | the project's title and the owner's words about closing or abandoning it |
| Delivers | finished pieces in `33-Writing/` without `part_of`, fixed links, status `completed` or `abandoned` with a dated section »Closed«, the folder in `99-Archive/Projects/<Title>/` and a log |
| Object types | `project`, `piece`, `conversation` |
| Uses | `opinions`, `write-log`, `log-improvement`; afterwards `empty-trash` |
| Needs the owner's yes | yes, for the closing and for each position that becomes an opinion |
| Runs without the owner | no |

## 1. Show the plan

```bash
python3 00-System/scripts/projects.py close --title "<Title>" --status completed|abandoned
```

Without `--apply` the script changes nothing and shows what the closing will do: which finished pieces (`ready`, `published`) move to `33-Writing/`, which drafts follow the folder into the archive, and which notes outside the folder point to the project with `part_of` and get `related` instead. The script rejects a folder that holds notes of other types than pieces and logs; move them first. Markdown files in `Material/` are working files, not notes, and follow the folder. The plan needs neither the owner's yes, a log nor safeguard 2; they are required only with `--apply`.

## 2. The three safeguards

1. **The result moved out of the project.** The script moves finished pieces. For a bank project, the change must be in the rule, skill or script it concerns before the project is closed, with a Why line and with the date and the owner's words in the `System decisions` register; search for it, and write it if it is missing. For a sparring session, opinions and own words are already in their folders.
2. **The owner's words.** Read the project note's »Owner's words« and brief. If any of it is a position, ask the owner whether it should be recorded with `opinions` before the project is closed; a work order may go with the folder. `--brief-settled` says the question has been asked and answered, and the script does not close without it.
3. **Links.** The script changes `part_of` to `related` on notes outside the folder. Links in logs and rules may stay; `empty-trash` counts links to deleted files as resolved.

## 3. Close

When the owner has said yes to the closing (quote verbatim in `--yes`), create the log with `write-log` so `--log` points to a file that exists, and run:

```text
python3 00-System/scripts/projects.py close --title "<Title>" --status completed|abandoned --yes "<the owner's words>" --log "[[<log>]]" --brief-settled --apply
```

The script checks everything before it moves the first file, so a refusal, for example a finished piece whose file name is already taken in `33-Writing/`, leaves the project as it was. It then sets the status, writes the »Closed« section with the owner's words and the log, moves the folder to `99-Archive/Projects/<Title>/` and rebuilds the navigation on the affected notes. Then run `python3 00-System/scripts/browse_overviews.py`, so `Project overview` is up to date.

## 4. Finish

`python3 00-System/scripts/validate.py --changed` must give 0 errors. Commit the closing together with the log. Answer the owner in one line: what was moved out, and that the folder will be on the list at the next monthly clean-up. Record gaps and errors, including your own, with `log-improvement`; if there is nothing to record, say so in the log.
