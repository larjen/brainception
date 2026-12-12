#!/usr/bin/env python3
"""Apply a page-check specification to a raw package and write the finished page-check file.

The raw package and its hashes are not touched, and nothing is written in the bank. The program reads the review file
from pdf_postprocess.py (or reviews-template.json on the text layer route) and one or more specification files, in
which the agent says per page what was decided on the page: which machine proposals are dropped, its own corrections,
how the page was seen, the observations, the status and the open items. It then

  - checks that the raw text is the one the review file was made from,
  - applies the kept machine proposals and then the agent's corrections in order, and refuses a correction whose
    before-text is not found exactly once in the current text (it says how often it was found, and whether it would
    be found if a hard space, a soft hyphen or a line break were read as written in the before-text),
  - computes reading_sha256 from the exact corrected text, without trimming spaces or line breaks,
  - runs the same contract as publication on each page (pdf_three_layers.apply_review and pdf_contract.seen_errors),
  - writes the page-check file for --publish-pdf and the corrected text of each page, so the result can be read.

Nothing is written when one page fails; every error is listed. Publication checks everything again.

A dropped machine proposal can stand behind a find the page comparison counted as solved (the review file's
postprocessing.page_compare.solved_by_suggestions). When the proposal's before-text still stands in the corrected
text, the find is open again: the result names it under `warnings` and in the page's `reopened_finds`. Correct
the word by the page image, or write it in `issues`; a find that an item names is not repeated.

A specification file is JSON. `common` holds fields for every page in the file; `pages` holds one entry per page:

  {
   "common": {"reviewer": "…", "date": "YYYY-MM-DD", "agent": "…", "model": "…", "model_version": "…", "model_id": "…"},
   "pages": {
    "3": {
     "seen_as": "<image or text, in the bank's words>",
     "observations": ["what was actually reviewed on this page"],
     "status": "<checked or partly-checked, in the bank's words>",
     "issues": [],
     "drop_suggestions": [2, "exact before-text of a machine proposal"],
     "changes": [{"before": "…", "after": "…", "reason": "…"}],
     "preserved_metadata": ["a print line removed from the text"],
     "drop_metadata": ["a line of the template's metadata that must not be kept"]
    }
   }
  }

  seen_as, observations, status  required; the values are the ones the page check uses.
  issues             the page's open items. They replace the review file's items: a machine item that is settled is
                     left out, one that still stands is written here in the agent's words. Default: none.
  drop_suggestions   machine proposals from the review file that are not applied: a number (the proposal's position in
                     the review file's `changes`, from 1), the proposal's exact before-text, or "all".
  changes            the agent's own corrections, applied in order after the kept machine proposals.
  whole_page         {"after": "…", "reason": "…"}: the whole raw text is replaced by `after` (a rebuilt page with
                     columns, figures or tables). Every machine proposal is dropped; `changes` are applied afterwards.
  preserved_metadata lines added to the review file's preserved metadata; drop_metadata removes lines from it
                     (exact text, or "all"), for example a stamp with another person's data.
  supplements        checked supplements from the web edition, as publication takes them.
  reviewer, date, agent, model, model_version, model_id   per page, or once in `common`; --actor and --date fill in
                     what the specification leaves out.

  python3 00-System/scripts/apply_page_check.py <raw package> --reviews <check.json> --spec <spec.json> [<spec.json> …] \\
      --actor <actor.json> --date <YYYY-MM-DD> --out <page-check.json>
  python3 00-System/scripts/apply_page_check.py <raw package> --reviews <check.json> --spec <my-pages.json> --partial \\
      [--pages-dir <folder>]

Without --partial every page of the package must have a specification. --partial tries only the pages in the given
files, for example when several agents review a share of the pages each; it writes no page-check file. With --pdf
<original.pdf> a full run also runs publication's page comparison (needs pypdfium2: the pdf or docling role in local_env.py)
and lists what publication would refuse.

Standard library and PyYAML, apart from --pdf.
"""
import argparse
import json
import re
import sys
from pathlib import Path

