---
name: tension
description: Create and triage tensions between statements – new candidates, contributions to existing tensions and decisions as rejected or confirmed by agent. Use when link-notes finds a dilemma or a possible contradiction, in source checks and in the maintenance tension queue.
---

# Tension

## Contract

| | |
| --- | --- |
| Kind | block |
| Takes | two statements that pull in different directions, or an existing tension |
| Delivers | a new candidate tension, a contribution under `## New contributions` or a triage with status and reason |
| Object types | `tension` |
| Uses | `link-notes`, `assign-topics`, `write-log`, `log-improvement` |
| Needs the owner's yes | only the owner sets `confirmed` |
| Runs without the owner | yes |

## 1. Create

A real dilemma or a possible contradiction between two statements becomes a new tension in `12-Tensions/`, written by `tension_note.py` as described below (the tool does not read the template `Template – tension.md`, which only shows the form), with `between` (the two sides), `status: candidate` and `kind` according to the test in [Ontology](../../../00-System/Ontology.md): `dilemma`, `disagreement` or `contradiction`. The same topic is not a tension.

Write the note with the tool, never by hand: put the tension in a specification and run `python3 00-System/scripts/tension_note.py spec.json`, first as a dry run and then with `--apply`.
Why: front matter written by hand has broken the YAML, for example on an apostrophe in a statement's name.

```json
{"actor": "actor.json", "date": "YYYY-MM-DD",
 "tensions": [{"title": "…", "kind": "contradiction", "between": ["Statement A", "Statement B"],
               "topics": ["Subdomain"], "text": "…", "why": "…"}]}
```

- `between`: the two sides by note title, exactly two existing statements. Sides from a new source are written first with `statements.py`.
- `kind` by the test. The tool refuses `contradiction` when a side is an opinion or advice, `disagreement` when no side is, and a pair that already has a tension, in either order; then triage that tension or add a contribution instead.
- `topics`: 1–3 subdomains taken from the two sides (`assign-topics`); left out, the tool takes them from the sides in turn. `domains` are derived.
- `text`: the tension's body text, written so it can be read on its own: what is at stake, and who says what. `why`: why the two sides conflict; it becomes the scope of the creation in `ai_history`.
- `actor`: the actor file from `write-log`.

The tool writes `id` (`tension-` and a slug of the title), `origin: agent`, `method: generated`, `status: candidate`, one `ai_history` entry with `action: relations`, and the type line and navigation of the tension and of the notes that show it. It does not change the sides. If a side is the owner's note, the tool says so; show the tension to the owner.

The type line shows the status, e.g. »confirmed by agent«, so the text should not also say that the tension is AI-generated and not the owner's opinion.
Why: the status line already says who confirmed the tension, and repeating it in the text is noise.

If a new statement fits an existing tension, link it to the tension following `link-notes` and add a line under the tension's `## New contributions`. If the statement is written with `statements.py`, the tool adds the line and the tension's `ai_history` entry itself from the relation's reason; write it by hand only for a statement that does not go through the tool. The tension's `between` keeps its two sides.

## 2. Triage

Read both sides in `between` and their sources, not just the titles.

- No real conflict – different purposes, scopes or situations, or one side is the same claim → `status: rejected` with the reason in `## Triage – <date>`. The note is not deleted.
- A real conflict that both sides actually assert → `status: confirmed-by-agent` with a reason and `kind` according to the test.
- Only the owner sets `confirmed`. Never delete a tension. Never judge on titles alone.
- If a side is unchecked, say so in the reason; a rejection then rests on the notes' text, not on the original source.
- **Absence is checked, not assumed:** before the text of a tension, a triage or a contribution says that a source does not mention, cite or discuss something, search the source's whole reading edition for it, with the name, its inflections and likely other spellings, and look at the source note's `mentions`. Write the search words and the extent searched in the reason, e.g. the three words searched for and "the whole reading edition, 12 pages". Narrow the sentence to what was searched for and found: "does not discuss Kotter's steps", not "does not mention Kotter", when the source cites the person about something else. Without a reading edition, or when only part of it has been read, do not write the absence; write what the part read says.
  Why: a claim of absence is a claim about the whole text, and the notes' summaries cannot carry it.
- Write the sides' check depth in the reason, e.g. »sides: context / passage«. The tension has no field of its own; its check depth is that of the weakest side ([Ontology](../../../00-System/Ontology.md), "Reading depth and check depth"), and the topic's navigation (`00-System/scripts/navigation.py`) shows it. A contradiction between two `passage` statements may arise because neither source has been read in context; say so, and confirm it only when the conflict is clear in the passages read.
- If one side is the owner's own note, it is not changed; the tension is shown to the owner.

Move an older triage that the new one replaces to the tension's history file with `write-log`, step 3. Record the triage in `ai_history` (`action: triage`). Then run `python3 00-System/scripts/tidy_history.py checks <note.md> --apply --date <YYYY-MM-DD> --actor <actor.json>` and `python3 00-System/scripts/navigation.py <note.md> --apply`: the triage's reason becomes the tension's body text, and the previous body text is moved to the history file. So write the reason so it can be read on its own: what is at stake, and who says what.
Why: the reader should meet the current assessment first, with earlier text kept in history.

## Improvements

Record gaps and errors, including your own, with `log-improvement`.
