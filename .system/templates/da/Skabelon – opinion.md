---
id: opinion-udfyld-stabilt-id
type: opinion
kind: holdning
origin: ukendt
ai_history: []
created: YYYY-MM-DD
updated: YYYY-MM-DD
topics: []
domains: []
status: uafklaret
by: []
sources: []
source_check: ikke-kontrolleret
check_depth: ingen
---
# Titel

Udfyld kun kendt indhold. Skabelonen er ikke en note før datoer og stabilt id er udfyldt.

`kind: raad`, når udsagnet kan skrives som »vil du opnå X, så gør Y«, hvor Y er en bestemt handling. Ellers `kind: holdning`. Ingen `confidence`; en faktuel præmis er sin egen note med `based_on`.

## Ordret eller loyal gengivelse

Citat eller tydeligt mærket parafrase med side, afsnit eller tidskode. Ved flere afsendere: de skal reelt sige det samme.

## Kildekontrol

Flyttes til notens historikfil med `tidy_history.py checks`, når noten er skrevet; resultatet vises i typelinjen.

Dato, kilde og præcist sted.

`check_depth`: `kontekst`, `passage`, `resume` eller `ingen` efter `.system/Ontology.md`, »Reading depth and check depth«. `kontekst` og `passage` kræver bundet citat eller kildested her.

Ejerens egne udsagn: fjern `check_depth` og tilføj `endorsement: foreloebig`, `approval_reference` og afsnittet `## Bagsiden` med modargumenter, omkostninger og kilder, tydeligt mærket som agentens. Se skillet `opinions`.

Ved AI-arbejde udfyldes `ai_history` efter `.system/Ontology.md` afsnittet »Model traceability for AI work«. Tom liste er ikke dokumentation for, at en model har gennemgået noten.
