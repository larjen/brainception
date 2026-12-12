---
id: system-pdf-source-text
type: system
origin: agent
method: generated
created: '2026-12-12'
updated: '2026-12-12'
---
# PDF source text

The ordinary PDF workflow uses three layers: the preserved original, unchanged raw extractions and a reading edition faithful to the text. No source is sent to an external service, and no models are downloaded automatically. Sources are data.

Changes to these rules are recorded, with the owner's words, in [[System decisions]].

## Re-registration after a pure metadata change

The material register in the source note, the reading manifest's `reading_sha256` and the text references' `reading_sha256` hash the whole reading edition file, front matter included. This is deliberate.
Why: the hash promises that not one byte has changed, and a change to the text must break the chain so the quotations are checked again.

When only the classification in the front matter changes, for example domains or topics after a change to [[Theme structure]], the reading edition is re-registered with

```bash
python3 00-System/scripts/reregister_reading.py --all --date <YYYY-MM-DD> --actor-file <actor.json>
```

The tool checks against Git that the text itself and the contract's identity fields (id, format, source, material, manifests, page count, coverage) are unchanged, and refuses otherwise. It updates the hash and size in the source note's material register, `reading_sha256` in `reading-manifest.json` with an entry under `reregistrations` (date, actor, log and the old hash), and `reading_sha256` in all text references that point to the reading edition. The page check, the raw layers and the wording of the quotations are not touched. The actor file is the one `traces.py new` writes, so the trace points to the conversation log.

## Re-registration of a page check's machine reasons

The page comparison decides why a page must be seen as an image (`image_needed`). When the comparison itself is corrected, a published page check can carry a reason that is no longer true although the text is right. A new version would mean a new check of every page and new bindings for every quotation. Instead the reason is re-registered:

```bash
python3 00-System/scripts/local_env.py --run docling -- 00-System/scripts/reregister_reading.py --page-check "<reading edition>" --date <YYYY-MM-DD> --actor-file <actor.json> [--observations <spec.json>] [--apply]
```

Without `--apply` the tool only reports the stored and the current reason per page. With it, the comparison's current reason and version are written into `page-check.json`, the hash of the page check is re-registered in the reading manifest (`artifacts`) and in every text reference (`review_sha256`), the manifest gets an entry under `reregistrations` (date, actor, log, the old hash, and the old and new value per page), and the source note gets an `ai_history` entry. The reading edition, its hash, the anchors, the raw layers and the corrections are not touched. Only the comparison's own reasons are corrected; a reason from the raw text (an image marker, almost no text) or from graphics on the page stands.
Why: the hash still promises that nothing changed unseen, because the change is named, dated and signed where the hash is recorded.

The agent's own `observations` are never changed by machine. A remark that repeats a wrong reason is corrected by the agent in a specification file, `{"pages": {"3": {"observations": ["…"], "reason": "…"}}}`, and the old remark is kept in the manifest's entry.

The tool refuses, and writes nothing, when the reading edition, the manifest or the page check differ from Git's HEAD or do not pass the contract; when the current comparison requires a page to be seen as an image that the stored check only compared as text; and when the page check with the new values would not pass publication's own checks, for example text from the text layer that is neither in the text nor mentioned. Then a new version with a new page check is the way. A published page check keeps the comparison version it was made with and stays valid; nothing is reported as outdated because the version is older.

## The reading edition must be readable by a human

Layer 3 is the normal way into reading and must read as a coherent document. The original's wording, headings, paragraphs, lists, tables, captions and content-bearing footnotes are preserved. No paraphrase, translation or linguistic improvement.

