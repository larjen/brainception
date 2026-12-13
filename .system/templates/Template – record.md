---
id: record-fill-in-stable-id
type: record
origin: unknown
ai_history: []
created: YYYY-MM-DD
updated: YYYY-MM-DD
domains:
- career
kind: terms
mentions: []
sources: []
at_date: YYYY-MM-DD
date_start: ''
date_end: ''
---
# Title

Fill in only known content. The template is not a note until the dates and the stable id are filled in.

A record is a fact about the owner's working life, kept as documentation (`40-Career/Records`): `kind: terms` for a contract, salary and role description, `kind: test` for a test result. A reflection or an opinion belongs in the owner's own notes; the contract itself is a source with kind `agreement` in `sources`. `at_date` for what happened on one day; `date_start` and `date_end` for a span. The position the record is about goes in `mentions`. A record gets `confidential: true` with `confidential_reasons` when one of the reasons applies: terms are usually `given-in-confidence`, a test result `private`.

For AI work, fill in `ai_history` according to `.system/Ontology.md`, section »Model traceability for AI work«. An empty list is no evidence that a model has reviewed the note.

## Connections

One line per connection that says more than the standard text: `- <relation> <wikilink to the target>: <description>`.
