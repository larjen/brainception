---
name: opinions
description: Record, confirm, change and find the owner's own statements and own words, marked as the owner's. Use when the owner says what the owner thinks ("I think", "I agree"), answers an opinion proposal, wants to change an opinion or asks what the owner thinks.
---

# Opinions

Follow [Agent instructions](../../../00-System/Agent%20instructions.md) item 2 and [Ontology](../../../00-System/Ontology.md) under "Statements" and "The owner's statements over time". Run `git pull --ff-only` before writing.

The owner is a person in the bank, and the owner's statements follow the same ontology as everyone else's: the content decides the object type, the owner's person note is in `by`, and `endorsement` shows the owner's endorsement. Sources' opinions are `opinion` with the source as sender. The agent's views are proposals in the conversation log. None of them may look like the owner's. If the owner's statement does not fit the classification, tell the owner; the classification must be extended, and the owner's statement must not be forced in.
Why: the owner's views are recorded on the same terms as everyone else's, so they can be compared and challenged like any other statement.

## Contract

| | |
| --- | --- |
| Kind | recipe |
| Takes | the owner's statement in a conversation, or a question about what the owner thinks |
| Delivers | statement note with `origin: own`, `endorsement` and `## Counterpoint`, or an answer with notes |
| Object types | `opinion`, `claim`, `first_principle`, `own_words` |
| Uses | `find-statements`, `counterpoint`, `link-notes`, `assign-topics`, `write-log`, `log-improvement`; called from `find-overlooked-opinions` |
| Needs the owner's yes | always: the owner's words and endorsement, said now or already documented verbatim in a log (`find-overlooked-opinions`, step 3) |
| Runs without the owner | no |

For a systematic review of old conversations for missing positions, use [find-overlooked-opinions](../find-overlooked-opinions/SKILL.md); this skill governs the recording itself.

## 1. Recognise an opinion

An opinion is something the owner says the owner thinks: an assessment, a position or an answer to an opinion proposal in the owner's own words. It is not an opinion when the owner:

- renders or forwards a source ("the author writes that …"),
- asks a question or thinks aloud ("could it be that …?"),
- says yes to an agent proposal without wording it. Then ask: "Will you say it in your own words?", or use the proposal only if the owner explicitly says it is the owner's opinion.
- answers a question briefly in an ongoing sparring. Ask whether it is a position before it is recorded – also as a later wording of an existing opinion. Do not write your own interpretation of what the answer means for the opinion.
  Why: a short answer in a sparring is part of the thinking, not a position, and the agent's reading of it must not become the owner's view.

If you are in doubt, ask before you create anything.

## 2. Does the opinion already exist?

Search with `find-statements` on the opinion's core concepts, synonyms, English terms and the opposite position, and read the hits, especially those with `owned_by_owner: true` (notes with `endorsement`) and `30-Own-words/`.

- **Same opinion:** do not create a new one. Add the new wording under `## Later wordings` with date and log reference.
- **A changed statement:** see step 5.
- **A new statement:** see step 3.

## 3. Create the statement

First classify by the test questions in [Ontology](../../../00-System/Ontology.md), step by step. Most of what the owner says is opinions or advice, but a descriptive statement is a claim or a first principle, also when it is the owner's. The endorsement does not decide the type. If you are in doubt, ask the owner.

File by `00-System/templates/`: `15-Opinions/` for `opinion`, `11-Claims/` for `claim` and `16-First-principles/` for `first_principle`:

- `id` with a prefix by type, `origin: own`, `endorsement: provisional`, `status: unresolved`, `by` to the owner's person note, `topics` with 1–3 subdomains by `assign-topics` and `domains` derived from them, `approval_reference` to the log (e.g. `'[[<log>]], Q1'`).
- `source_check: unchecked`, and for `claim` and `first_principle` also `confidence: unassessed`. The owner's statements rest on `approval_reference` and possibly `quotes` and need no `sources`, unless they build on a source.
- `based_on` only when the owner says what the statement builds on. `answers` to a tension only when the owner takes a stand on exactly that one. Other connections the agent finds are proposals under the skill `link-notes`, step 4, until the owner says yes.
- If the note names a person who has not consented, holds something given in confidence, a third party's matter, something that could hurt a company or someone in it, or something private to the owner, propose `confidential: true` with the fitting `confidential_reasons`; the owner confirms. The reasons are in Ontology.

If the owner's person note does not exist yet, stop and tell the owner; do not create a temporary one.

Body text in this order:

1. First line: **»The owner's own statement.** The wording is the owner's; sections marked as the agent's are not approved by the owner.«
2. `## Verbatim wording` as a quote with the owner's exact words, including spelling mistakes and abbreviations. Never correct the quote.
3. `## Origin`: when and in what context the owner said it, with a link to the log, and what the owner has not elaborated.
4. `## Related in the vault`: the agent's search, marked as the agent's.
5. `## Counterpoint`: the agent's counterpoint with the block `counterpoint` after a broad search with `find-statements`. Connections to the note stand as proposals under `link-notes` until the owner says yes.

Also create an `own_words` note in `30-Own-words/` when the owner delivers a longer text that must be kept verbatim. The statement then quotes it with `quotes`. Own words are never changed. If the text is an exploratory thought or doubt without an endorsed position, it gets `kind: reflection` and does not become an opinion.

Fields of an `own_words` note, following `00-System/templates/Template – own_words.md`:

- `id` with the prefix `own_words-`, `origin: own` and `by` to the owner's person note;
- `approval_reference`: a text with a wikilink to the log and the place in it, as on the statement. `validate.py` rejects own words without it;
- `topics` with 1–3 subdomains by `assign-topics` and `domains` derived from them;
- `kind: reflection` only for a thought without an endorsed position; otherwise no `kind`.

## 4. Confirm

Set `endorsement: confirmed` only when the owner says the statement is confirmed. Write it in `## Origin` with a date, and quote the owner's words in the log. The `Counterpoint` section is not approved by the statement being confirmed. Write whether the owner has taken a stand on it.

## 5. Change

When the owner says something that differs from an existing statement:

1. If it is unclear, ask whether the owner has changed their mind or whether it is a nuance.
2. For a change: create a new note with `supersedes` to the old one and `## What changed` with a date and the owner's reason, if the owner has given one.
3. Set the old one to `endorsement: changed`. Its verbatim wording and `Counterpoint` section are kept unchanged.
4. For a nuance: add it under `## Later wordings` in the existing note.

## 6. Answer "what do I think about …?"

- Answer from notes with `endorsement` and `30-Own-words/`: the owner's verbatim wording, endorsement and date. Use the current statement, and mention the history if it has changed.
- Keep clearly apart: what the owner has said, what sources say (claims) and what the agent assesses.
- If the owner has no opinion on the topic, say "I found no statement from you about [topic] in your opinions, claims and own words" (in the content language). Do not guess, and do not infer an opinion from which sources the owner has saved.

## 7. Opinion proposals

The agent may propose opinions as questions, e.g. after an ingestion or source check, but at most three at a time and always in the log. A proposal is never an opinion until the owner has answered in their own words.

## 8. Finish

1. `python3 00-System/scripts/validate.py --changed` with 0 errors. If it reports `overview_warnings`, run `python3 00-System/scripts/refresh.py`, which rebuilds the overviews and the affected navigation in one command.
2. Log with the skill `write-log` as a conversation log: the owner's words verbatim, what was created or changed, and the agent's interpretation, each separately.
3. Commit in a bounded step with a message in the content language. Push only when the owner asks for it. Never publish or share an opinion outside the vault and the private repo.

## Improvements

Record gaps and errors, including your own, with `log-improvement`.