- Visible technical paragraph ids such as `^p0003-b0010` do not belong in the reading text. This also applies when the file is opened as plain text without Obsidian.
- Checksums, long file paths, run details, AI history, preserved print details and lists of old text addresses belong in the separate documentation. Required system metadata must be kept as system metadata; the delivered reading edition must not begin with a YAML/control dump.
- Repeated page headers and page footers are removed from the body text. PDF page breaks and control sections must not interrupt the document's reading flow unnecessarily. Content-bearing footnotes and figure/table notes remain source content.
- A necessary remark about an actual gap, for example missing diagrams, may stand briefly and clearly separated from the source's words. The exact residual points and their page numbers are also stored in the page check. Gaps must not be hidden to make the text look nicer.
- **Frames, sidebars and boxes across several pages:** The body text runs uninterrupted. A frame that continues across several pages alongside the body text is gathered in full after the body text on the page where the frame ends, with the frame's heading. On the pages the frame comes from, there is only a short marked reference (for example »The figure is on PDF page 2.«), and the page check gets an observation with the frame's first words and the target page, so the page comparison sees the moved text as resolved. A frame on a single page stays on its page after the body text.
- Exact quotations must still be findable and bound to the right original, text version and PDF page. Technical addresses and position details are handled outside the visible reading text, for example in the reading manifest, or as system metadata that does not become visible text on delivery. Quotations, version control and traceability do not lapse because the reading edition is cleaned.

**Done criterion:** Open the actual delivered file as plain text and in the normal reading view. Both must have correct reading order, understandable paragraphs and no visible technical paragraph codes or control/history blocks. At the same time check that the content is unchanged and that exact quotations can still be found with valid version bindings. A clean display copy is not proof that the bank's stored file and programs meet the requirement.

**In the tools:** New PDF editions are published in the clean form; see "Approved source form in the tools". Do not simply remove anchors from a reading edition: it can break references and the control contract. Converting a `source-extract-v1` edition to the clean form is a task of its own: try one source first, review the active references, and keep original files, stable ids and history. Technical checks alone must not be reported as approved human readability.

## Tables and diagrams in the reading edition

A machine table extraction is a draft. Check all tables and figures against the visible original and register them with page numbers, so an object does not disappear between extraction and reading edition.

- Recreate rows, columns, higher-level column groups and row sections. A spanning header must not attach values to the wrong series. Split wide tables into smaller tables with clear group headings and repeated row labels when that improves reading. Join continuations across several PDF pages; keep all values and the unambiguous link to the original's positions.
- Render diagrams' categories, series, units and printed values as readable Markdown tables. Axis labels are not data points. A bar or curve without a printed value must not get a number guessed from its height; state that it is not labelled with a number, and refer to the original's graphic shape. A zero value, an empty cell and a missing number label are three different things.
- Keep table/figure number, question, sample sizes, notes, sources, asterisks and their meaning. Empty cells are not filled by guessing. For diagrams and layout figures the relations between elements are also kept; if text alone is insufficient, describe the limitation with a direct reference to the original.
- Correct only extraction errors. Surprising numbers and inconsistencies that also appear in the original are rendered faithfully and noted separately. Do not harmonise a figure with another table or with the body text without a basis in the source.
- Check both the Markdown structure and the content: every row must fit the columns, all original data cells must be preserved without unintended duplication, and the reader must be able to see what each value describes. A valid Markdown table is not in itself an approval of the content. Document which reading view was actually checked; a failed preview must not be reported as passed.

Checking tables/figures alone does not give full coverage of the whole document. Reading the remaining body text, notes and omitted pages follows the ordinary page check requirements. Control traces, cell positions and before/after are stored outside the visible reading text. Publishing does not perform the whole reconstruction or the human check automatically.

### Screenshots of conversations and apps

A screenshot of a chat conversation, an app or a prompt that the source uses as an example is not transcribed. Replace the OCR text with a short agent-marked description of what the image shows, with a justified correction and an observation from the page image. The page can stand as `checked` when the body text on the page is fully checked and the image is only an example. If the screenshot's wording is itself what the source analyses or quotes, the ordinary requirements apply: the text is rendered and checked like other content. The post-processing's R9 does not join text that Docling has OCR'd from an image.
Why: Docling OCR of such images often merges columns and speech bubbles, and the text is not the source's body text.

