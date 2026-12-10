---
id: system-career-text
type: system
origin: agent
method: generated
created: '2026-12-10'
updated: '2026-12-10'
---
# Career text

These are the rules for the text on the career notes in `40-Career/`: `description`, `body_text`, edge descriptions and their anonymised versions. They are written for the bank's role "the owner". Field forms and validation belong to [[Ontology]]; this note governs how the text reads. Changes to these rules are recorded, with the owner's words, in [[System decisions]].

The voice is plain, neutral and observant: a record of what was done, written by someone who is not the subject. Down to earth and modest without playing modest.

## 1. Say what was done

- Write concretely about actions, responsibility and scope with familiar verbs: led, built, managed, planned, introduced, advised, reduced.
- Prefer the mechanism and the documented result to adjectives.
- A broader topic may open with a short factual overview that ties the experience together; no general introductions and no claims about personal philosophy.
- Past tense for finished work and closed positions; present tense only for ongoing work and lasting definitions.
- Direct and plain in register by default; the owner can choose another register in Voice. Short text must still read naturally; not everything is shrunk to telegram style.

## 2. No bragging and no self-pity

- Remove inflating words (key, critical, significant, robust, seamless, comprehensive, visionary, groundbreaking, integral, consistently; strategic, when it adds nothing) and effects nobody has measured (»enhancing the value proposition«, »driving innovation«).
- Keep numbers and names that can be verified. Never invent percentages, headcounts, budgets, titles or periods; if the sources disagree, mark the disagreement instead of choosing the most impressive number.
- Remove closing clauses that imply an unsupported effect (»…, ensuring alignment«).
- Personal values are not turned into results; documented experience is allowed to show them. A recommendation remains the sender's opinion and is attributed to the sender.
- **An achievement** is something that existed or had changed afterwards: a merged company, a launched product, a procedure in use, a hired team. Write it as action, object and verifiable scale. A duty is not an achievement; »was responsible for the budget« belongs in the opening paragraph. Never write »major«, »main« or »notable«; the selection carries that.
- **No self-pity.** The text asks for neither sympathy nor admiration. Not »sole«, »only«, »single-handed«, »alone«; name the role that was held or what was covered. Not »despite«, »had to«, »under pressure«, »with limited resources«; if a condition is the point, write it as a requirement of the task. A neutral fact about the conditions of the work stays: »fixed-term contract«, »as a volunteer«, »alongside studies«. Read every sentence as a recruiter who does not know the story.

## 3. Do not name the owner in the text

- Write in subjectless CV style: »Planned the weekly schedule for…«, not the owner's name, not »I«, and no pronoun for the owner.
- A subjectless sentence opens on a word that can only be read as a verb. »Combined investigation of…« reads as a noun; give each activity its own verb.
- Name the activities, not how they were mixed: »combined«, »balanced« and »bridged« say that two things were done together and leave out what.
- Applies to work and expertise text: positions, deliverables, results, competences and fields. `name`, link titles and attributed notes such as people, recommendations and reflections are exempt where the name serves a purpose. First person is reserved for a reflection that is explicitly personal. Recommendations' quotation and attribution are kept.

## 4. Be precise about the contribution

- Distinguish between leading people, running a project, owning a product and having profit-and-loss responsibility. »Manager« alone proves none of these.
- Profit-and-loss responsibility alone is not proof of having run a business. Say plainly what the responsibility covered and whom the role reported to.
- Keep paid and voluntary leadership apart; voluntary work must read as voluntary work, also outside the position note.
- A duty is not a result. A competence that rests only on a course must say that it is studied, not practised (the career timeline's »studied only«).
- Do not invent a causal link between activities or results to make the text flow.

## 5. Each field has its job

- **`description`:** one line of plain text without Markdown, around 200 characters, one complete sentence with a full stop, that stands alone in a list or a search result and states the subject's main responsibility, purpose or scope. For a field: the field and what ties it together, not the title repeated. Never the beginning of the body text cut off.
- **`body_text`:** unfolds the description with context and evidence: scope, approach, examples, limitations and documented outcomes. The two fields are read together: the body text continues from the description and does not start over. The first sentence does not repeat the description's verb and object, and no sequence of five words appears in both. Always explanatory prose first, never only bullet points; short paragraphs with one point each; bullet lists for separate examples, responsibilities and achievements; only as much structure as the material needs; headings only in long text. Keep useful detail (subcomponents, mechanisms, limits, numbers); remove loose content such as embedded files, test lines and truncated sentences.
- **A position's body text** must be able to stand alone; the reader may never see the deliverables and results behind it, so do not refer to them. Opening paragraph of two or three sentences: what the unit or product was, what the responsibility covered (people, budget, product, customers), how the work was organised; no achievements here. Then the achievements as bullet points: three to six for a position of a year or more, one to three for a short contract, prose alone when the evidence is one piece of work; never pad. Each point begins with a verb in the past tense, holds one achievement, at most around 25 words, the same form as the others. Order by the weight of the work: people and business first, then delivery, then tools; not by date.
- **Edge description** (lines under `## Connections`): explain the concrete connection when it adds something; do not repeat »X has the role Y«, and do not copy the target's description.
- **Avoid repetition across fields:** no duration that the dates already show; the employer's name out of result and deliverable names when the position gives the context; customer, product and project names stay when they identify the work.

## 6. How to write a position

1. **Read the evidence:** the position's own text, each deliverable with `delivered_in`, each result with `achieved_in`, the competences with `demonstrated_in` in them and the roles in `holds_role`. Recommendations are only context; they never become facts.
2. **Choose:** the work that took the most time; drop a candidate that covers the same work as another; keep what the reader would otherwise not know happened.
3. **Trace:** every point comes from a named note. A fact that no note holds is left out and noted as a question for the owner.
4. **Write the description last**, when the body text shows the main point.
5. **Check the public version:** if the position has `description_anonymized` or `body_text_anonymized`, both versions are rewritten together.

## 7. Consistency

- Career text keeps the language it was written in (`locale`) and is not translated. Short dashes (–) in names and text. Link text identical to the note it points to. Spelling, dates and numbers the same throughout; if the sources disagree, the verified wording in the notes applies.
- Do not write for a particular employer or a particular job posting; the career branch is a lasting archive.
- Public alternatives are in `description_anonymized` and `body_text_anonymized`; the original stays in the note. A customer known only through a confidential project is described by its kind in the public version (»a regional museum«); the name stays in the original field. A note with one public version must have one for each text field.

## Check before you finish

1. No inflated wording and no unsupported effect.
2. Work and expertise text is subjectless: neither the owner's name, »I« nor a pronoun for the owner, and every subjectless sentence opens on an unambiguous verb and names the activities, not the mix.
3. Every fact, every number and every name can be traced to a note or a verifiable source.
4. The description stands alone, is one complete sentence with a full stop and shares no sequence of five words with the body text.
5. The body text adds context and evidence, opens with prose, has points of the same form, and every point can be traced to a note.
6. No dense blocks, detached chains of sentences or forced narrative connections.
7. A note with a public version has one for each text field, and both are rewritten together.
8. Nothing reads as a plea for sympathy: no word for working alone, nothing about hardship or lack.
9. The validator passes.
