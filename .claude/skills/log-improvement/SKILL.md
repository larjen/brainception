---
name: log-improvement
description: Shared block that records gaps and errors, including the agent's own, in 03-Bank/Improvements.md without changing the bank. Used by every skill at the end, and when an agent discovers an error or a rule gap or gets a correction from the owner. Whether a wish or a correction from the owner is a repetition is decided first with recurring-needs.
---

# Log improvement

The block records what went wrong or was heavy, so it can be assessed and proposed to the owner. It never changes other skills, rules or subject notes. No improvement is carried out without the owner's yes ([Workflows](../../../00-System/Workflows.md#improvements-recurring-needs-and-skill-proposals)).
Why: recording is cheap and safe, but the owner decides what changes in the bank.

## Contract

| | |
| --- | --- |
| Kind | block |
| Takes | an observation from another skill or a task: kind, area, consequence, what happened, proposal and the task's log |
| Delivers | a new item or a new occurrence in `03-Bank/Improvements.md`, or »nothing to record« in the task's log |
| Object types | `system` |
| Uses | –; the items are shown to the owner by `improve-bank` and `review-night-run`, the counting rules are in `recurring-needs`, the caller's log is from `write-log` |
| Needs the owner's yes | no for recording; yes for any change an item leads to |
| Runs without the owner | yes (recording only) |

The block uses no other skills. The occurrence points to the log the calling skill already keeps with `write-log`.

## 1. What is recorded

At the end of every task: look back over the work, and record each gap or error with one of these kinds:

| Kind | When |
| --- | --- |
| `rule-gap` | a block or rule allowed something wrong, e.g. an untrue trace |
| `wrong-instruction` | a command or a step does not work as written |
| `missing-tool` | a step required a helper script that the next agent will have to write again |
| `bad-suggestion` | a tool proposed something unsuitable that the agent had to overrule |
| `heavy-step` | a step cost a disproportionate amount of time or many tokens |
| `data-error` | a note or file in the bank is wrong |
| `recurring-need` | the owner asks for the same thing again; the counting rules are in `recurring-needs` |
| `knowledge-gap` | the bank could not answer a question |
| `search-error` | the note existed, but the search did not find it |
| `quality-error` | a statement used as evidence did not hold against the original |
| `bias` | the bank had only one side of an issue |
| `owner-correction` | the owner corrected the agent or disagreed |

Also record the agent's own errors, e.g. a claim in a trace that was not true. Otherwise the register becomes tidy and useless. If there is nothing to record, write »Improvements: nothing to record« in the task's log.

The consequence decides when the item is ready to be shown to the owner in `improve-bank`: `traceability`, `correctness` and `owner-data` after 1 occurrence, `owner-time` and `agent-time` after 2, and `ergonomics` after 3.

## 2. Find before you create

Run `python3 00-System/scripts/improvement_register.py list --area <skill or script>` for each skill or script the gap concerns, and read those items in the register. If it is the same gap, add an occurrence; otherwise create a new item. A new attempt after the same error in the same task is not a new occurrence.

```bash
python3 00-System/scripts/improvement_register.py occurrence --id <id> --date <date> --log "[[<the task's log>]]" --text "<what happened this time>"
python3 00-System/scripts/improvement_register.py new --category <kind> --area <skill or script> --consequence <consequence> \
  --title "<short title>" --what "<what happened>" --proposal "<concrete change>" --date <date> --log "[[<the task's log>]]" \
  [--text "<the first occurrence's text; without it the occurrence only says »Registreret.«>"]
```

A recurring need from the owner must have the owner's words verbatim in the occurrence's text: `--text` on both commands. Each text is written on one line, and both commands check the item before they write, so a refusal means nothing was changed.

## 3. Decisions are the owner's

The block only sets the status `candidate` (on creation). `proposed` is set by `improve-bank` and `review-night-run` when the owner has actually seen the proposal there:

```bash
python3 00-System/scripts/improvement_register.py decision --id <id> --status proposed --date <date>
```

`approved` and `rejected` are written only with the owner's words verbatim (`--quote`), `done` only after approval, with a commit (`--commit`) and with an expectation (`--expectation`): what a later run must show for the fix to work. `works` is written only with a later log in which the affected recipe ran without the gap turning up (`--log`), and with what was actually seen (`--seen`), so the outcome can be held up against the expectation.
Why: "it works" must rest on an observed run, not on the fix having been made.

If the fix is a special rule against how a particular model behaved, and not a fix of a tool or a wrong command, the completion is marked with `--model-rule <model-id>`, so `improve-bank` can revisit the rule when the model changes.
Why: rules written around one model's habits may become needless or harmful with the next model.

A fix of a skill also gets `--keep` with one to three yes/no requirements about what the skill could already do; the rules are in `improve-bank`, step 5. The script and `validate.py` reject anything else. An item that turns up again after `done` or `works` gets a new occurrence. The block does not change its status; `improve-bank` assesses whether the fix did not work, and the item is set back to `candidate` only with `--status reopened` and the owner's words verbatim.
Why: reopening is a decision about the owner's register, so it needs the owner's words.

## 4. Finish

**Without the owner (e.g. the night run):** use only `new` and `occurrence`. Set no status, not even `proposed`, and mention the item in the report under »To the owner«; `check_maintenance.py` accepts only new items and occurrences in the register and reports everything else as a violation.
Why: without the owner, the night may only add to the register, never decide in it.

Write in the task's log and in the final answer which items the task recorded, with number and title. This is information, not a proposal: the block does not set `proposed`, not even when the item has reached its threshold. Items above the threshold (`python3 00-System/scripts/improvement_register.py list --ready`) are gathered for `improve-bank`, which shows the owner at most three at a time. Do not interrupt the task for an item. Commit the register together with the task; the calling task's `validate.py --changed` also covers the register, so the block runs no validation of its own.
Why: one place for proposals keeps the owner from being asked about improvements from every task.