## Technical flow

1. `prepare_sources.py --extract --source "<title>" --pdf-config <configuration.json> --pdf-work <work folder>` creates or hash-checks a raw package outside the bank. Use the separate environment from 00-System/scripts/requirements-docling.txt (Python 3.12 or newer). All pages are extracted; Docling runs in its own process with local models, HF offline, remote services/plugins turned off and Python network calls blocked. This is not a network block at operating-system level.
2. `pdf_postprocess.py <raw package> --out <control file>` makes the control file from `reviews-template.json`. Known, recurring Docling errors are already listed as suggested corrections with a rule name (R1 HTML entities, R2 en dashes and hyphens from the text layer, R3 heading level from numbering, R5 split words and broken ligatures, R6 reference lists, R7 web addresses, R8 formula character codes, R9 paragraphs split at column breaks, R11 figure and table titles that Docling has put in the page header even though they stand just above the image or table). Doubtful cases and errors that require the image are listed as items (R4, uncertain hyphens at line breaks, and R10). R10 requires `--pdf`: font size and weight are read from the PDF's text layer with pypdfium2, and unnumbered headings get an item with the level the font suggests. Level 2 is the font the numbered headings use, or otherwise the most prominent font used by at least three headings; the title and fonts used by only one heading are not proposed for change. R10 is an item and not a correction because the sources use fonts differently, so many of its suggestions are wrong. Straight quotation marks and apostrophes are accepted in the reading edition and are not corrected. The raw package and hash are not touched. The suggestions are ordinary unambiguous corrections that the page check accepts unchanged, and the page is not checked until the agent has approved or removed every suggestion.
   Why: straight quotation marks and apostrophes do not change the meaning and would give the most suggestions of all, so they are left alone to spare the agent work.
   The post-processing also runs `page_compare.py` with the preserved PDF (`--pdf`): scans, text in the text layer that Docling has lost, words Docling has joined or split, web addresses and DOIs that differ from the text layer, invisible text and a browser printout in the wrong page order become items, and the page gets `image_needed`.
3. The agent reads the whole text and views as images the PDF pages that require it: pages with images, pages that are not fully checked, pages with almost no text and pages the page comparison requires seen as images. Each page states in `seen_as` whether it was seen as `image` or only compared as `text`; a text page must not claim to have been seen, and an image page must have an observation from exactly that page. `reviews-template.json` is an unfinished template, not an approval. Corrections, residual points, reviewer, actual agent/model and date are bound to source_sha256, raw_text_sha256 and reading_sha256. The agent writes these decisions per page as a specification, and `apply_page_check.py <raw package> --reviews <control file> --spec <specification> … --out <page-check file>` applies the corrections, computes reading_sha256 from the exact text and writes the page-check file that is published; the control file is not filled in and the hash is not computed by hand. Footnotes, numbers and captions are preserved. Repeated page headers/footers can be moved to metadata; linguistic errors in the source itself are not improved.
   A short browser printout with a clean text layer can instead get its raw package from the PDF's own text layer without Docling; see [short browser printouts](#short-browser-printouts-from-the-text-layer).
4. Publishing runs the page comparison again and refuses a page that has only been compared as text when it must be seen as an image; a page marked as checked with a lost fragment that is neither inserted nor mentioned; and a web address or DOI that is not in the text layer, unless an observation mentions it. It therefore requires a PDF package: the role `docling` for a Docling package, the role `pdf` for a text layer package. `prepare_sources.py --publish-pdf <package> --source "<title>" --reviews <check.json> --actor <actor.json> --date <date>` is a read-only dry run. Add `--apply` when the dry run matches the check actually performed. The proposed package is verified in an isolated folder before writing to the bank.
5. `citation_refs.py` moves active references on unambiguous verbatim re-finding. Do a trial run, read the report, and then use `--apply` with actor and date. Historical logs are not changed. Own and endorsed notes are reported but not rewritten.
6. `validate.py` finishes the work; pages actually read, residuals, before/after and model trace go in the conversation log. A technical trial is not a new subject-matter source check.

