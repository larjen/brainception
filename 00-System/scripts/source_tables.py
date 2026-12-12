"""Render table data that has been read off as readable Markdown; reading and checking is the agent's job.

python3 00-System/scripts/source_tables.py --input tables.json --output tables.md
JSON: {"tables": [{"title": "Table B.1", "columns": ["Group", "Count"],
                  "rows": [["A", "63"]], "notes": ["Source: ..."]}]}
All cells are strings. An empty string is an empty printed cell; numbers and signs are never normalised.
"""
import explain_errors  # an error is explained in plain words above the traceback
import argparse
import json
from pathlib import Path


def cell(value):
    if not isinstance(value, str):
        raise ValueError('Table cells must be strings read off the source; use an empty string for an empty cell')
    # Protect Markdown syntax without changing the displayed cell value.
    return value.replace('\\', '\\\\').replace('|', '\\|').replace('\n', '<br>')


def render_table(table, max_columns=5):
    columns, rows = table['columns'], table['rows']
    if not isinstance(columns, list) or len(columns) < 2 or not isinstance(rows, list):
        raise ValueError('A table needs a row header and at least one data column')
    if type(max_columns) is not int or max_columns < 2:
        raise ValueError('At least two columns are required')
    for values in [columns] + rows:
        if not isinstance(values, list) or len(values) != len(columns):
            raise ValueError('The table row\'s cells do not match the columns')
        for value in values:
            cell(value)
    pieces = []
    for start in range(1, len(columns), max_columns - 1):
        indices = [0] + list(range(start, min(start + max_columns - 1, len(columns))))
        selected = [[values[i] for i in indices] for values in [columns] + rows]
        lines = ['| ' + ' | '.join(cell(x) for x in selected[0]) + ' |',
                 '| ' + ' | '.join('---' for _ in indices) + ' |']
        lines += ['| ' + ' | '.join(cell(x) for x in values) + ' |' for values in selected[1:]]
        pieces.append('\n'.join(lines))
    title = table.get('title', '')
    notes = table.get('notes', [])
    if not isinstance(title, str) or not isinstance(notes, list) or any(not isinstance(x, str) for x in notes):
        raise ValueError('Title and notes must be text')
    return ('### ' + title + '\n\n' if title else '') + '\n\n'.join(pieces) + ('\n\n' + '\n\n'.join(notes) if notes else '') + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--max-columns', type=int, default=5)
    args = parser.parse_args()
    data = json.loads(args.input.read_text(encoding='utf-8'))
    rendered = '\n'.join(render_table(t, args.max_columns) for t in data['tables'])
    # Never overwrite a checked text or an owner's edit.
    with args.output.open('x', encoding='utf-8') as stream:
        stream.write(rendered)


if __name__ == '__main__':
    main()
