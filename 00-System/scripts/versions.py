#!/usr/bin/env python3
"""The version of an export of the brain: read it, order it and name it. One place for export_bank.py, update_bank.py
and import_bank.py.

A published version is a number, `major.minor.revision`, kept as `version` in 00-System/scripts/export_list.json and raised by
the bank that publishes before it exports:

- major: only on the owner's word, never by a rule;
- minor: something new (a skill, a script, a rule, a template), and at least this when schema names were changed or
  dropped, so a bank that takes the version must convert its notes first;
- revision: a correction.

Every export also carries a `build`, the first eight characters of a checksum over the copy. The number says which
published version a copy is or builds on; the build tells two copies with the same number apart, such as a published
version and another bank's improved copy of it. Number and build together name one copy (`ident`), and the tag of a
published version in its repository is `v<number>`.

Exports made before the brain had a number carry `<date>.<checksum>` as their version and no build. That form is still
read, in a bank installed from such an export and in a copy from one, and is older than every number.
Why: a bank updates with the scripts it already has, so the scripts must read what older banks were installed from.
"""
import explain_errors  # an error is explained in plain words above the traceback
import re

NUMBER = re.compile(r'(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)')
DATED = re.compile(r'\d{4}-\d{2}-\d{2}\.[0-9a-f]{8}')
BUILD = re.compile(r'[0-9a-f]{8}')
PARTS = ('major', 'minor', 'revision')


def numbered(version):
    return isinstance(version, str) and bool(NUMBER.fullmatch(version))


def dated(version):
    return isinstance(version, str) and bool(DATED.fullmatch(version))


def valid(version):
    return numbered(version) or dated(version)


def valid_build(build):
    return isinstance(build, str) and bool(BUILD.fullmatch(build))


def key(version):
    """A sort key: every dated version before every number, dated versions by their date, numbers by their parts."""
    if numbered(version):
        return (1, tuple(int(p) for p in version.split('.')), '')
    if dated(version):
        return (0, (0, 0, 0), version[:10])
    raise ValueError('not a version: %r' % (version,))


def ident(version, build=None):
    """The name of one copy: `<number>-<build>`, or a dated version as it is (it holds its checksum)."""
    if dated(version):
        return version
    if numbered(version) and valid_build(build):
        return '%s-%s' % (version, build)
    raise ValueError('not a version with a build: %r, %r' % (version, build))


def valid_ident(name):
    if not isinstance(name, str):
        return False
    number, _, build = name.rpartition('-')
    return dated(name) or (numbered(number) and valid_build(build))


def tag(version):
    """The tag of a published version in its repository, or None for a dated version, which has none."""
    return 'v' + version if numbered(version) else None


def bump(version, part):
    """The next number: the named part raised by one and the parts after it set to zero."""
    if not numbered(version) or part not in PARTS:
        raise ValueError('cannot raise %r of %r' % (part, version))
    numbers = [int(p) for p in version.split('.')]
    at = PARTS.index(part)
    return '.'.join(str(n) for n in numbers[:at] + [numbers[at] + 1] + [0] * (2 - at))


def needed_bump(old, new):
    """The part that was raised from old to new, or None when new is not above old."""
    if not (numbered(old) and numbered(new)) or key(new) <= key(old):
        return None
    a, b = old.split('.'), new.split('.')
    return next(part for part, x, y in zip(PARTS, a, b) if x != y)