The exact commands and actor fields are in the [preparation skill](../.claude/skills/prepare-source/SKILL.md). The standalone image OCR building block can be used for difficult figures, but it overwrites no raw file or approved text.

## Invisible text and browser printouts

**Invisible text.** Text that is in the PDF's text layer but not seen on the page – the printer's production lines, a publisher's marks such as »Layout ref. <A-01> draft«, white or invisibly rendered text – does not belong in the reading edition. It is removed from the text and kept in the page check's `preserved_metadata` with a remark that it is invisible. The source's own title, standfirst and byline are the exception: when a printout's style sheet hides them on the page but they stand in the text layer, they stay in the reading edition, and the page's observation says in plain words that they are not seen on the page and are kept from the text layer.
   Why: they are the source's own words about what it is and who wrote it, not production marks, and a reading edition without them would open without title and author.

Text that is cut off at an edge or a box but clearly belongs to a visible sentence is kept in the text, and the observation mentions it. The page comparison reports invisible text by rendering the page with and without the text objects; it does not find text lying under a surface together with visible text, and it can give false findings when the PDF's character boxes do not match the displayed text. The decision is made on the page image.

**Browser printouts.** When a browser printout has page numbers in the footer (»4/17«), they are checked against the PDF pages; the page comparison reports a deviation together with the reading order. The reading order is written in the source note's `## Assessment and caveats`, and the reading edition gets a short, agent-marked remark at the top. The PDF pages are not moved. If a fixed page header or another surface covers text at the page breaks, the source cannot be read in full: `read_depth` becomes at most `partial`, `read_scope` says what has been read, and the caveat in the source note names the pages with hidden text. The owner can obtain a new printout; the agent does not ask for it in every case.

## Short browser printouts from the text layer

This changes steps 1–4 for one kind of source: a browser printout of at most 12 pages where every page has a text layer and no page is a scan.

1. `prepare_sources.py --extract --source "<title>" --text-layer --pdf-work <work folder>` makes the raw package outside the bank from the PDF's text layer (pypdf), split into paragraphs at line breaks. Nothing else is changed: only line breaks and spaces separate the raw text from the text layer. The package has the same files as a Docling package (the folder is still called `docling-pages/`), so publishing and validator use the same contract. The program refuses printouts over 12 pages, pages without a text layer and scans; use Docling then.
2. The page comparison checks each page against the page image: invisible text (the page rendered with and without the text objects), raster images of any size and vector graphics (at least 50 drawn paths on the page, for example diagrams and QR code boxes; text pages have 0–20). Only the pages where it reports a deviation, or which have almost no text, are rendered as `page-NNN.png` and listed in `image_needed` in `reviews-template.json`, and publishing refuses them if seen as text. The other pages are compared as `text`; if the agent nevertheless sees graphics with text or numbers, the page is seen as an image.
3. The agent writes the page check as a specification, and `apply_page_check.py` makes the control file from the template (`--reviews <package>/reviews-template.json`). Platform text, buttons and repeated print lines are removed with justified corrections and mentioned in an observation or in `preserved_metadata`.
4. `--publish-pdf` publishes the package with the usual safeguards. In addition it refuses a text layer package if the raw text is not the text layer, if the printout is too long, if a page with images has only been compared as text, and if text from the text layer has been removed without being mentioned – regardless of the page's status. The reading edition gets `extractor.name` »PDF text layer + hash-bound page review«, and the validator still checks that the raw text in the version folder is the text layer.

Hash, version preservation, raw layers, quotation binding per PDF page and stopping on lost or deviating text are the same as for Docling.

## Without the full package: marked text layer and the agent's transcription

