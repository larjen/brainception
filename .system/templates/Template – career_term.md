---
id: career-term-fill-in-stable-id
type: career_term
origin: unknown
ai_history: []
created: YYYY-MM-DD
updated: YYYY-MM-DD
domains:
- career
kind: role
aliases: []
---
# Title

Fill in only known content. The template is not a note until the dates and the stable id are filled in.

A career term is a fixed term that several notes can point to in order to be grouped, not a particular position or deliverable. It lives in the subfolder for its kind under `40-Career/Terms/` (Roles, Seniority-levels, Employment-bases, Industries, Deliverable-types, Impact-areas, Competence-areas, Degrees). `kind`: `role` (function, `holds_role`), `seniority` (`at_seniority`), `employment-basis` (`employment_basis`), `industry` (`in_industry`), `deliverable-type` (`of_deliverable_type`), `impact-area` (`in_impact_area`), `competence-area` (`in_competence_area`) and `degree` (`awarded_degree`). Only `seniority` has `rank` (an integer from 1, most junior, upwards). Only `competence-area` has `topics` with 1–3 subdomains and `domains`, so the bank's topics and the career's competence areas can be brought together. The word in the content language goes in `aliases` where one exists; the title is kept.

For AI work, fill in `ai_history` according to `.system/Ontology.md`, section »Model traceability for AI work«. An empty list is no evidence that a model has reviewed the note.

## Connections

One line per connection that says more than the standard text: `- <relation> <wikilink to the target>: <description>`.
