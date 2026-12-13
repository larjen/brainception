---
name: recurring-needs
description: Decide whether a wish, a question or a process correction from the owner is a repetition, and record it as a candidate for a new or improved skill. Use at the second independent occurrence of the same practical need, at repeated process corrections, or when the owner asks about recurring needs and possible skills. The item itself is written with log-improvement.
---

# Recurring needs

The block decides what counts as a repetition. The registration itself, the statuses and the owner's decisions follow `log-improvement` and the register [Improvements](../../../00-Settings/Improvements.md) with the kind `recurring-need`. Ongoing registration is authorised; do not ask again.

## Contract

| | |
| --- | --- |
| Kind | block |
| Takes | the owner's repeated wishes and process corrections |
| Delivers | occurrences and items of the kind `recurring-need` with evidence and assessment |
| Object types | `system` |
| Uses | `log-improvement`, `write-log` |
| Needs the owner's yes | before a skill is created or changed |
| Runs without the owner | no |

## 1. Spot a need

Do the current task first. Then check whether the same desired result or the same process correction has occurred before: read the register (`python3 .system/scripts/improvement_register.py list`), and search `34-Conversations/` and the project folders in a targeted way with words and synonyms for the need. Read the context of a hit before counting. Do not go through the whole history after every question.

- Normally register only at **two independent requests**. Two different sources for which the owner asks for the same kind of lookup can count. The owner can explicitly ask for registration after one occurrence.
- A retry after an agent error, a quoted old question, a clarification or an agent summary is not a new occurrence. The same topic with different goals is not the same need.
- Use only human messages or saved quotes actually read as evidence. Do not guess about earlier conversations. In a historical review, state the exact scope read and any remainder.

## 2. Record

Reuse the same item for new occurrences, and add them with `log-improvement`; the occurrence has the owner's words verbatim and a log reference. If the evidence exists only in the active conversation, save the quote and the context in the task's log with `write-log`. The count is the number of documented independent occurrences, not an estimate.

## 3. Assess

Read the relevant skills via their canonical paths in `.claude/skills/`, and write one of these assessments in the item's proposal:

- **Use existing skill:** it already covers the need; the problem is that it was not chosen.
- **Propose improvement:** the responsibility fits an existing skill, but the entry point, steps or result are unclear.
- **Propose new skill:** a bounded, reusable procedure with several steps and a clear result lacks a natural owner.
- **No skill change:** a single rule, an ordinary question or too little stable shared work. Explain briefly why.

Repetition is a signal, not in itself reason enough for a new skill. Repeated subject questions may call for better search or a topic overview.

## 4. Finish

Do not interrupt the task to ask about the candidate; mention a new proposal briefly at the end following `log-improvement`, step 4. If the owner asks about recurring needs, show open items and decisions with evidence. The block is not a background process: it does not promise access to unsaved conversations, monitoring or reminders. Do not create scripts, templates or subject notes just to count repetitions.