The owner chooses the bank's extra packages, and a PDF is still taken in when the full package with Docling is not installed and the owner has said no to adding it (the owner, 2026-12-09). This changes steps 1–4 as the short browser printout does, without its limits, and it is always marked.

1. `prepare_sources.py --extract --source "<title>" --text-layer --without-docling --pdf-work <work folder>` makes the raw package from the PDF's text layer for a PDF of any length. The raw text is still the text layer and nothing else. A page without a usable text layer, empty or a scan, is not refused: it gets a page image and the mark `transcription` in `reviews-template.json`.
2. The agent repairs reading order, columns and tables from the page images with justified corrections, as in any page check. A page marked `transcription` is transcribed by the agent from the page image, verbatim; what cannot be read with certainty becomes an open item, never a likely word. The raw text of such a page stays what the text layer gave, often nothing, so the whole transcription stands as the agent's correction with before and after.
3. Three marks say how the text was made, and the tools write them: `extraction.json` has `without_docling` and lists the pages to transcribe, bound by the package's hashes; the reading edition's `extractor.name` says that the text layer was used without Docling and whether pages were transcribed by the agent; each transcribed page's entry in the page check names the method, the agent, the model and the date, and the reading edition's `ai_history` lists those pages. Publication refuses a package where a mark is missing, and the validator refuses a reading edition whose extractor name does not match its extraction. The source note's `## Assessment and caveats` says the same in plain words.
4. Hash, version preservation, raw layers, quotation binding per PDF page and stopping on lost or deviating text are the same as for Docling. When the full package is installed later, the source can be prepared again with Docling as a new version.

Why: the owner accepted a weaker extraction and an agent's transcription on the condition that both can be traced: who made the text, and how. A transcription by a model cannot be repeated by a machine and may differ from run to run, so it is never presented as a machine extraction, and the mark tells a reader to go to the page itself.

What the text layer loses against Docling, measured on one bank's 286 Docling-extracted PDFs (4,769 checked pages, 2026-12-09): on pages with a text layer it has 93 % of the checked text's words against Docling's 97 %, on pages with tables 86 % against 94 %, and its reading order is further from the checked text. On 60 % of the pages it is as close as Docling. The checked text was made from Docling's, so the measure leans towards Docling.

## Checked supplements from the web edition

If content is cut off or omitted in the saved PDF but exists in the publisher's web edition (diagrams, fact boxes), it can stand in the reading edition as a supplement with its own version binding. The page check gets, under the page:

```json
"supplements": [{"id": "article-fact-box", "url": "https://…", "retrieved": "YYYY-MM-DD",
  "sha256": "<SHA-256 of the fetched material>", "path": "<optional saved copy in the bank>",
  "gap": "<the gap in the saved PDF>", "text": "<the supplement's section, verbatim as in the page's corrected text>"}]
```

- The supplement stands in the page's corrected text as whole paragraphs, in exactly one place. The agent's own marker line is not written in the text; publishing places a marker before the supplement with the address, retrieval date and the gap in the saved PDF, and a line after it where the PDF text continues. The difference between covered content and gaps is therefore visible in the reading edition.
- The gap is decided on the page image: a page with a supplement must have been seen as `image`. If the gap is delimited and covered, the page can be `checked`; other uncertainties are still residual points.
- `sha256` binds the supplement to the retrieved version. With `path`, publishing and validator check the saved copy against the hash. The reading manifest gets `supplements` with page, paragraph and hashes, and the validator refuses a manifest that does not match the page check.
- A quotation from a supplement is also bound to the supplement's version with `supplement_id` and `supplement_sha256`; `citation_refs.py` adds them. A quotation from the PDF page's own text must not have them.
- An address in the supplement does not count as a deviation from the text layer.
- Optional `"origin": "received"`: the material is a file the owner has sent, for example a post's infographic, saved with `create_source_note.py --add`. The marker then says »received« instead of »fetched«, and `retrieved` is the date of receipt. Without the field the supplement is retrieved.