from bank_schema import term  # values and keys in the bank's language
from pdf_contract import inside, read_json, seen_errors, supplement_blocks, TEXT_LAYER_FORMAT
from pdf_three_layers import apply_review
from text_check import digest

IDENTITY = ('reviewer', 'date', 'agent', 'model', 'model_version', 'model_id')
PAGE_FIELDS = set(IDENTITY) | {'seen_as', 'observations', 'status', 'issues', 'drop_suggestions', 'changes', 'whole_page',
                               'preserved_metadata', 'drop_metadata', 'supplements'}
# Characters a before-text is often written without, although the raw text has them.
LOOKALIKES = ((' ', ' ', 'a hard space (U+00A0)'), ('­', '', 'a soft hyphen (U+00AD)'),
              (' ', ' ', 'a narrow hard space (U+202F)'), ('\r\n', '\n', 'a Windows line break'))


WORD = re.compile(r'[^\W\d_]{4,}')  # a word long enough to tie a proposal to a comparison find


def reopened_finds(base, dropped, text, issues):
    """Comparison finds that a dropped machine proposal had solved and that are open again.

    The find is tied to the proposal by a word of the proposal's before-text standing in the find's text. It counts as
    open only while that before-text still stands in the corrected text, and it is not repeated when an item names it."""
    solved = ((base.get('postprocessing') or {}).get('page_compare') or {}).get('solved_by_suggestions') or []
    found = []
    for entry in solved:
        if not isinstance(entry, str) or any(entry in issue for issue in issues):
            continue
        for change in dropped:
            before = change.get('before')
            if not isinstance(before, str) or not before or before not in text:
                continue
            words = {w.casefold() for w in WORD.findall(before)}
            if words & {w.casefold() for w in WORD.findall(entry)} and not any(
                    w in issue.casefold() for issue in issues for w in words):
                found.append(dict(find=entry, dropped_before=before[:80], dropped_after=str(change.get('after'))[:80]))
                break
    return found


class SpecError(ValueError):
    """An error in a specification or in how it meets the raw package."""


def load_specs(paths):
    """{page number (str): page specification with the file's common fields filled in}. A page in two files is an error."""
    pages = {}
    for path in paths:
        data = read_json(path)
        if not isinstance(data, dict) or not isinstance(data.get('pages'), dict) or set(data) - {'common', 'pages'}:
            raise SpecError(f'{path}: a specification file is an object with "pages" and optionally "common"')
        common = data.get('common') or {}
        if not isinstance(common, dict) or set(common) - set(IDENTITY):
            raise SpecError(f'{path}: "common" takes only ' + ', '.join(IDENTITY))
        for key, spec in data['pages'].items():
            if not key.isdigit() or str(int(key)) != key or not isinstance(spec, dict):
                raise SpecError(f'{path}: the page key "{key}" must be a page number with an object')
            if key in pages:
                raise SpecError(f'{path}: page {key} is in more than one specification file')
            unknown = set(spec) - PAGE_FIELDS
            if unknown:
                raise SpecError(f'{path}: page {key} has unknown fields: ' + ', '.join(sorted(unknown)))
            pages[key] = dict(common, **spec)
    return pages


def _text_list(value, page, field):
    if not isinstance(value, list) or any(not isinstance(x, str) or not x.strip() for x in value):
        raise SpecError(f'Page {page}: {field} must be a list of non-empty texts')
    return list(value)


