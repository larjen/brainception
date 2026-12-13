---
id: claim-udfyld-stabilt-id
type: claim
origin: ukendt
ai_history: []
created: YYYY-MM-DD
updated: YYYY-MM-DD
topics: []
domains: []
kind: paastand
status: uafklaret
sources: []
source_check: ikke-kontrolleret
check_depth: ingen
confidence: ikke-vurderet
---
# Titel

Udfyld kun kendt indhold. Skabelonen er ikke en note før datoer og stabilt id er udfyldt.

`kind` er `paastand`, `fund` eller `forudsigelse`. Testspørgsmålene står i `.system/Ontology.md`. Forklaringer er `first_principle`, og vurderinger er `opinion`.

## Afgrænsning

Population, betingelser, periode og udfald.

## Kildekontrol

Flyttes til notens historikfil med `tidy_history.py checks`, når noten er skrevet; resultatet vises i typelinjen.

Dato, kilde og præcist sted; gengivelse og belægsstyrke hver for sig.

`check_depth`: `kontekst` (stedet er tjekket, og kilden er læst mindst som hovedtekst), `passage` (kun stedet er tjekket), `resume` (kun mod resumé eller kildebeskrivelse) eller `ingen`. `kontekst` og `passage` kræver bundet citat eller kildested her. Ved flere kilder: skriv, hvilken kilde den højeste kontroldybde gælder.

Ved AI-arbejde udfyldes `ai_history` efter `.system/Ontology.md` afsnittet »Model traceability for AI work«. Tom liste er ikke dokumentation for, at en model har gennemgået noten.