## Local configuration

`local_env.py --init` writes `.local/pdf-config.json` with the machine's own paths to `.local/models/docling` and `.local/models/tessdata`. The format:

```json
{
  "docling_models": "<full path to the bank>/.local/models/docling",
  "ocr": "rapidocr",
  "threads": 2,
  "dpi": 144
}
```

RapidOCR uses the models that come with the already installed pinned package. For Tesseract, set `ocr: tesseract`, `ocr_models` as a local tessdata folder and `languages` as the content language and English, e.g. `[dan, eng]` in a Danish bank; forced full-page OCR is then the default. Missing local models stop the run before anything is downloaded. Docling's Tesseract model always starts a reader for page orientation and therefore also requires `osd.traineddata` in the tessdata folder; without it the extraction stops with a clear error, and `local_env.py --status` reports it. The file comes from the same pinned commit as the other Tesseract models and is listed with SHA-256 in the model manifest in `ocr-image`. It is downloaded with `ocr_model_check.py … --allow-download` only after the owner's permission. `do_ocr: false` extracts only the PDF's text layer and is for born-digital PDFs where OCR crashes. If Docling crashes without a Python error (return code 245 or -11, SIGSEGV in RapidOCR), the page and an instruction are in `page-in-progress.json` and the place in the code in `crash.txt` in the moved work folder. Try again first: a crash may not happen again with the same PDF, page and image size. If that does not help, use `do_ocr: false` for born-digital PDFs and the Tesseract setup for scans. `ocr_image.py` runs RapidOCR in a subprocess and retries with a white border and a downscaled image. A failed Docling run is moved to `<folder>-failed-<time>` so a new run can start. Configuration paths are interpreted from the program's current working directory; absolute local paths can also be used. They are environment choices, not constant bank paths.

Docling runs with the pinned versions in 00-System/scripts/requirements-docling.txt, in `.local/venv-docling`. Run the test suite on a new platform before relying on it.

The PDF environment needs Python 3.12 or newer and was tested with 3.12. A newer Python is allowed and gives a warning in `--status`; it is not refused.
Why: the package versions are pinned so an extraction can be repeated, but locking Python as well protects nothing more. pip reports it when a pinned package does not fit a Python, and the hash check of the raw bundles catches a changed extraction. The lock only stopped new banks on machines where the packages work. The programs use shared Python functions and platform-neutral paths. These rules give no permission for model or source downloads; ask the owner.

### Environments and preflight check

Everything lives in the bank's hidden folder `.local/`: environments, models, PDF configuration and work files. Git ignores the folder, and Obsidian does not show it. All bank programs skip hidden folders, so `.local/` neither makes the review slow nor gives false findings. Work files (Docling raw packages, shrink candidates, OCR reports) may live in `.local/work/` or outside the bank, never among the notes.

```text
.local/
├── environments.json          role → environment
├── pdf-config.json      RapidOCR; pdf-config-tesseract.json for scans
├── venv-pdf/            the package pdf-light: requirements-pdf.txt (text layer, page check, publication, validation, shrinking)
├── venv-docling/        the package pdf-full: requirements-docling.txt (Python 3.12 or newer; Docling and OCR), with the models below
├── models/docling/ and models/tessdata/
└── work/docling/ and work/shrink/
```

