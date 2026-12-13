---
id: system-source-folders
type: system
origin: agent
method: generated
created: '2026-12-13'
updated: '2026-12-13'
---
# Source folders

Every active source has its own folder: `10-Sources/<heading> — <short-id>/`. The main note is called `<heading>.md`; the full source id stays in the metadata. The short id is computed from the source id. The same heading can occur in different folders; links then use the full path and a readable display text. Changes to these rules are recorded, with the owner's words, in [[System decisions]].

| Location in the source folder | Content |
| --- | --- |
| `<heading>.md` | Bibliography, relations and material register |
| `Reading-edition.md`, possibly `Reading-edition 2.md` | Reading editions with preserved ids; v3 has precise text addresses in an external manifest |
| `Source-material/` | Saved PDFs, texts, transcripts and other source files |
| `Historical-notes/` | Earlier notes and AI summaries; never originals |
| `Text-extracts/<material-id>/` | Raw extraction, Docling, OCR, check trail and manifest, when they actually exist |

Create subfolders only when they have content. A PDF is preserved, raw text is preserved separately, and the text-faithful reading edition is normally shown without images. Image captions, labels and tables must still be preserved.

`00-System/scripts/source_paths.py` is the shared path function. Subject notes stay in their type folders.

## Obsidian

In Obsidian, two main notes with the same heading in different folders open correctly via full paths. The graph shows two nodes with the plain heading, without the folder's id. Details such as folder and path are still shown in the navigation help and on hover; this is necessary to tell identical titles apart.

The subject graph shows sources, statements, tensions, actors and subtopics, coloured by theme, and hides technical material, system pages, logs, the front page and the domain notes, which every note links to through the breadcrumb. Rejected tensions are hidden. Projects and conversations are hidden by type and not by path, so drafts in the project folders `36-Projects/<Title>/` with `develops` to statements are still visible in the graph. The generated overviews are in `02-Overviews/` and are hidden with the folder; [[Career overview]] is there and not in `40-Career/`.
Why: every career note links to [[Career overview]] in the breadcrumb and under »Career«, so in `40-Career/` it would pull the whole career branch together into one node.

Obsidian writes its own saved setup back over `.obsidian/graph.json` as long as a graph tab is open; after a correction in the file, close the graph tab and open it again, otherwise correct the filter in Obsidian. Several views are saved with the core plugin Bookmarks: set up the filter and colours, choose »Bookmark the active tab«, and the bookmark opens the graph with the saved settings. The bookmarks are in `.obsidian/bookmarks.json`, which is the only file in `.obsidian/` that is in Git; the rest of the folder is ignored. Obsidian writes the file itself when a bookmark is added or moved, so the agent commits a change to it at the next task. A new bank has no saved views; the owner sets them up. The bank's own views and merged domains are in [[Domains]].
Merging domains in a graph view applies only to the graph, not to the theme structure. The recipe here is the readable documentation of the file. »Existing files only« (hideUnresolved) must be switched on in all graph views.
Why: the notes' `ai_history` links to logs in the hidden `.archive/history/conversations/`, which Obsidian does not index, and without the setting each log is shown as an unresolved node with many edges.

Filter:

```text
-path:00-System -path:03-Bank -path:02-Overviews -path:34-Conversations -path:35-Profile -path:99-Archive -path:Source-material -path:Historical-notes -path:Text-extracts -file:Reading-edition -file:README -file:AGENTS -file:CLAUDE -[kind:domain] -[status:rejected] -[type:project] -[type:conversation]
```

The colours follow the themes, that is, the domains. The owner's own working life, the domain `career`, comes first, so the career branch and the career sources get their own colour regardless of the topics' domains. The first colour group that matches wins, so a note with several domains gets the colour of the group that comes first. The colour of each domain is in [[Domains]].

Views of one domain are the exception: they colour by note type instead of domain.
Why: everything in one domain view has the same theme anyway, and the domain colour would make all nodes look the same.

Each graph bookmark saves its own set of colour groups, so a bookmark of the whole graph keeps the domain colours; it is the way back, because `graph.json` always shows the last chosen bookmark. People and organisations have no domains and therefore appear only in the whole graph. The same colour means the same thing across the views: sources are blue-grey, the owner's own words lime green, and the career colour `#C2185B` marks career notes that turn up in a subject domain. The subject domains' views use these groups, first match wins:

| Query | Note type | Colour |
| --- | --- | --- |
| `[type:source]` | Sources | `#546E7A` |
| `[type:claim]` | Claims | `#1976D2` |
| `[type:first_principle]` | First principles | `#2E7D32` |
| `[type:opinion]` | Opinions | `#E8A33D` |
| `[type:tension]` | Tensions | `#D32F2F` |
| `[type:topic]` | Subtopics | `#7B1FA2` |
| `[type:own_words]` | The owner's own words | `#D4E157` |
| `[type:piece]` | Texts | `#00897B` |
| `([type:position] OR [type:deliverable] OR [type:result] OR [type:competence] OR [type:career_term])` | Career notes with a subject topic | `#C2185B` |

The career domain's view has its own groups, because the career branch consists of other note types:

| Query | Note type | Colour |
| --- | --- | --- |
| `[type:position]` | Positions | `#C2185B` |
| `[type:result]` | Results | `#E8A33D` |
| `[type:deliverable]` | Deliverables | `#2E7D32` |
| `[type:competence]` | Competences | `#1976D2` |
| `([type:certification] OR [type:education])` | Certifications and education | `#00897B` |
| `[type:recommendation]` | Recommendations | `#7B1FA2` |
| `[type:career_term]` | Career terms: fields, industries, roles, levels etc. | `#6D4C41` |
| `[type:record]` | Terms and tests | `#9E9D24` |
| `[type:source]` | Career sources: evidence, documents, letters | `#546E7A` |
| `[type:own_words]` | The owner's reflections on their working life | `#D4E157` |

Switch off the display of attachments and notes that have not been created. The setting is stored locally in `.obsidian/graph.json` and not in Git; the text here is the shared documentation.

## Moving source files

A move keeps the originals' checksums and all stable note ids, and raises no extraction, OCR, source check or approval status. Active quotes are updated only when they are found again verbatim and unambiguously. Afterwards run `python3 00-System/scripts/validate.py` and `python3 00-System/scripts/test_source_folders.py`.


## Clean source form

The short source note and the clean reading editions follow [[PDF source text]]. A clean reading edition also has `Reading-edition.txt` without front matter. Earlier source and text notes are kept separately in `Historical-notes/`; their exact bytes are preserved as snapshots.
