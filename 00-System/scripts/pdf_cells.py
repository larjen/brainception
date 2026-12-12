"""Coordinate-based extraction of table cells and words from one PDF page.

For tables that Docling reads as unordered cells, especially rotated tables. The program changes no
file in the bank and makes no page review; the result is a draft that the agent checks against the
page image before using it in a correction.

  # 1. Find the boundaries: the words on the page with coordinates (PDF points, bottom left corner is 0,0)
  python3 00-System/scripts/local_env.py --run docling -- 00-System/scripts/pdf_cells.py <pdf> --page 7 --words
  # 2. Extract the cells between the boundaries
  python3 00-System/scripts/local_env.py --run docling -- 00-System/scripts/pdf_cells.py <pdf> --page 7 --columns 72,180,320,540 --rows 700,640,580,500
  python3 00-System/scripts/local_env.py --run docling -- 00-System/scripts/pdf_cells.py <pdf> --page 7 --rotated --columns 90,250,420 --row-names "Price|Quality|Delivery" --end 760

Upright table: --columns are x boundaries from the left, --rows are y boundaries from the top (descending).
Rotated table (--rotated, read with the page turned 90° counter-clockwise): --columns are y boundaries from the
bottom, the rows follow x from the left. Instead of --rows, --row-names can find each row's start at the
first occurrence of the row name; --end is the last boundary. Line breaks in a cell become spaces. Soft hyphens
at line breaks are reported in "hyphens", so the agent decides them on the page image; they are not removed
silently. Needs pypdfium2 (the pdf, docling or ocr role).
"""
from bank_schema import term  # values and keys in the bank's language
import argparse
import json
import re
from pathlib import Path

SOFT = '\x02\ufffe\u00ad'


def words_with_coordinates(textpage):
    """Words with bounds (left, bottom, right, top) from the character boxes."""
    words, cur, box = [], '', None
    n = textpage.count_chars()
    for i in range(n):
        ch = textpage.get_text_range(i, 1)
        if not ch or ch.isspace() or ch in SOFT:
            if cur:
                words.append(dict(word=cur, bounds=[round(v, 1) for v in box]))
            cur, box = '', None
            continue
        b = textpage.get_charbox(i)
        cur += ch
        box = list(b) if box is None else [min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3])]
    if cur:
        words.append(dict(word=cur, bounds=[round(v, 1) for v in box]))
    return words


def clean(s, messages):
    s = s.replace('\r\n', '\n').replace('\r', '\n')
    for m in re.finditer(r'(\w+)[' + SOFT + r'-]\n(\w+)', s):
        messages.append(f'{m.group(1)}-|{m.group(2)}')
    s = re.sub(r'[' + SOFT + r']\n?', '\u00ad', s)
    s = s.replace('\n', ' ')
    return re.sub(r' +', ' ', s).strip()


def row_boundaries(textpage, name_list, end_at, rotated):
    text_value = textpage.get_text_range()
    boundaries, pos = [], 0
    for name_text in name_list:
        k = text_value.find(name_text, pos)
        if k < 0:
            raise ValueError('The row name is not on the page: ' + name_text)
        b = textpage.get_charbox(k)
        boundaries.append(b[0] - 2.0 if rotated else b[3] + 2.0)
        pos = k + len(name_text)
    return boundaries + [end_at]


def table_cells(textpage, column_bounds, row_list, rotated):
    messages, rows = [], []
    for r in range(len(row_list) - 1):
        row = []
        for c in range(len(column_bounds) - 1):
            if rotated:
                s = textpage.get_text_bounded(left=row_list[r], right=row_list[r + 1], bottom=column_bounds[c], top=column_bounds[c + 1])
            else:
                s = textpage.get_text_bounded(left=column_bounds[c], right=column_bounds[c + 1], bottom=row_list[r + 1], top=row_list[r])
            row.append(clean(s, messages))
        rows.append(row)
    return rows, messages


def markdown(rows):
    if not rows:
        return ''
    esc = lambda s: s.replace('|', '\\|').replace('\u00ad', '')
    lines = ['| ' + ' | '.join(esc(c) for c in rows[0]) + ' |', '| ' + ' | '.join('---' for _ in rows[0]) + ' |']
    lines += ['| ' + ' | '.join(esc(c) for c in row) + ' |' for row in rows[1:]]
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('pdf', type=Path)
    ap.add_argument('--page', type=int, required=True)
    ap.add_argument('--words', action='store_true', help='show the words with coordinates instead of cells')
    ap.add_argument('--columns', help='comma-separated column boundaries')
    ap.add_argument('--rows', help='comma-separated row boundaries')
    ap.add_argument('--row-names', help='row names separated by |; finds where the rows start')
    ap.add_argument('--end', type=float, help='last row boundary together with --row-names')
    ap.add_argument('--rotated', action='store_true')
    a = ap.parse_args()
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(str(a.pdf))
    if not 1 <= a.page <= len(doc):
        ap.error('--page must be between 1 and %d' % len(doc))
    page = doc[a.page - 1]
    tp = page.get_textpage()
    if a.words:
        print(json.dumps(dict(page=a.page, width=page.get_width(), height=page.get_height(), words=words_with_coordinates(tp)), ensure_ascii=False, indent=1))
        return
    if not a.columns or not (a.rows or (a.row_names and a.end is not None)):
        ap.error('give --columns and either --rows or --row-names with --end')
    column_bounds = [float(v) for v in a.columns.split(',')]
    row_list = [float(v) for v in a.rows.split(',')] if a.rows else row_boundaries(tp, a.row_names.split('|'), a.end, a.rotated)
    rows, messages = table_cells(tp, column_bounds, row_list, a.rotated)
    print(json.dumps(dict(status=term('draft-check-against-page-image'), page=a.page, rotated=a.rotated, column_bounds=column_bounds,
                          row_list=row_list, table_cells=rows, hyphens=messages, markdown=markdown(rows)), ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
