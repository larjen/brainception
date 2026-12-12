---
name: shrink-pdf
description: Shrink large PDF copies of online sources without changing text or page count, and record the replacement in the source note and the register of shrunk attachments. Use when the owner wants to shrink or compress PDFs, or when new PDFs take up a lot of space.
---

# Shrink PDF copies

The rule is in [Agent instructions](../../../00-System/Agent%20instructions.md) item 4 and the procedure in [Workflows](../../../00-System/Workflows.md) under "Shrinking PDF copies". Read them; this guide describes only the tool.

## Contract

| | |
| --- | --- |
| Kind | block |
| Takes | a PDF copy of an online source in `Source-material/` |
| Delivers | a smaller PDF with the same text and page count, recorded in `03-Bank/curation/shrunk-attachments.json` and the source note |
| Object types | `source` |
| Uses | `prepare-source`, `manage-packages`, `write-log`, `log-improvement` |
| Needs the owner's yes | no; in a bank without Git, yes (the original is then not kept anywhere) |
| Runs without the owner | no |

## Setup

Shrinking runs with the role `pdf` (the package `pdf-light`), the OCR comparison with the role `ocr` (the package `pdf-full`); the two environments must not be mixed. A missing package is offered and added as [manage-packages](../manage-packages/SKILL.md) says. Without `pdf-full`, a file whose trial run shows `image_pages` is not shrunk, because the image text cannot be compared. Check with `python3 00-System/scripts/local_env.py --status`, and run with `python3 00-System/scripts/local_env.py --run pdf -- 00-System/scripts/shrink_pdf.py …` and `--run ocr -- 00-System/scripts/shrink_image_text.py …`. Candidates and reports go in `.local/work/shrink/`. Packages are installed only within the owner's permission. No particular home folder, shell or interpreter path is required. Use the shared Python programs, not the operating system's own PDF filters.

## Running

1. Trial run. It changes nothing and shows candidates with size before and after.
   - **One source being ingested:** give the new file as argument: `python3 00-System/scripts/local_env.py --run pdf -- 00-System/scripts/shrink_pdf.py "10-Sources/<heading> — <short-id>/Source-material/<file>.pdf"`. It takes seconds.
   - **A collected clean-up:** only then run it without a file, `python3 00-System/scripts/local_env.py --run pdf -- 00-System/scripts/shrink_pdf.py`, which goes through every registered material folder and takes minutes.
   Why: a check is limited to what the change can affect (Agent instructions point 15); the whole bank is not traversed to assess one new file.
2. Review the candidates. File names must be accurate in the form `<publisher>-<short-title>.pdf`; read the publisher from the source's `url` or the source note.
3. **Image text before replacement.** pypdf sees only the text layer; text inside re-encoded images can become harder to read. The trial run shows `image_pages`, i.e. the pages where an image is re-encoded. If the file has such pages:
   - Write the candidate in `.local/`: `python3 00-System/scripts/local_env.py --run pdf -- 00-System/scripts/shrink_pdf.py <file>.pdf --candidate .local/work/shrink`.
   - Compare in the OCR environment: `python3 00-System/scripts/local_env.py --run ocr -- 00-System/scripts/shrink_image_text.py --manifest .local/work/shrink/<id>-candidate.json --engine rapidocr --models <RapidOCR models> --output .local/work/shrink/<id>-image-text.json`. RapidOCR's models come with the package in `venv-docling`; Tesseract uses `.local/models/tessdata`. Each affected page is rendered before and after and read with the same engine; the requirement is an identical word sequence.
   - **Two OCR engines:** if RapidOCR differs, also run `--engine tesseract` with its own report, and give both to `shrink_pdf.py` with `--image-text` twice. One passed report is enough, and the source note's `image_text_check` names the engine that passed. Never choose an engine in advance based on what gives the desired outcome; both reports are kept.
   - If a page differs, do not shrink the file. The OCR report is no approval of the source's words.
   - **Large JPEG photos.** JPEG images (DCTDecode) over 2000 px on the longest side are scaled down to at most 2000 px and re-encoded as JPEG quality 85; the trial run shows them as `jpegs_downscaled`. The candidate folder gets each original image as `<id>-candidate-jpeg-<object>.jpg`, and `shrink_image_text.py` reads the image on its own: if OCR finds a word with a letter or digit, the image is `carries text`, and the file is kept unshrunk. The pages with the image must also have identical OCR and a rendering that differs by at most 5 (0–255) on average, so that e.g. wrong CMYK colours are rejected. Images with a mask, `/Decode` or anything other than 8 bits are not touched. The replacement is rejected if the report does not have every JPEG image with `no text` and the same SHA-256.
4. Replace one file at a time with a new name: `python3 00-System/scripts/local_env.py --run pdf -- 00-System/scripts/shrink_pdf.py 10-Sources/<heading> — <short-id>/Source-material/<file>.pdf --apply --image-text <report.json> --name <publisher>-<short-title>.pdf`. Without `--name` the name is kept. The replacement is rejected if the report is missing, applies to another original or candidate, lacks a page or has a difference. Files without re-encoded images on their pages need no report. The result is recorded as `image_text_check` in `processing` and in `03-Bank/curation/shrunk-attachments.json`.
5. Search the affected source notes for text saying that the copy is unchanged, and fix it.
6. If the source has a text note in the source's `Reading-edition.md`, carry out a new Docling raw package, page check and version-preserving publication following [prepare-source](../prepare-source/SKILL.md). Checks from before the byte change cannot be reused just by replacing a hash. The old edition is kept as history; active citations are updated by verbatim re-finding or marked for re-check.
7. Run `python3 00-System/scripts/validate.py --changed` (it switches to a full check itself when `03-Bank/curation/shrunk-attachments.json` has changed), log with the skill `write-log` and commit as a bounded change.

Text, fonts, text layers and page count never change; only image streams are re-encoded. The script itself skips files that are already shrunk, files without a source note (own documents), a material that already has `processing` in its source note (a PDF split off an issue, an image wrapper), files that do not become at least 20 % and 100 kB smaller, and files where text or page count differ. It updates `path`, `sha256`, `bytes` and `processing` (with `original_sha256` and a method that mentions the JPEG downscaling when it is used) in the source note, wikilinks on renaming, and `03-Bank/curation/shrunk-attachments.json`. The Git history is not touched. In a bank without Git the original is not kept anywhere, only its hash and the source's `url`, so `--apply` there needs `--without-history`, given only after the owner has been told so and said yes.

Never skip the check and never shrink an already shrunk file again: the register records only one replacement per original.

## Improvements

Record gaps and errors, including your own, with `log-improvement`.
