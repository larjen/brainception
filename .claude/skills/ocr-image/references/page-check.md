# Page check of a PDF

This is a synthetic schema example, not documentation of a real source. Replace hash, raw text, changes and check details with material that has actually been reviewed. The JSON is an object with the page number as key. The raw text hash applies to the exact text chosen as the basis (native or Tesseract), not to the whole JSON file.

Raw text in the example:

```text
Page header
Not 15, but −1.5 %.
Footnote: n=63.
```

```json
{
  "1": {
    "source_sha256": "ba9a9bd53f31729bcb96ea4e84d97756a0408a02d89ff4f1aea3fe5638caef25",
    "raw_text_sha256": "e4535e925a336b9de1d54f2514eb28cde27aa27d305051d63a8c6171cb5220e6",
    "page": 1,
    "reviewer": "Named reviewer",
    "date": "2026-11-02",
    "status": "checked",
    "issues": [],
    "changes": [
      {
        "before": "Page header\n",
        "after": "",
        "reason": "Repeated page header, kept once as metadata; the footnote stays."
      }
    ],
    "preserved_metadata": [
      "Page header"
    ],
    "reading_sha256": "a4a63ad3054fe492d928ebca32e87acf9b26ae52f5d24f1ffd01b714f1189177"
  }
}
```

`changes` are applied in order. Each `before` must occur exactly once in the current text. A full reconstruction can also be recorded as the whole page's before/after with an explanation of columns, figures and tables. `reading_sha256` applies to the resulting UTF-8 text before HTML escaping in the Markdown file, with no spaces or line breaks trimmed. For a PDF's page check the corrections are not applied and the hash is not computed by hand: write the decisions per page as a specification and let `python3 00-System/scripts/apply_page_check.py` apply them, compute the hash and write the check file; see prepare-source, step 3. For a single image outside a raw package the hash can be computed with `pdf_contract.digest` in the chosen Python environment.

The reviewer uses `partly-checked` and concrete `issues` when only samples or parts of the page have been reviewed. `checked` and an empty list of remaining points require an actual verbatim and structural review of the whole page. No machine metric gives this approval. Date and reviewer are required; add the actual agent/model and `unknown` for an unknown version/id.

Technical addresses and preserved print information must be kept out of the visible reading text, while they are still kept in the documentation; see [PDF source text](../../../../00-System/PDF%20source%20text.md). Unique information and footnotes that carry content are kept in place. The figure's text can be rebuilt, but the visible PDF page must still be directly accessible.


## Docling in the bank

`pdf_docling.py` creates `reviews-template.json` for all PDF pages. Its `raw_file` is the untouched `docling-pages/NNN-reading.txt`; `reading_file` is `docling-pages/NNN-checked.txt`. The template cannot be published unchanged. The template sets `image_needed` with the reason when the page must be seen as an image. The reviewer gives `seen_as` (`image` or `text`), actual agent/model, `observations`, date, status, concrete remaining points and replayable corrections under the same contract as above, in a specification that `apply_page_check.py` turns into the check file; the template is not edited by hand. An unknown version/model id is given as `unknown`.

`reading_sha256` applies to exactly the whole corrected UTF-8 page text, including line breaks. The checked file is written by the publishing program; the raw file is never edited. Metadata from page headers/footers is read from the PDF and stored once. Pages without text also require an actual check, not automatic approval.

At publication, the check file is compared with the registered original and all raw hashes. `validate.py` replays the corrections and compares each text block with the reading edition. If the input changes, earlier approvals can no longer be used as current. Publication and quotes: see prepare-source. The machine check cannot verify the visual act of reading itself.

When the raw text is completely empty, one whole-page reconstruction can use an empty before and the text read from the page as after. It is only unambiguous when the current raw text is actually empty, and it requires the same page/original hash, a reason and a visual check. An empty before is not used as a general insertion rule.