def kept_suggestions(suggestions, drop, page):
    """The machine proposals that stay, in order. Each selector must point to exactly one proposal."""
    if drop == 'all':
        return []
    if not isinstance(drop, list):
        raise SpecError(f'Page {page}: drop_suggestions must be a list or "all"')
    gone = set()
    for selector in drop:
        if type(selector) is int:
            hits = [selector - 1] if 1 <= selector <= len(suggestions) else []
        elif isinstance(selector, str):
            hits = [i for i, c in enumerate(suggestions) if c.get('before') == selector]
        else:
            raise SpecError(f'Page {page}: drop_suggestions takes numbers and before-texts')
        if len(hits) != 1:
            raise SpecError(f'Page {page}: drop_suggestions {selector!r} points to {len(hits)} machine proposals; '
                            f'the review file has {len(suggestions)}')
        if hits[0] in gone:
            raise SpecError(f'Page {page}: drop_suggestions {selector!r} names a proposal that is already dropped')
        gone.add(hits[0])
    return [c for i, c in enumerate(suggestions) if i not in gone]


def _hint(text, before):
    """Why a before-text was not found, when the reason is a character that looks like another."""
    for char, plain, name in LOOKALIKES:
        if char in text and char not in before and text.replace(char, plain).count(before) == 1:
            return f'; the raw text has {name} there, so write that character in the before-text'
        if char in before and char not in text and text.count(before.replace(char, plain)) == 1:
            return f'; the before-text has {name}, which the raw text does not have there'
    return ''


def apply_changes(text, changes, page):
    """The text after the changes in order; each before-text must stand exactly once in the current text."""
    for number, change in enumerate(changes, 1):
        if not isinstance(change, dict):
            raise SpecError(f'Page {page}, change {number}: must be an object with before, after and reason')
        before, after, reason = change.get('before'), change.get('after'), change.get('reason')
        if not isinstance(before, str) or not isinstance(after, str) or not isinstance(reason, str) or not reason.strip():
            raise SpecError(f'Page {page}, change {number}: before, after and a reason are required')
        if before == '':
            if text != '':
                raise SpecError(f'Page {page}, change {number}: an empty before-text is only for a page whose text is empty')
        elif text.count(before) != 1:
            raise SpecError(f'Page {page}, change {number}: the before-text stands {text.count(before)} times in the current '
                            f'text, not exactly once: {before[:80]!r}' + (_hint(text, before) if before not in text else
                            '; give more of the surrounding text'))
        text = text.replace(before, after, 1)
    return text


