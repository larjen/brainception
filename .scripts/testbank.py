"""Shared fixtures for the test suite.

The tests prove that the scripts behave the same in every bank. run_tests.py pins the locale to English
(bank_schema.TEST_LOCALE_ENV), and the fixtures and examples are English, and test banks get their type registry from here with a fixed set of domains, so the
tests do not depend on the domains, notes or templates of the bank they run in.
Why: a new bank starts without domains and content, and its test gate must still pass."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TYPES = '00-System/types.json'
DOMAINS = ['cooking', 'engineering', 'career', 'gardening', 'nature']


def types():
    """The bank's type registry with the test domains and fixed rule start dates."""
    data = json.loads((ROOT / TYPES).read_text(encoding='utf-8'))
    data['domains'] = list(DOMAINS)
    data['relation_families']['reason_required_from'] = '2026-11-06'  # each bank has its own date
    data['rule_start'] = dict(bound_citation='2026-11-05', improvement_expectation='2026-11-21', improvement_keep='2026-11-22')
    return data


def copy_types(root):
    """Write the type registry with the test domains into a test bank."""
    p = Path(root) / TYPES
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(types(), ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    return p


def own_locale():
    """The locale file of the bank the tests run in, as that bank uses it, not the pinned test locale. For tests that
    read this bank's own content or registers (they skip when the bank lacks them)."""
    import bank_schema
    return bank_schema.locale(ROOT, bank_schema.schema_locale(ROOT, pinned=False))


def has_content(*paths):
    """True when the bank the tests run in has these files or folders (tests on the real bank skip without them)."""
    return all((ROOT / p).exists() for p in paths)


def copy_template_sets(dest):
    """Copy the bank's template sets into a test bank in the layout of the pinned test locale: that set in the templates
    folder and every other set in <templates>/<locale>, wherever the sets lie in the bank the tests run in."""
    import shutil
    import bank_schema
    import setup_bank
    lang_pinned = bank_schema.schema_locale(dest)
    out = Path(dest) / bank_schema.locale(dest, lang_pinned)['folders']['templates']
    for lang, place in setup_bank.template_sets(ROOT).items():
        target = out if lang == lang_pinned else out / lang
        target.mkdir(parents=True, exist_ok=True)
        prefix = json.loads((ROOT / '00-System/schema' / f'{lang}.json').read_text(encoding='utf-8'))['files']['template'] + ' – '
        for p in place.glob(prefix + '*.md'):
            shutil.copy(p, target / p.name)
    return out


def without_test_locale():
    """The environment for a subprocess that must resolve the locale as a real bank does."""
    import os
    import bank_schema
    return {k: v for k, v in os.environ.items() if k != bank_schema.TEST_LOCALE_ENV}


def publishes():
    """True when the bank the tests run in publishes the brain: its export list names a public repository. The copy a
    new owner gets names none."""
    return bool(json.loads((ROOT / '.scripts/export_list.json').read_text(encoding='utf-8')).get('repository'))


def export_finds(result):
    """The finds in a trial export of this bank that must stop a commit. In a bank that publishes the brain it
    is every find, so the owner's name never gets into the system layer. In any other bank it is only what is a trace
    whoever the owner is, an e-mail address: the copy is scanned again without the owner's words.
    Why: a new owner can be called what an example or an ordinary word in the system text is called, such as Kim or
    Anna, and the name of the bank's folder or the Git author can be one too; the bank's first commit must not fail on
    that. The export itself scans for the owner's words as before, so a copy with the name in it is still never handed
    over."""
    if publishes():
        return result['finds']
    import export_bank
    return export_bank.scan(result['dest'], [])
