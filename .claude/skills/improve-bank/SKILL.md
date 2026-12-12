---
name: improve-bank
description: Assess the improvement register and the bank's machine signals, and show the owner at most three recommendations for rules, skills and scripts with evidence, change and cost. Use when the owner asks what should be improved, wants to go through the register or wants to know whether improvements work. Carries out nothing without the owner's yes. For gaps in the bank's content, use maintain.
---

# Improve the bank

The recipe turns the register and the signals into a few concrete decisions for the owner. It proposes but does not change. The bank is not improved automatically; every change needs the owner's yes ([Workflows](../../../00-System/Workflows.md#improvements-recurring-needs-and-skill-proposals)). Follow [Agent instructions](../../../00-System/Agent%20instructions.md) and [Workflows](../../../00-System/Workflows.md).

## Contract

| | |
| --- | --- |
| Kind | recipe |
| Takes | the register `03-Bank/Improvements.md` and the machine signals from `00-System/scripts/improvement_review.py` |
| Delivers | at most three recommendations with evidence, concrete change and cost; on a model change also at most three special rules that could be removed as a trial; the items set to `proposed`; a log |
| Object types | `system` |
| Uses | `log-improvement`, `recurring-needs`, `write-log`; the night's rules are in `maintain` |
| Needs the owner's yes | yes, for any change beyond registration |
| Runs without the owner | assessment only, never carrying out |

## 1. Gather the basis

Before writing: `git status --short` and `git pull --ff-only`. Do not touch other agents' uncommitted files; if the register is uncommitted by another agent, assess, but wait with setting status, and mention it to the owner.

Run the validator and then the script. The validator takes about a minute, and so does the script:

```bash
python3 00-System/scripts/local_env.py --run validate -- 00-System/scripts/validate.py > <scratch>/validation.json
python3 00-System/scripts/improvement_review.py --validation <scratch>/validation.json --save --model <model-id>
```

`--model` is your own model id from the actor file (`write-log`). It is stored with the measurement, so the next run can see whether the model has changed. If the id is unknown, leave out the flag; model changes are then not examined.

`--save` stores today's warning counts in `03-Bank/curation/improvement-signals.json`, so the next run can see what is growing. It is the only file the script writes. `--json` gives the full result; `--days` changes how long a provisional status may stand (default 14).

The script shows:

| Section | What it means |
| --- | --- |
| Register | occurrences after a carried-out fix (relapse or new gap), candidates above the threshold, proposals awaiting the owner, approved items not carried out, carried-out items without assessment, and gaps that have reappeared after `works` |
| Topic proposals | how often the agent's choice with `classify_notes.py --apply` differs from the script's proposal; computed with the current search words |
| Validator | warning groups that have grown since the last measurement, and citation gaps per source |
| Old statuses | notes not touched for a long time that still stand as `unprocessed`, `unresolved`, `candidate` or with `read_depth: unknown` |
| Sparring (`dialogue` in `--json`) | statements used as evidence in sparring logs (`kind: dialogue` or »dialogue« in the title) but not checked |
| Model change | whether the model differs from the one at the last stored measurement, and if so the carried-out items marked as a model rule for another model, and older items by kind |

## 2. Read before you assess

Numbers are signals, not conclusions. For each candidate for a recommendation, read:

- the item's occurrences and the logs they link to,
- the skill or script the item concerns, through the canonical path in `.claude/skills/` or `00-System/scripts/`,
- for signals: a few of the examples. A high share of overruled topic proposals may be caused by one search word that is too broad; read the concrete notes before you say which.

If a signal is a gap that is not in the register, record it with `log-improvement` first, so the recommendation can link to an item. A repeated wish from the owner is decided with `recurring-needs`.

## 3. Choose at most three

Prioritise in this order:

1. Items with occurrences after the fix was carried out (»Occurrence after done« in the script's result) and gaps that have reappeared after `works`. These come before everything else.
   Why: otherwise a fix that did not work stands as solved.
2. Candidates above the threshold with the consequence `traceability`, `correctness` or `owner-data`.
3. Signals that grow or hit many notes.
4. Other candidates above the threshold.

Do not repeat a proposal that is already awaiting the owner, unless new occurrences have arrived; in that case mention only what is new. Approved items that have not been carried out are mentioned with one line as "waiting to be carried out".

For each item with occurrences after the fix: read the fix (the commit) and the new occurrences, and say which of the three it is:

- **The fix did not work:** the same gap, in the same place. Show the owner, and propose reopening. Only on the owner's word: `python3 00-System/scripts/improvement_register.py decision --id <id> --status reopened --date <date> --quote "…"`. The item (`reopened`) becomes `candidate` again with its history kept and needs a new approval before it is fixed.
- **A new gap under the same heading:** record it as a new item with `log-improvement`, and write on the old one `--status assessed --seen "new gap, see <new id>"`.
- **Not a relapse:** the occurrence is a follow-up or a piece of information. Write `--status assessed --seen "<what it was>"`.

`assessed` changes no status and does not need the owner; it removes the item from the group until a new occurrence arrives. Write it only once the assessment has been shown to the owner. Without the owner, the assessment is written only in the log.

Carried-out items without assessment: check whether the affected recipe has run since the commit without a new occurrence. If it has, propose `works` with that log as evidence. If it has not run, leave the item. If the item has an expectation (»Expected: …« on the line of the fix, shown as `expected` in the script's result), hold the log up against exactly that, and propose `works` only when the log shows what the expectation says. If the log shows the opposite, it is a new occurrence. Never set `works` without a concrete later log and a sentence about what was seen (`--seen`).

## 3a. On a model change

If the script shows a model change, look for special rules that were written against the previous model's behaviour and may no longer help. Rules developed with one model can work worse on a new one than no rule at all.

1. First take the items under »marked as model rule«. They were marked when the fix was carried out.
2. Then take the older items by kind. The list is a rough filter: read the item and the rule in the skill before you form a view. A rule is a candidate only when it corrects how a model behaved (for example forgot a step, guessed, wrote too much). Fixes to a tool, a wrong command or a data error are not model rules.
3. Show the owner at most three rules that could be removed as a trial, next to the three recommendations: the rule verbatim, the item it came from, why it may be superfluous now, and what must be seen in a later run if it is removed. Write that it is the agent's judgement.
4. Remove nothing without the owner's yes. On yes: record a new item with `log-improvement` that refers to the old one, remove the rule as an ordinary bounded task, and write the expectation on the fix. If the old gap reappears, the old item gets a new occurrence, and the rule is put back.

Without the owner, the candidates are written only in the log.

## 4. Show the owner

Each recommendation has four parts:

- **What:** one sentence about the gap with the item's number and a link to the occurrences.
- **Evidence:** the number of occurrences or the signal's figure, and a concrete example.
- **Change:** the concrete fix – which skill, script or note, and what it should say.
- **Cost:** roughly how big the work is, and what it could break.

End with one question: which of the recommendations the owner wants carried out. Write the agent's assessment as the agent's. If the assessment shows nothing worth proposing, say so; that is also a result.

Set each **candidate** shown to `proposed`:

```bash
python3 00-System/scripts/improvement_register.py decision --id <id> --status proposed --date <date>
```

Only a `candidate` gets it; the script refuses it on any other status. An item shown because of occurrences after its fix (`done` or `works`) keeps its status and gets `reopened` or `assessed` as in step 3. An approved item that waits to be carried out is left as it is.
Why: setting `proposed` on an approved item would hide the owner's approval.

## 5. The owner's answer

- **Yes:** write the owner's words verbatim with `--status approved --quote "…"`. Quotation marks in the owner's words are kept; a line break becomes a space. Then carry out the change as an ordinary, bounded task with the fitting skill. Once it is committed, set `--status done --commit <hash> --expectation "…"`. The expectation says what a later run must show for the fix to work, so concretely that another agent can decide it from a log, for example »the night check reports no breach when the night has recorded a new occurrence«. If the fix is a special rule against how a particular model behaved, add `--model-rule <model-id>` with that model's id.
  Why: without a stated expectation, nobody can later tell from a log whether the fix worked.

  **Skill changes**: a broad rule written to fix a new error can break something the skill could already do.
  - Before the change, write one to three yes/no requirements about what the skill already does right near what you change, for example »does the block still reject a quote that is not in the original?«. Read the skill again after the change, and answer the requirements; if an answer is no, fix the change before it is committed.
  - Pass the requirements with the fix: `--keep "requirement 1; requirement 2"`. `improvement_register.py` and `validate.py` require the line »Must not break« for fixes from the rule start (`rule_start.improvement_keep` in `00-System/types.json`) on items whose area is a skill.
  - One skill at a time: each skill change gets its own commit and its own trial. Several approved items on the same skill may be combined; items across skills are not carried out in one wave. If one item hits several skills, say so in the commit message.
  - `works` is set only when the later log both shows the expectation and answers yes to the requirements; write both in `--seen`.
- **No:** write `--status rejected --quote "…"`.
- **Not now:** leave the item as `proposed`.

`improvement_register.py` and `validate.py` reject `approved` without a quote, `done` without approval, commit, expectation and, for skill changes, »must not break«, and `works` without a later log and what was seen. The requirement for expectation and outcome applies to decisions from the rule start (`rule_start.improvement_expectation` in `00-System/types.json`); older lines stay untouched.

## 6. Without the owner

When the recipe runs without the owner, for example in the night run, it may run steps 1–3, write the assessment in its log and record new gaps with `log-improvement`. It runs the script in step 1 **without `--save`**: the signal file is in `03-Bank/`, where the night may only change the files `maintain` names, and the night check reports anything else as a breach. The trend is then measured from the last run with the owner. It may not set `approved`, `rejected`, `done` or `works`, and may not change skills, scripts or subject notes. Nor does it set `proposed` before the owner has actually seen the proposal.

## 7. Log and wrap up

Write a short log with `write-log`: which signals were seen, which recommendations were shown, and the owner's answer with verbatim quotes. Run `python3 00-System/scripts/validate.py --changed`, and commit the register, the signal file and the log together. When step 1 saved the signal file, this is a full check that takes about a minute: every file under `03-Bank/curation/` counts as governing, so `--changed` checks the whole bank. Let it run; do not leave the signal file out of the commit to avoid it.

## Improvements

Record gaps and errors, including your own, with `log-improvement`, for example signals that turned out to be noise, a script that measured wrongly, or a recommendation the owner found useless.
