---
id: system-theme-structure
type: system
origin: agent
method: generated
created: '2026-12-13'
updated: '2026-12-13'
---
# Theme structure

These are the rules for the bank's domains and subdomains. The bank's own domains and subdomains, with definitions and search words, are listed in [[Domains]]; they are bank content in the content language. Changes to these rules are recorded, with the owner's words, in [[System decisions]].

## Purpose

What the structure is for:

1. The structure must make search better and faster.
2. It must give a better overview of the vault.
3. Some topics will inevitably weigh more than others, and this is not artificially evened out.

Content is classified directly against the bank's own domains and subdomains in [[Domains]].

## Rules

- **Two levels:** domains and subdomains. Domains are themes about the world; a domain with the key `career` is the owner's own working life and has no subdomains. Domains and subdomains are approved by the owner; the agent proposes new ones. A new bank starts without domains, and the first is proposed when the first sources need one. A domain or subdomain is created with `python3 00-System/scripts/add_domain.py` on the owner's yes (the skill `assign-topics`), never by hand, because the type registry, the domains page and the topic notes must agree.
- **Classification:** every subject note (source, claim, tension, opinion, own words) gets 1–3 subdomains, the most important first. The domain follows from the subdomain.
- **Search words:** every subdomain has search words in the content language and English. Search uses them as synonyms, so a search in one language also finds the other.
- **Names** are unique across the whole vault.
- **New subdomains** are proposed when at least about 15 claims from at least three sources do not fit well anywhere. A subdomain with very few notes can be merged with another.
- **Skew:** the domains that hold most of the content get more subdomains.
  Why: overweight of some topics is unavoidable and is not evened out artificially, so the structure follows where the content is.

## The owner's working life

A domain with the key `career` holds the owner's own working life: the career branch in `40-Career/`, the career sources and the owner's reflections on their working life. It is the "Has done" layer in [[Ontology]] (section "Has done"), not a theme, and has no subdomains; the career notes are grouped by the career concepts and shown in [[Career overview]].
