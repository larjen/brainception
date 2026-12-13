---
id: opinion-fill-in-stable-id
type: opinion
kind: opinion
origin: unknown
ai_history: []
created: YYYY-MM-DD
updated: YYYY-MM-DD
topics: []
domains: []
status: unresolved
by: []
sources: []
source_check: unchecked
check_depth: none
---
# Title

Fill in only known content. The template is not a note until the dates and the stable id are filled in.

`kind: advice` when the statement can be written as »if you want to achieve X, do Y«, where Y is a particular action. Otherwise `kind: opinion`. No `confidence`; a factual premise is its own note with `based_on`.

## Verbatim or faithful rendering

A quote or a clearly marked paraphrase with page, section or timecode. With several senders: they must really say the same thing.

## Source check

Moved to the note's history file with `tidy_history.py checks` once the note is written; the result is shown in the type line.

Date, source and exact location.

`check_depth`: `context`, `passage`, `summary` or `none` according to `.system/Ontology.md`, »Reading depth and check depth«. `context` and `passage` require a bound quote or source location here.

The owner's own statements: remove `check_depth` and add `endorsement: provisional`, `approval_reference` and the section `## Counterpoint` with counterarguments, costs and sources, clearly marked as the agent's. See the skill `opinions`.

For AI work, fill in `ai_history` according to `.system/Ontology.md`, section »Model traceability for AI work«. An empty list is no evidence that a model has reviewed the note.
