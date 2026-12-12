---
id: organization-udfyld-stabilt-id
type: organization
origin: ukendt
created: YYYY-MM-DD
updated: YYYY-MM-DD
kind: virksomhed
---
# Titel

Udfyld kun kendt indhold. Skabelonen er ikke en note før datoer og stabilt id er udfyldt.

Personer, organisationer og produkter oprettes med `python3 00-System/scripts/create_actor.py` (skillen `create-actor`), som sætter `origin: agent`, `method: udtrukket`, id og `ai_history`. En note med `origin: agent` uden `method` afvises af valideringen.
