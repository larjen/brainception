#!/usr/bin/env python3
"""Explain an error in plain words, with Python's traceback right below. Standard library only.

Importing this module is enough: every script of the bank imports it first, directly or through bank_schema.
When a script stops on an error nobody caught, the owner and the agent get a short explanation: that the script
could not run, what was wrong, whether the fault is in the machine's setup or in the program, and what to do. Python's
own traceback follows right below, in full: nothing about an error is hidden or put somewhere else.

Importing it also sets the script's input and output to UTF-8 (text_as_utf8), so the bank behaves the same on a machine
whose own character set is another, as on Windows.

The exit code is still 1, so a failed step never looks like a finished one. Errors a script reports itself (a JSON
result with "error", argparse's usage line, SystemExit with a message) are not touched.

The syntax is kept so plain that an older Python can read this file and say that it is too old, instead of
failing on the first newer construct in a script.
"""
import os
import sys
import traceback

MINIMUM = (3, 9)
# PyYAML's source comes with the brain (00-System/scripts/yaml/), so a missing `yaml` means an incomplete copy, not a missing install.
YAML_MISSING = ('the folder 00-System/scripts/yaml (PyYAML\'s source, which comes with the brain) is missing or cannot be read, so this copy of '
                'the brain is incomplete. Fetch the brain again, or put the folder back from the brain\'s repository; nothing needs to be installed')
# The import name of a package -> the local environment that holds it (local_env.py).
PACKAGES = {'pikepdf': 'pdf', 'PIL': 'pdf', 'pypdf': 'pdf', 'cryptography': 'pdf',
            'pypdfium2': 'pdf', 'docling': 'docling', 'docling_core': 'docling', 'rapidocr': 'docling',
            'onnxruntime': 'docling', 'tesserocr': 'docling', 'torch': 'docling'}


def python_line():
    return 'Python %s (%s)' % ('.'.join(str(n) for n in sys.version_info[:3]), sys.executable)


def explanation(kind, error, tb, script=None):
    """The lines shown for an uncaught error. No traceback; the place of the error is one line."""
    script = script or os.path.basename(sys.argv[0] or 'the script')
    lines = ['', '%s could not run: it stopped on an error. What it wrote before the error is still there; '
                 'nothing after it was done.' % script]
    if issubclass(kind, ModuleNotFoundError) and getattr(error, 'name', None):
        name = error.name.split('.')[0]
        lines.append('Cause: the Python package `%s` is missing in the Python that ran the script: %s.' % (name, python_line()))
        lines.append('This is a fault in the setup of the machine, not in the notes and not something the owner did wrong.')
        if name == 'yaml':
            lines.append('What to do: ' + YAML_MISSING + '.')
        elif name in PACKAGES:
            lines.append('What to do: the package lives in the bank\'s local environment `%s`. Check with '
                         '`python3 00-System/scripts/local_env.py --status`, and run the script with `python3 00-System/scripts/local_env.py --run <role> -- '
                         '00-System/scripts/%s …`. If its package is not installed, ask the owner before `python3 00-System/scripts/local_env.py --add %s`.'
                         % (PACKAGES[name], script, {'pdf': 'pdf-light', 'docling': 'pdf-full'}[PACKAGES[name]]))
        else:
            lines.append('What to do: check with `python3 00-System/scripts/local_env.py --status` which environment the script belongs in. '
                         'Fetch or install nothing without the owner\'s yes.')
    elif 'CERTIFICATE_VERIFY_FAILED' in str(error):
        lines.append('Cause: this Python could not check the certificate of the site it fetched from, so nothing was fetched: %s.' % python_line())
        lines.append('This is a fault in the setup of the machine, not in the notes and not something the owner did wrong.')
        lines.append('What to do: tell the owner. A Python installed from python.org on macOS comes without root certificates until the owner '
                     'runs "Install Certificates.command" in its folder under Applications; on a work network that inspects traffic, the '
                     'network\'s own certificate must be known to Python. Both are the owner\'s own step. Never turn the certificate check off.')
    else:
        text = str(error).strip()
        lines.append('Cause: %s%s' % (kind.__qualname__, ': ' + text if text else ''))
        frames = traceback.extract_tb(tb)
        if frames:
            last = frames[-1]
            lines.append('Where: %s, line %s, in %s.' % (os.path.basename(last.filename), last.lineno, last.name))
        lines.append('This is an error in the bank\'s program, or in what the program was given, not something the owner did wrong. Ran with %s.' % python_line())
        lines.append('What to do: tell the owner in plain words that this step could not run and why. Check the command against the '
                     'skill or the script\'s --help; do not write a replacement script, and record the error with the skill log-improvement.')
    return lines


def explain(kind, error, tb):
    if issubclass(kind, KeyboardInterrupt):
        sys.__excepthook__(kind, error, tb)
        return
    lines = explanation(kind, error, tb)
    lines += ['', 'Details for whoever fixes it (Python\'s traceback):',
              ''.join(traceback.format_exception(kind, error, tb)).rstrip()]
    sys.stderr.write('\n'.join(lines) + '\n')


if sys.version_info[:2] < MINIMUM:
    sys.stderr.write('\nThe script could not run: the bank needs Python %d.%d or later, and this is %s.\n'
                     'This is a fault in the setup of the machine, not in the notes. What to do: install a newer Python, '
                     'or run the script with one that is new enough (python3 --version shows the version).\n'
                     % (MINIMUM + (python_line(),)))
    raise SystemExit(1)

sys.excepthook = explain


def text_as_utf8():
    """Read and write text as UTF-8, whatever the machine's own character set is.

    A Python on Windows writes redirected output in the machine's code page (cp1252), where a character such as an arrow
    stops the script, and reads other programs' output the same way, so Git's paths with letters outside ASCII come out
    wrong. The notes, their names and every message of the bank are UTF-8, so the streams are set to it here, once, for
    every script, and PYTHONUTF8 makes the Python programs a script starts do the same. Calls of other programs name
    the encoding themselves (test_encoding.py checks that)."""
    os.environ.setdefault('PYTHONUTF8', '1')
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure') and (getattr(stream, 'encoding', None) or '').lower().replace('-', '') != 'utf8':
            stream.reconfigure(encoding='utf-8')


text_as_utf8()
