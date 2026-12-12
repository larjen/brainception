#!/usr/bin/env python3
"""Split a source's pages off a larger PDF as a derived PDF.

Used when a received PDF is a whole journal issue or a collection and only some pages are the source. The original
is not touched and is kept as material. The derived PDF gets the pages unchanged (pikepdf copies the page objects), and
the tool checks that the text layer per page is identical with the original's. The result is a material entry with
`processing`, which is written into the source note's `materials` next to the original; the derived PDF is prepared
with prepare-source.

  python3 00-System/scripts/local_env.py --run pdf -- 00-System/scripts/split_pages.py <original.pdf> --pages 13-19 --out <derived.pdf> --date YYYY-MM-DD [--apply]

Without --apply, it only shows what would be written.
"""
import argparse, datetime, hashlib, json, sys
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language


def page_list(spec, how_many):
    chosen = []
    for part in spec.split(','):
        a, _, b = part.strip().partition('-')
        start, end = int(a), int(b or a)
        if not 1 <= start <= end <= how_many:
            raise ValueError(f'the page range {part.strip()} is outside 1–{how_many}')
        chosen.extend(range(start, end + 1))
    if len(set(chosen)) != len(chosen):
        raise ValueError('the same page is selected twice')
    return chosen


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def split_out(original, spec, result_out, date_text, apply=False, root=None):
    import pikepdf
    from pypdf import PdfReader
    import pdf_limits; pdf_limits.raise_parsing_limit()
    datetime.date.fromisoformat(date_text)
    original, result_out = Path(original), Path(result_out)
    if result_out.exists():
        raise ValueError(f'{result_out} already exists')
    with pikepdf.open(original) as pdf:
        chosen = page_list(spec, len(pdf.pages))
        new_item = pikepdf.new()
        for n in chosen:
            new_item.pages.append(pdf.pages[n - 1])
        if not apply:
            return dict(pages=chosen, out=str(result_out), apply=False)
        result_out.parent.mkdir(parents=True, exist_ok=True)
        new_item.save(result_out)
    orig_text = PdfReader(str(original)).pages
    new_text = PdfReader(str(result_out)).pages
    for i, n in enumerate(chosen):
        if (orig_text[n - 1].extract_text() or '') != (new_text[i].extract_text() or ''):
            result_out.unlink()
            raise ValueError(f'the text layer on page {n} changed when split off; nothing was saved')
    root = Path(root or Path(__file__).resolve().parents[2])
    rel = lambda p: str(Path(p).resolve().relative_to(root.resolve())) if Path(p).resolve().is_relative_to(root.resolve()) else str(p)
    interval = spec.replace(' ', '')
    name_list = bank_schema.names(root)
    return dict(kind=term('original-file'), path=rel(result_out), sha256=sha(result_out), bytes=result_out.stat().st_size, processing=dict(
        method=name_list.text('split_pages_method', pages=interval, version=pikepdf.__version__),
        date=date_text, text_check=name_list.text('split_pages_text_check'), pages=interval,
        original_path=rel(original), original_sha256=sha(original), original_bytes=original.stat().st_size))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('original')
    ap.add_argument('--pages', required=True, help='for example 13-19 or 3,5-7 (PDF pages, 1-based)')
    ap.add_argument('--out', required=True)
    ap.add_argument('--date', required=True)
    ap.add_argument('--apply', action='store_true')
    a = ap.parse_args()
    try:
        print(json.dumps(split_out(a.original, a.pages, a.out, a.date, a.apply), ensure_ascii=False, indent=1))
    except (ValueError, OSError) as problems_found:
        sys.exit(f'split_pages: {problems_found}')


if __name__ == '__main__':
    main()