def page_review(bundle, base, spec, page, source_sha256):
    """(finished review, corrected text, counts) for one page. base is the page's entry in the review file."""
    if not isinstance(base, dict) or not isinstance(base.get('raw_file'), str):
        raise SpecError(f'Page {page}: the review file has no entry with raw_file for the page')
    raw = inside(bundle, base['raw_file']).read_text(encoding='utf-8')
    if base.get('source_sha256') != source_sha256 or base.get('raw_text_sha256') != digest(raw) or base.get('page') != page:
        raise SpecError(f'Page {page}: the review file was not made from this raw package (source, raw text or page differs)')
    suggestions = base.get('changes') or []
    whole = spec.get('whole_page')
    if whole is not None:
        if not isinstance(whole, dict) or set(whole) != {'after', 'reason'}:
            raise SpecError(f'Page {page}: whole_page takes after and reason')
        if spec.get('drop_suggestions', 'all') != 'all':
            raise SpecError(f'Page {page}: whole_page drops every machine proposal; leave drop_suggestions out')
        kept, own = [], [dict(before=raw, after=whole['after'], reason=whole['reason'])]
    else:
        kept, own = kept_suggestions(suggestions, spec.get('drop_suggestions', []), page), []
    if not isinstance(spec.get('changes', []), list):
        raise SpecError(f'Page {page}: changes must be a list')
    own += spec.get('changes', [])
    text = apply_changes(raw, kept + own, page)
    review = dict(base)
    for field in IDENTITY:
        if not isinstance(spec.get(field), str) or not spec[field].strip():
            raise SpecError(f'Page {page}: {field} is missing; give it in the specification, in "common" or with --actor and --date')
        review[field] = spec[field]
    for field in ('seen_as', 'status'):
        if not isinstance(spec.get(field), str):
            raise SpecError(f'Page {page}: {field} is missing')
        review[field] = spec[field]
    if base.get('transcription') is not None:
        # A page without a usable text layer in a package made without Docling: the text is the agent's transcription
        # from the page image, and the page says who made it, with which model and when.
        if review['seen_as'] != term('image'):
            raise SpecError(f'Page {page}: the page has no usable text layer and is transcribed from the page image; set seen_as to ' + term('image'))
        review['transcription'] = dict(base['transcription'], **{field: review[field] for field in ('agent', 'model', 'model_id', 'date')})
    review['observations'] = _text_list(spec.get('observations'), page, 'observations')
    if not review['observations']:
        raise SpecError(f'Page {page}: describe what was actually reviewed in observations')
    review['issues'] = _text_list(spec.get('issues', []), page, 'issues')
    metadata = [x for x in base.get('preserved_metadata') or []]
    drop = spec.get('drop_metadata', [])
    if drop == 'all':
        metadata = []
    else:
        for line in _text_list(drop, page, 'drop_metadata'):
            if line not in metadata:
                raise SpecError(f'Page {page}: drop_metadata names a line that is not in the review file\'s preserved metadata')
            metadata = [x for x in metadata if x != line]
    for line in _text_list(spec.get('preserved_metadata', []), page, 'preserved_metadata'):
        if line not in metadata:
            metadata.append(line)
    review['preserved_metadata'] = metadata
    if 'supplements' in spec:
        review['supplements'] = spec['supplements']
    review['changes'] = kept + own
    review['reading_sha256'] = digest(text)
    try:  # the same contract as publication and the validator
        apply_review(raw, review, source_sha256, digest(raw), page)
        supplement_blocks(text, review)
    except ValueError as error:
        raise SpecError(f'Page {page}: {error}') from None
    counts = dict(kept_suggestions=len(kept), dropped_suggestions=len(suggestions) - len(kept), own_changes=len(own),
                  machine_items_replaced=len(base.get('issues') or []))
    reopened = reopened_finds(base, [c for c in suggestions if c not in kept], text, review['issues'])
    if reopened:
        counts['reopened_finds'] = reopened
    return review, text, raw, counts


