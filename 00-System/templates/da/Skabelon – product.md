---
id: product-udfyld-stabilt-id
type: product
origin: ukendt
created: YYYY-MM-DD
updated: YYYY-MM-DD
maker: []
---
# Titel

Udfyld kun kendt indhold. Skabelonen er ikke en note før datoer og stabilt id er udfyldt.

En navngiven ting, man kan bruge, købe, installere eller eje. Virksomheden bag er sit eget objekt i `maker`.

Personer, organisationer og produkter oprettes med `python3 00-System/scripts/create_actor.py` (skillen `create-actor`), som sætter `origin: agent`, `method: udtrukket`, id og `ai_history`. En note med `origin: agent` uden `method` afvises af valideringen.
