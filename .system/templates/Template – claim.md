---
id: claim-fill-in-stable-id
type: claim
origin: unknown
ai_history: []
created: YYYY-MM-DD
updated: YYYY-MM-DD
topics: []
domains: []
kind: assertion
status: unresolved
sources: []
source_check: unchecked
check_depth: none
confidence: unassessed
---
# Title

Fill in only known content. The template is not a note until the dates and the stable id are filled in.

`kind` is `assertion`, `finding` or `prediction`. The test questions are in `.system/Ontology.md`. Explanations are `first_principle`, and assessments are `opinion`.

## Scope

Population, conditions, period and outcome.

## Source check

Moved to the note's history file with `tidy_history.py checks` once the note is written; the result is shown in the type line.

Date, source and exact location; rendering and strength of evidence separately.

`check_depth`: `context` (the location is checked, and the source has been read at least as main text), `passage` (only the location is checked), `summary` (only against a summary or source description) or `none`. `context` and `passage` require a bound quote or source location here. With several sources: say which source the highest check depth applies to.

For AI work, fill in `ai_history` according to `.system/Ontology.md`, section »Model traceability for AI work«. An empty list is no evidence that a model has reviewed the note.