def apply_specs(bundle, reviews_path, spec_paths, actor=None, date=None, reviewer=None, partial=False):
    """(reviews, {page: corrected text}, {page: counts}, errors). With partial only the specified pages are returned."""
    bundle = Path(bundle).resolve()
    bm = read_json(bundle / 'bundle.json')
    if (bundle / 'failure.json').exists() or type(bm.get('total_pages')) is not int or bm['total_pages'] < 1:
        raise SpecError('A finished raw package is missing')
    base = read_json(reviews_path)
    specs = load_specs(spec_paths)
    wanted = {str(p) for p in range(1, bm['total_pages'] + 1)}
    if set(specs) - wanted:
        raise SpecError('The specification has pages the package does not have: ' + ', '.join(sorted(set(specs) - wanted, key=int)))
    if not partial and set(specs) != wanted:
        raise SpecError('A specification is missing for page ' + ', '.join(sorted(wanted - set(specs), key=int))
                        + '; use --partial to try some of the pages')
    defaults = {k: actor[k] for k in ('agent', 'model', 'model_version', 'model_id') if actor and isinstance(actor.get(k), str)}
    if date:
        defaults['date'] = date
    if reviewer or defaults.get('agent'):
        defaults['reviewer'] = reviewer or defaults['agent']
    reviews, texts, raws, counts, errors = {}, {}, {}, {}, []
    for key in sorted(specs, key=int):
        try:
            reviews[key], texts[key], raws[key], counts[key] = page_review(
                bundle, base.get(key), dict(defaults, **specs[key]), int(key), bm['source_sha256'])
        except (SpecError, ValueError, OSError) as error:
            errors.append(str(error))
    if not errors:
        errors += seen_errors(reviews, raws)
    return reviews, texts, counts, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('bundle', type=Path, help='the raw package from prepare_sources.py --extract')
    parser.add_argument('--reviews', required=True, type=Path, help='the review file from pdf_postprocess.py, or reviews-template.json')
    parser.add_argument('--spec', required=True, type=Path, nargs='+', help='one or more specification files')
    parser.add_argument('--out', type=Path, help='the finished page-check file; an existing file is not overwritten without --overwrite')
    parser.add_argument('--overwrite', action='store_true', help='replace an earlier result of this program')
    parser.add_argument('--pages-dir', type=Path, help='folder for the corrected page texts; default beside --out')
    parser.add_argument('--partial', action='store_true', help='try only the pages in the specification; no page-check file is written')
    parser.add_argument('--actor', type=Path, help='actor file from traces.py: agent and model for pages that do not state them')
    parser.add_argument('--date', help='review date YYYY-MM-DD for pages that do not state one')
    parser.add_argument('--reviewer', help='reviewer for pages that do not state one; default is the actor\'s agent')
    parser.add_argument('--pdf', type=Path, help='the preserved PDF original: also run publication\'s page comparison (full run only)')
    args = parser.parse_args()
    if args.partial and (args.out or args.pdf):
        parser.error('--partial writes no page-check file and runs no page comparison; leave out --out and --pdf')
    if not args.partial and not args.out:
        parser.error('give --out for the page-check file, or --partial to try some of the pages')
    if args.out and args.out.exists() and not args.overwrite:
        parser.error(f'{args.out} exists; use --overwrite to replace an earlier result')
    try:
        reviews, texts, counts, errors = apply_specs(args.bundle, args.reviews, args.spec,
            read_json(args.actor) if args.actor else None, args.date, args.reviewer, args.partial)
        if not errors and args.pdf:
            from pdf_publish import comparison_errors
            bundle = args.bundle.resolve()
            errors += comparison_errors(bundle, args.pdf, reviews, len(reviews), {int(k): v for k, v in texts.items()},
                                        read_json(bundle / 'bundle.json').get('format') == TEXT_LAYER_FORMAT)
    except (SpecError, ValueError, OSError, json.JSONDecodeError) as error:
        errors = [str(error)]
    if errors:
        print(json.dumps(dict(ok=False, errors=errors), ensure_ascii=False, indent=2))
        sys.exit(1)
    pages_dir = args.pages_dir or (args.out.with_name(args.out.stem + '-pages') if args.out else None)
    files = {}
    if pages_dir:
        for key, text in texts.items():
            files[key] = pages_dir / (f'{int(key):03d}' + term('-checked.txt'))
        pages_dir.mkdir(parents=True, exist_ok=True)
        for key, path in files.items():
            path.write_bytes(texts[key].encode('utf-8'))  # exact text; the hash is computed from these bytes
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open('w' if args.overwrite else 'x', encoding='utf-8') as stream:
            json.dump(reviews, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
    warnings = [f'Page {key}: the dropped machine proposal {r["dropped_before"]!r} stood behind the comparison find '
                f'{r["find"]!r}, and its before-text still stands in the text. The find is open again: correct the word by '
                'the page image, or write it in issues.'
                for key in sorted(counts, key=int) for r in counts[key].get('reopened_finds', [])]
    print(json.dumps(dict(ok=True, partial=args.partial, out=str(args.out) if args.out else None, warnings=warnings,
        pages={key: dict(status=reviews[key]['status'], seen_as=reviews[key]['seen_as'], open_items=len(reviews[key]['issues']),
                         reading_sha256=reviews[key]['reading_sha256'], text_file=str(files[key]) if key in files else None,
                         **counts[key]) for key in sorted(reviews, key=int)}), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
