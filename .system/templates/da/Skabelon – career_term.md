---
id: career-term-udfyld-stabilt-id
type: career_term
origin: ukendt
ai_history: []
created: YYYY-MM-DD
updated: YYYY-MM-DD
domains:
- karriere
kind: rolle
aliases: []
---
# Titel

Udfyld kun kendt indhold. Skabelonen er ikke en note før datoer og stabilt id er udfyldt.

Et karrierebegreb er et fast begreb, som flere noter kan pege på for at blive grupperet, ikke en bestemt stilling eller leverance. Det ligger i undermappen for sin slags under `40-Karriere/Begreber/` (Roller, Niveauer, Ansættelsesformer, Brancher, Leverancetyper, Effektområder, Fagområder, Grader). `kind`: `rolle` (funktion, `holds_role`), `niveau` (`at_seniority`), `ansaettelsesform` (`employment_basis`), `branche` (`in_industry`), `leverancetype` (`of_deliverable_type`), `effektomraade` (`in_impact_area`), `fagomraade` (`in_competence_area`) og `grad` (`awarded_degree`). Kun `niveau` har `rank` (heltal fra 1, mest junior, og op). Kun `fagomraade` har `topics` med 1–3 underdomæner og `domains`, så bankens emner og karrierens fagområder kan samles. Det danske ord står i `aliases`, hvor det findes; titlen bevares.

Ved AI-arbejde udfyldes `ai_history` efter `.system/Ontology.md` afsnittet »Model traceability for AI work«. Tom liste er ikke dokumentation for, at en model har gennemgået noten.

## Sammenhænge

Én linje pr. forbindelse, der siger mere end standardteksten: `- <relation> <wikilink til målet>: <beskrivelse>`.
