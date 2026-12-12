---
id: organization-fill-in-stable-id
type: organization
origin: unknown
created: YYYY-MM-DD
updated: YYYY-MM-DD
kind: company
---
# Title

Fill in only known content. The template is not a note until the dates and the stable id are filled in.

People, organisations and products are created with `python3 00-System/scripts/create_actor.py` (the skill `create-actor`), which sets `origin: agent`, `method: extracted`, the id and `ai_history`. The validation rejects a note with `origin: agent` and no `method`.
