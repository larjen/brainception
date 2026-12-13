---
id: record-udfyld-stabilt-id
type: record
origin: ukendt
ai_history: []
created: YYYY-MM-DD
updated: YYYY-MM-DD
domains:
- karriere
kind: vilkaar
mentions: []
sources: []
at_date: YYYY-MM-DD
date_start: ''
date_end: ''
---
# Titel

Udfyld kun kendt indhold. Skabelonen er ikke en note før datoer og stabilt id er udfyldt.

En optegnelse er et faktum om ejerens arbejdsliv, gemt til dokumentation (`40-Karriere/Optegnelser`): `kind: vilkaar` for kontrakt, løn og rollebeskrivelse, `kind: test` for et testresultat. En refleksion eller holdning hører til ejerens egne noter; selve kontrakten er en kilde med kind `aftale` i `sources`. `at_date` for det, der skete på én dag; `date_start` og `date_end` for et spand. Stillingen, optegnelsen handler om, står i `mentions`. En optegnelse får `confidential: true` med `confidential_reasons`, når en af grundene gælder: vilkår er som regel `givet-i-fortrolighed`, et testresultat `privat`.

Ved AI-arbejde udfyldes `ai_history` efter `.system/Ontology.md` afsnittet »Model traceability for AI work«. Tom liste er ikke dokumentation for, at en model har gennemgået noten.

## Sammenhænge

Én linje pr. forbindelse, der siger mere end standardteksten: `- <relation> <wikilink til målet>: <beskrivelse>`.
