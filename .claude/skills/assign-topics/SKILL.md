---
name: assign-topics
description: Give subject notes domains and topics following the theme structure – 1–3 subdomains in topics, the most important first, with domains derived – and run the classification queue. Use when a new source, a new statement or a tension needs topics, and before an ingestion or batch is finished.
---

# Assign topics

## Contract

| | |
| --- | --- |
| Kind | block |
| Takes | subject notes without topics or with outdated topics |
| Delivers | `topics` with 1–3 subdomains and derived `domains`, recorded in `ai_history` |
| Object types | `source`, `claim`, `first_principle`, `opinion`, `tension`, `own_words`; reads `topic` |
| Uses | `write-log`, `log-improvement`; called from `ingest-source`, the career rule is in `extract-statements` |
| Needs the owner's yes | no for topics; yes for a new domain or subdomain |
| Runs without the owner | yes, except the owner's notes (`own_words`, `origin: own`, `endorsement`), which wait for the owner |

**Career sources** are not classified against subdomains (the rule is in `extract-statements`); `classify_notes.py --queue` does not show them.

## 1. Choose topics

`topics` is 1–3 subdomains from [Theme structure](../../../00-System/Theme%20structure.md), the most important first; `domains` follows from them. Decide from the note's text, not just the title. A shared topic gives a topic, not a link between notes.

## 1b. A missing domain or subdomain

When no subdomain fits, or the bank has no domain yet (a new bank), propose one to the owner: the domain's key, title and one-sentence definition, and each subdomain's title, one-sentence definition and search words in the content language and in English. Create it only on the owner's yes, with the owner's words:

```bash
python3 00-System/scripts/add_domain.py --key <key> --title "<Domain>" --definition "<one sentence>" \
    --subdomain "<Title>|<one sentence>|<search word>, <search word>" --yes "<the owner's words>"            # the plan
python3 00-System/scripts/add_domain.py … --apply
python3 00-System/scripts/add_domain.py --key <existing key> --subdomain "<Title>|<one sentence>|<search words>" --yes "…" --apply
```

The tool writes the key in the type registry, the line on the domains page, the domain note and the subdomain notes, and rebuilds the topic overview and the navigation. Do not create a domain by hand. `without_domain` in the result lists notes written before the first domain existed, typically the setup log; give each the domain it belongs to, a log with `python3 00-System/scripts/traces.py domain --log <log.md> --domain <key> --date <YYYY-MM-DD>`, and for a log about the bank itself the domain closest to the owner's purpose, after asking the owner.
Why: only the owner approves domains, and the four places that hold a domain must agree, or sources and statements are refused.

## 2. The queue

`python3 00-System/scripts/classify_notes.py --queue` shows unclassified notes with suggestions. The suggestions are based only on keywords and are an aid; the agent decides each note. Write the decisions as JSON `{path: [subdomain, ...]}` and apply them with:

```bash
python3 00-System/scripts/classify_notes.py --apply <decisions.json> --actor-file <actor.json>
```

The actor file comes from `write-log`.

**The owner's notes need the owner.** The queue marks them `owned_by_owner` and counts them in `owner_notes`. `--apply` refuses a decisions file that holds one, and writes nothing, unless you add `--owner-present`; use it only in a session where the owner takes part. Without the owner, leave them in the queue and list them under »To the owner« in the log or the night report.
Why: topics are metadata on the owner's note, and nothing in the owner's notes is changed without the owner; the night check reports it as a breach.

Classify the source after the statements: `--apply` raises a source from `unprocessed` to `processed` when it has a reading edition and `materials`, and at least one statement has it in `sources`. `source_status` in the response shows each source's result; if a source is still `unprocessed`, fix what is missing rather than setting the status by hand. A source that already has its topics is not in the queue; when what it lacked has been fixed later (e.g. its first statement after a source check), raise it with `python3 00-System/scripts/classify_notes.py --status <source note> --actor-file <actor.json>`, which checks the same requirements and leaves the topics alone. The queue must show 0 before an ingestion or batch is finished; without the owner, `unclassified` may equal `owner_notes`. If the skill runs on its own, then run `python3 00-System/scripts/topic_overview.py` and `python3 00-System/scripts/navigation.py --changed --apply`, so the front page and the navigation of the affected notes and topics are up to date ([Navigation in body text](../../../00-System/Navigation%20in%20body%20text.md)). If it is called from a recipe that rebuilds the overview and navigation itself (e.g. `ingest-source` step 7), leave it to the recipe.

## Improvements

Record gaps and errors, including your own, with `log-improvement`.