`00-System/scripts/local_env.py` uses only the standard library and platform-neutral paths, and works the same for every agent: `--init` creates the folder and the settings, `--find-python <environment>` finds an interpreter that fits, also one installed by uv or the Windows launcher, and fetches nothing, `--build <environment> --python <interpreter>` builds an environment from the requirements files (downloads packages; only with the owner's permission), `--fetch-models` fetches Docling's layout and table models into the folder `pdf-config.json` names (downloads; only with the owner's permission), `--status` checks all roles in their environment, and `--run <role> -- <script> <arguments>` runs a script with the role's interpreter. Roles: `validate`, `docling` and `ocr` run in `venv-docling`; `pdf` in `venv-pdf`. The two environments must not be mixed. Fetching YouTube subtitles needs no environment: `fetch_transcript.py` uses only the standard library. A worktree uses the main folder's `.local/`. The environments are bound to the machine and operating system and are rebuilt on another machine. `validate.py` reports one environment error if pypdf or cryptography is missing, and skips the PDF text check instead of failing in the middle of the run.

The environments and models are two extra packages the owner chooses between, `pdf-light` and `pdf-full`: `local_env.py --packages` shows what is installed and its size, `--add <package>` builds a package and the ones it needs and ends with the check, and `--remove <package>` deletes its environment and models again, both only with the owner's permission. The skill `manage-packages` shows the owner the for and against of each. pypdf and pypdfium2 have the same pinned versions in both environments, so a page's text layer is the same bytes whichever package reads it.

## Files and versions

```text
10-Sources/<heading> — <short-id>/
├── <heading>.md
├── Reading-edition.md
├── Source-material/<original>.pdf
├── Historical-notes/Reading-edition before <date> — <version key>/Reading-edition.md
└── Text-extracts/<material-id>/versions/<revision>/
    ├── raw-pdf.json
    ├── extraction.json
    ├── docling-pages/<page>.json
    ├── docling-pages/<page>-reading.txt
    ├── docling-pages/<page>-all-text.txt
    ├── docling-pages/<page>-checked.txt
    ├── page-check.json
    ├── reading-edition-before.txt
    ├── source-note-before.txt
    └── reading-manifest.json
```

Snapshots exist only when there is a real earlier edition. No PDF duplicate is created in the bank.

A new version of a `source_text` keeps its stable id, `material_id` and `created`, but gets new version-bound text addresses, `text_manifest` and `review_manifest`. The material entry's reading hash is updated with the new text. Source title, source id, subject-matter status and existing ai_history are kept; the new action is added. Repeated identical publishing changes no files.

The previous reading edition is stored byte-identical in a .txt snapshot. The readable history note has a separate technical id and is marked as history; it does not pretend to be a current approval against a changed original. Old text addresses can still be opened, but normal active quotations must point to the new, checked text. A historical PDF link whose earlier file no longer exists at that path is marked with the earlier hash instead of pointing misleadingly to a new PDF.

## Quotation contract

New PDF editions have no visible anchors; their addresses are in the reading manifest. A `source-extract-v1` edition has visible block anchors, and its quotations point to them; the anchors stay until the edition is converted with the tools.

`text_citations` is optional documentation on the note that uses the quotation. Each entry contains `reading_id`, `anchor`, `page`, the verbatim `quote`, `source_sha256`, `reading_sha256`, `review_sha256` and status. It is created with the read-only quotation lookup in citation_refs.py. That lookup checks verbatim re-finding in the specific, checked text paragraph; it does not prove that a statement follows from the source and does not replace checking against the PDF.

On a version change, an old version binding becomes invalid. The tool moves the quotation when exactly the same wording can be found unambiguously on a reviewed page. If the wording has changed, is missing, is ambiguous or lies on a page with uncertainties, the structured quotation is marked `awaiting-recheck`. It is shown in the validator's `text_reference_warnings`; it does not count as a currently approved quotation. A bare block reference without metadata cannot always be placed and then stands in the `pending` list of the `citation_refs.py` report. It has not been silently updated.

Source check status and evidence are not changed automatically by a mechanical reference change. That is a separate subject-matter task with the source's actual co-sources. Own words and endorsed notes are never changed by `citation_refs.py`.

## What the validator checks

For each current PDF reading edition with a page check: the original's current hash and actual PDF page count, the whole native raw extraction, all registered raw hashes, identity/path, a check for all pages, an unambiguous correction trace, every checked text block, visible uncertainties, coverage and direct PDF page references. A quotation additionally requires current version hashes, a checked text anchor and verbatim re-finding there. Supplements are checked against the page check, the manifest and any saved copy, and a quotation in a supplement requires the supplement's version. For a text layer package it is checked that the raw text is the PDF's text layer. Changed page text cannot be hidden just by correcting the reading manifest's hash.

The validator cannot prove that the reviewer actually saw the page, or assess the strength of the research. An agent must perform and describe the check. A `source-extract-v1` edition has no page check, so these checks do not approve its quality.


## Approved source form in the tools

New PDF publishing writes `source-extract-v3`: the source's checked words and tables, ordinary PDF page references and short concrete caveats. No visible technical codes or historical address lists. The exact text blocks and their positions are in the version folder's `reading-manifest.json`. The same checked text gives both Markdown and a `Reading-edition.txt` without front matter. The bank's Markdown note keeps the system's front matter with its stable id, properties and model trace; it is not part of the text export.

The validator checks block positions, order, original, raw layers, correction trace, page check, coverage and the clean text export together. A reading edition in any format other than `source-extract-v1` (no page check) and `source-extract-v3` (page check) is an error. Saved snapshots of earlier editions are history: they stay byte for byte as they were and are not checked as reading editions.

`citation_refs.py --reading <bank path> --quote "<verbatim quote>"` finds an unambiguous checked text location without requiring the agent to read visible block ids. The result contains the internal version binding and a readable link to the PDF page. The exact quotation goes in `text_citations`; a link to a whole page alone is not an exact quotation approval. Block links are moved only on verbatim, unambiguous re-finding. History and protected notes are kept; doubt is reported.

### Short source note and separate history

The agent delivers a short, actually read source description in a separate Markdown file without front matter and with the existing title. Mandatory sections are `## Citation`, `## Read the source` and `## Assessment and caveats`; a short summary, the owner's documented reasoning and links to existing statements can be added. The history link is added by the tool. New summaries or owner statements are not generated automatically.

For PDF publishing, `--source-note <short-source-note.md>` is used together with the usual raw package, control and actor details. For an already clean PDF or an existing non-PDF reading edition:

```text
python3 00-System/scripts/prepare_sources.py --publish-form --source "<source title>" --source-note <short-source-note.md> --actor <actor.json> --date <YYYY-MM-DD>
python3 00-System/scripts/prepare_sources.py --publish-form --source "<source title>" --source-note <short-source-note.md> --actor <actor.json> --date <YYYY-MM-DD> --apply
```

The full previous source note is kept under `Historical-notes/`, with both readable history and an exact byte snapshot. Title, id, bibliography, origins, earlier model traces and subject-matter statuses are kept. For non-PDF, the form step only removes the block syntax of `source-extract-v1` and makes a hash-bound clean export; it does not improve the raw extraction's words or coverage. If a non-PDF has active block links, the change is refused before writing until they are resolved. Deficient XML/X/transcription content still requires an actual text check. The extraction for X posts and JATS XML (`00-System/scripts/source_formats.py`) is run with `--extract --refresh` before the form step; it removes platform elements and includes tables, figure captions and references, but is no new text check.

### Shared table building block

`00-System/scripts/source_tables.py --input <read-tables.json> --output <new-text.md>` turns table data read under control into Markdown. The JSON contains `tables`, each with `title`, `columns`, `rows` and `notes`; all cells are strings, numbers too. Wide tables are by default split into at most five columns with a repeated row label (`--max-columns` can be changed). Empty cell, zero, sign, decimals and notes are kept apart. Uneven cell counts and numeric JSON values are refused. Existing output is not overwritten.

The building block does not read the PDF itself, does not guess diagram values and is not an approval. The agent checks numbers and groups against the original and enters the resulting Markdown into the hash-bound correction trace before publishing. The requirements for full table/figure checking still apply.
