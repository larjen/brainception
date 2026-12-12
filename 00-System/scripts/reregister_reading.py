"""Re-register a reading edition whose frontmatter changed while the text stayed the same.

The material register in the source note and the PDF page review's manifest hash the whole reading edition file, and the
text citations in the statements carry the manifest's hash. That is on purpose: the hash promises that not one byte has
changed. When only the classification in the frontmatter changes, for example domains, this tool re-registers the hash in
all three places, after checking against Git that the text itself and the contract's identity fields are unchanged. The
manifest gets an entry under `reregistrations` with date, actor, log and the old hash, and the source note gets an
`ai_history` entry with the action `migration`, so the re-registration can be traced on the note itself.

Run: python3 00-System/scripts/reregister_reading.py --all --date <YYYY-MM-DD> --actor-file <actor.json> [--root <bank>]
     python3 00-System/scripts/reregister_reading.py <reading-edition.md> ... --date ... --actor-file ...

Re-register a page check whose machine reasons proved wrong.

The page comparison decides why a page must be seen as an image (`image_needed`). When the comparison itself is corrected,
a published page check can carry a reason that is no longer true although the text is right. `--page-check` runs the
current comparison against the preserved PDF and reports, per page, the stored and the current reason. With `--apply` the
current reason and the comparison's version are written into the page check (a reason that is not the comparison's own,
such as an image marker in the raw text or graphics on the page, is left as it stands), and the hash of the page check is
re-registered in the reading manifest (`artifacts`) and in every text citation (`review_sha256`). The manifest gets an
entry under `reregistrations` with date, actor, log, the old hash and the old and new value per page, and the source note
gets an `ai_history` entry. The reading edition, its hash, the anchors, the raw layers and the corrections are not touched.

The agent's own `observations` are never changed by machine. A remark that repeats a wrong reason is corrected by the
agent in a small specification file, given with `--observations`:

  {"pages": {"3": {"observations": ["what is true of this page"], "reason": "why the old remark was wrong"}}}

The old remark is kept in the manifest's entry. The command refuses, and writes nothing, when
  - the reading edition, the manifest or the page check differ from Git's HEAD, or the stored version does not pass
    the contract (`inspect_reading`): the re-registration needs a known, consistent version to start from;
  - the current comparison requires a page to be seen as an image and the stored check only compared it as text;
  - the page check with the new values does not pass the same contract as publication (how the pages were seen, lost
    text that is neither inserted nor mentioned, addresses): then a new version with a new page check is the way.

     python3 00-System/scripts/local_env.py --run docling -- 00-System/scripts/reregister_reading.py --page-check <reading-edition.md> \
         [--observations <spec.json>] --date <YYYY-MM-DD> --actor-file <actor.json> [--apply]

The comparison needs pypdfium2 (the pdf or docling role in local_env.py).
"""
import argparse, hashlib, json, re, sys
import vcs
from pathlib import Path
import bank_schema
from bank_schema import term, own_term  # values and keys in the bank's language; own_term for .local/
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
FOLDER_VALUE = NAMES.folder
import yaml

ROOT = Path(__file__).resolve().parents[2]
IDENTITY_FIELDS = ('id', 'type', 'format', 'source_ids', 'material_id', 'material_path', 'material_sha256', 'text_manifest', 'review_manifest', 'page_count', 'coverage')
ACTOR_FIELDS = ('agent', 'model', 'model_version', 'model_id', 'evidence', 'log')

def digest(data): return hashlib.sha256(data).hexdigest()

def ai_event(actor, note_id, date_text, scope):
    # The re-registration only derives fields mechanically from unchanged text; hence action 'migration' (Ontology, ai_history).
    return dict(date=date_text, action='migration', note_id=note_id, **{k: actor[k] for k in ACTOR_FIELDS}, scope=scope)

def insert_ai_history(text, event):
    """Add an ai_history entry to the frontmatter without touching the rest of the note."""
    _, fm, body = text.split('---', 2)
    lines = fm.strip('\n').split('\n')
    dump = yaml.safe_dump([event], allow_unicode=True, default_flow_style=False, width=1000, sort_keys=False).rstrip().split('\n')
    i = next((k for k, l in enumerate(lines) if l == 'ai_history:' or l.startswith('ai_history:')), None)
    if i is None:
        lines += ['ai_history:'] + dump
    elif lines[i] == 'ai_history:':
        j = i + 1
        while j < len(lines) and (lines[j].startswith('- ') or lines[j].startswith('  ')): j += 1
        lines[j:j] = dump
    else:
        lines[i:i + 1] = ['ai_history:'] + dump
    return '---\n' + '\n'.join(lines) + '\n---' + body

def split(text):
    if not text.startswith('---\n'): raise ValueError('The note has no frontmatter')
    _, fm, body = text.split('---', 2)
    return yaml.safe_load(fm) or {}, body

def git(root, *args):
    r = vcs.run(root, '-c', 'core.quotepath=false', *args)
    return (r.returncode, r.stdout) if r is not None else (127, '')

def source_note(root, reads):
    """The source note is the main note in the reading edition's folder."""
    for p in reads.parent.glob('*.md'):
        if not p.stem.startswith(NAMES.file('reading_edition')):
            d, _ = split(p.read_text(encoding='utf-8'))
            if d.get('type') == 'source': return p
    raise ValueError(f'no source note in {reads.parent}')

def registered(root, reads):
    """Hash and size that the source note's material register has for the reading edition, plus the entry in the note."""
    kn = source_note(root, reads); t = kn.read_text(encoding='utf-8'); rel = reads.relative_to(root).as_posix()
    for m in re.finditer(r'^- kind: \S+\n  path: "?(.+?)"?\n  sha256: ([0-9a-f]{64})\n  bytes: (\d+)\n', t, flags=re.M):
        if m.group(1) == rel: return kn, t, m
    return kn, t, None

def checks_against_git(root, reads):
    rel = reads.relative_to(root).as_posix()
    if not vcs.repository(root):
        # the control keeps its promise; without a committed version nothing shows that only metadata changed.
        raise ValueError('re-registration needs Git: without a committed earlier version nothing shows that only metadata changed; run the PDF check again instead')
    code, old_text = git(root, 'show', f'HEAD:{rel}')
    if code != 0: raise ValueError('the reading edition is not in HEAD; re-registration needs a known earlier version')
    gd, gb = split(old_text); nd, nb = split(reads.read_text(encoding='utf-8'))
    if gb != nb: raise ValueError('the text has changed; this is not a pure metadata change, run the PDF check again')
    differing = [k for k in IDENTITY_FIELDS if gd.get(k) != nd.get(k)]
    if differing: raise ValueError('the contract\'s identity fields have changed: ' + ', '.join(differing))
    return nd

def reregister(root, reads, date_text, actor, number_map):
    nd = checks_against_git(root, reads)
    data = reads.read_bytes(); new_item = digest(data)
    kn, t, m = registered(root, reads)
    if m is None: raise ValueError('the reading edition is not in the source note\'s material register')
    old_text = m.group(2)
    if old_text == new_item: return
    kd, _ = split(t); rel = reads.relative_to(root).as_posix()
    new_body = t.replace(m.group(0), m.group(0).replace(f'sha256: {old_text}', f'sha256: {new_item}').replace(f'bytes: {m.group(3)}', f'bytes: {len(data)}'))
    # The re-registration is a traceable change to the source note; it leaves an ai_history entry.
    new_body = insert_ai_history(new_body, ai_event(actor, kd['id'], date_text, [f'materials/{rel}']))
    kn.write_text(new_body, encoding='utf-8')
    number_map['material_register'] += 1; number_map['ai_history'] += 1
    mf = nd.get('text_manifest')
    if mf:
        mf = root / mf
        man = json.loads(mf.read_text(encoding='utf-8'))
        if man.get('reading_sha256') != old_text: raise ValueError(f'the manifest\'s reading_sha256 does not match the material register ({mf})')
        man['reading_sha256'] = new_item
        man.setdefault('reregistrations', []).append(dict(date=date_text, previous_reading_sha256=old_text, reading_sha256=new_item,
            reason=bank_schema.names(root).text('reregister_reading_reason'),
            **{k: actor[k] for k in ACTOR_FIELDS}))
        mf.write_text(json.dumps(man, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        number_map['manifest'] += 1
        number_map['text_references'] += replace_citation_hash(root, nd.get('id'), 'reading_sha256', old_text, new_item)
    number_map['reading_editions'] += 1

def same_as_head(root, path):
    """True when the file on disk is byte for byte the one in Git's HEAD."""
    rel = Path(path).relative_to(root).as_posix()
    r = vcs.run(root, 'show', f'HEAD:{rel}', text=False)
    return r is not None and r.returncode == 0 and r.stdout == Path(path).read_bytes()

def replace_citation_hash(root, reading_id, field, old, new):
    """Replace one version hash in the text citations that point to the reading edition. Returns the number replaced."""
    count = 0
    for p in Path(root).rglob('*.md'):
        rel = p.relative_to(root).parts
        if rel[0] in ('.git', own_term('.local'), '.archive', FOLDER_VALUE('archive')) or bank_schema.is_template(p): continue
        s = p.read_text(encoding='utf-8', errors='ignore')
        if 'text_citations:' not in s or f'reading_id: {reading_id}' not in s or old not in s: continue
        n = s.count(f'{field}: {old}')
        if n: p.write_text(s.replace(f'{field}: {old}', f'{field}: {new}'), encoding='utf-8'); count += n
    return count

# The reasons the page comparison gives for seeing a page as an image. Only these are the comparison's to correct: a reason
# from the raw text itself (an image marker, almost no text) or from the page's graphics on the text-layer route does not
# come from the comparison and is left as it stands.
COMPARISON_REASONS = ('page_compare_scan_no_layer', 'page_compare_scan_hidden_ocr', 'page_compare_text_as_image',
                      'page_compare_no_text_layer', 'page_compare_reason_lost', 'page_compare_reason_invisible')

def comparison_reason_key(root, reason):
    """The key of the comparison's reason that the stored text is, in any language, or None when the reason is not the
    comparison's. A stored reason in another language than the bank's is the same reason."""
    for lang in bank_schema.available_locales(root) or bank_schema.available_locales(bank_schema.SYSTEM_ROOT):
        texts = bank_schema.locale(root, lang)['texts']
        for key in COMPARISON_REASONS:
            if texts.get(key) == reason: return key
    return None

def current_reasons(root, base, pdf, reviews, facts=None):
    """{page: (reason now, key)} from the current page comparison of the raw text, with the checked text as the text
    after the proposals, as the post-processing runs it. Also the comparison's version and the checked texts."""
    import page_compare
    from pdf_contract import inside
    texts = {int(p): inside(base, r['reading_file']).read_text(encoding='utf-8') for p, r in reviews.items()}
    report = page_compare.compare(base, pdf, suggested=texts, facts=facts)
    out = {}
    for p in sorted(texts):
        now = page_compare.image_reason(report['pages'].get(str(p), {}))
        out[p] = (now, comparison_reason_key(root, now) if now else None)
    return out, report['version'], texts

def new_reason(root, stored, now, now_key):
    """The value image_needed must have, given the stored value and the comparison's reason now. The stored value is
    returned unchanged when nothing is to be corrected."""
    stored_key = comparison_reason_key(root, stored) if stored else None
    if stored and not stored_key: return stored          # not the comparison's reason: left alone
    if stored_key and stored_key == now_key: return stored  # the same reason, whatever the language
    return now                                            # a comparison reason that changed, fell away or is new

def read_observations(path, pages):
    """The agent's corrected remarks: {page: (observations, reason)}."""
    if path is None: return {}
    spec = json.loads(Path(path).read_text(encoding='utf-8'))
    entries = spec.get('pages') if isinstance(spec, dict) else None
    if not isinstance(entries, dict) or not entries: raise ValueError('the specification needs "pages" with one entry per page')
    out = {}
    for p, e in entries.items():
        if p not in pages: raise ValueError(f'the specification names page {p}, which the page check does not have')
        if not isinstance(e, dict) or set(e) - {'observations', 'reason'}: raise ValueError(f'page {p}: only observations and reason can be given')
        obs, why = e.get('observations'), e.get('reason')
        if not isinstance(obs, list) or not obs or any(not isinstance(o, str) or not o.strip() for o in obs):
            raise ValueError(f'page {p}: observations must be a list of sentences')
        if not isinstance(why, str) or not why.strip(): raise ValueError(f'page {p}: say in reason why the old remark is corrected')
        out[p] = (obs, why.strip())
    return out

def reregister_page_check(root, reads, date_text, actor, apply=False, observations=None, facts=None):
    """Report, and with apply write, the page check's current machine reasons. Returns the report."""
    from pdf_contract import TEXT_LAYER_EXTRACTOR, inside, inspect_reading, read_json, seen_errors
    from pdf_publish import comparison_errors, json_bytes
    import note_io
    root, reads = Path(root).resolve(), Path(reads).resolve()
    control = inspect_reading(root, reads)
    if control is None: raise ValueError('the reading edition has no PDF page check')
    nd = checks_against_git(root, reads)
    mf = control['manifest_path']; base = mf.parent; review_path = inside(root, nd['review_manifest'])
    for path in (reads, mf, review_path):
        if not same_as_head(root, path):
            raise ValueError(f'{path.relative_to(root).as_posix()} differs from HEAD; commit or restore it first')
    manifest = control['manifest']; reviews = json.loads(review_path.read_text(encoding='utf-8'))
    page_check = review_path.relative_to(base).as_posix(); old_sha = digest(review_path.read_bytes())
    if manifest.get('artifacts', {}).get(page_check) != old_sha: raise ValueError('the manifest does not record this page check')
    pdf = inside(root, nd['material_path'])
    text_layer = str((nd.get('extractor') or {}).get('name', '')).startswith(TEXT_LAYER_EXTRACTOR)
    try:
        reasons, version, texts = current_reasons(root, base, pdf, reviews, facts)
    except ImportError as error:
        raise ValueError('the page comparison needs pypdfium2; run with local_env.py --run pdf (or --run docling)') from error
    corrected = read_observations(observations, reviews)
    changes, errors, new = [], [], json.loads(json.dumps(reviews))
    for p in sorted(reviews, key=int):
        old, entry = reviews[p].get('image_needed'), dict(page=int(p))
        now = new_reason(root, old, *reasons[int(p)])
        if (old or None) != (now or None):
            if now and reviews[p].get('seen_as') != term('image'):
                errors.append(f'Page {p}: must be seen as an image, because {now}; the stored check only compared it as text, so a new page check is needed')
                continue
            entry['image_needed'] = dict(before=old, after=now); new[p]['image_needed'] = now
        if p in corrected:
            obs, why = corrected[p]
            if obs != reviews[p].get('observations'):
                entry['observations'] = dict(before=reviews[p].get('observations'), after=obs, reason=why); new[p]['observations'] = obs
        if len(entry) > 1: changes.append(entry)
    versions = sorted({(r.get('postprocessing') or {}).get('page_compare', {}).get('version') for r in reviews.values()
                       if isinstance((r.get('postprocessing') or {}).get('page_compare'), dict)}, key=str)
    if changes:
        for r in new.values():
            if isinstance((r.get('postprocessing') or {}).get('page_compare'), dict):
                r['postprocessing']['page_compare'].update(version=version, pdf=True)
        raws = {p: inside(base, r['raw_file']).read_text(encoding='utf-8') for p, r in new.items()}
        errors += seen_errors(new, raws)
        errors += comparison_errors(base, pdf, new, len(new), texts, text_layer)
    rel = reads.relative_to(root).as_posix()
    report = dict(reading_edition=rel, page_check=review_path.relative_to(root).as_posix(), comparison_version=version,
                  stored_comparison_versions=versions, pages=changes, errors=errors, status='unchanged' if not changes else 'ready')
    if errors:
        report['status'] = 'refused'; return report
    if not changes or not apply: return report
    data = json_bytes(new); new_sha = digest(data)
    kn = source_note(root, reads); kd, kbody = note_io.load_note(kn)
    scope = [f'page check {page_check}: ' + NAMES.text('reregister_page_check_reason'),
             'pages: ' + ', '.join(str(c['page']) for c in changes)]
    kd['ai_history'] = list(kd.get('ai_history') or []) + [note_io.actor_event(actor, kd['id'], date_text, scope, action='migration')]
    manifest['artifacts'][page_check] = new_sha
    manifest.setdefault('reregistrations', []).append(dict(date=date_text, kind='page-check', previous_review_sha256=old_sha,
        review_sha256=new_sha, reason=bank_schema.names(root).text('reregister_page_check_reason'),
        previous_comparison_versions=versions, comparison_version=version, pages=changes, **{k: actor[k] for k in ACTOR_FIELDS}))
    review_path.write_bytes(data)
    mf.write_bytes(json_bytes(manifest))
    kn.write_bytes(note_io.note_bytes(kd, kbody))
    report.update(status='reregistered', previous_review_sha256=old_sha, review_sha256=new_sha,
                  text_references=replace_citation_hash(root, nd.get('id'), 'review_sha256', old_sha, new_sha))
    inspect_reading(root, reads)  # the version must still pass the contract
    return report

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('reading_editions', nargs='*', type=Path)
    ap.add_argument('--all', action='store_true', help='all reading editions whose registered hash does not match')
    ap.add_argument('--date', required=True); ap.add_argument('--actor-file', required=True, type=Path)
    ap.add_argument('--root', default=str(ROOT))
    ap.add_argument('--page-check', action='store_true', help='re-register the page check\'s machine reasons instead')
    ap.add_argument('--observations', type=Path, help='with --page-check: the agent\'s corrected remarks per page')
    ap.add_argument('--apply', action='store_true', help='with --page-check: write; without it only the report')
    a = ap.parse_args(); root = Path(a.root); actor = json.loads(a.actor_file.read_text(encoding='utf-8'))
    for k in ACTOR_FIELDS:
        if not isinstance(actor.get(k), str) or not actor[k].strip(): sys.exit(f'the actor file is missing {k}')
    if not re.fullmatch(r'\[\[[^\[\]\n]+\]\]', actor['log']): sys.exit('the actor\'s log must be a wikilink to a conversation log')
    if a.page_check:
        if a.all or not a.reading_editions: sys.exit('--page-check takes the reading editions by path')
        if a.observations and len(a.reading_editions) != 1: sys.exit('--observations belongs to one reading edition')
        reports = []
        for p in a.reading_editions:
            p = p if p.is_absolute() else root / p
            try: reports.append(reregister_page_check(root, p, a.date, actor, a.apply, a.observations))
            except (ValueError, OSError) as e: reports.append(dict(reading_edition=str(p), status='refused', errors=[str(e)]))
        print(json.dumps(reports, ensure_ascii=False, indent=1))
        sys.exit(1 if any(r['status'] == 'refused' for r in reports) else 0)
    queue_candidates = [p if p.is_absolute() else root / p for p in a.reading_editions]
    if a.all:
        for p in sorted((root / FOLDER_VALUE('sources')).glob('*/' + NAMES.file('reading_edition') + '*.md')):
            _, _, m = registered(root, p)
            if m and m.group(2) != digest(p.read_bytes()): queue_candidates.append(p)
    number_map = dict(reading_editions=0, material_register=0, ai_history=0, manifest=0, text_references=0); refused = []
    for p in queue_candidates:
        try: reregister(root, p, a.date, actor, number_map)
        except ValueError as e: refused.append({'reading_edition': p.relative_to(root).as_posix(), 'reason': str(e)})
    print(json.dumps(dict(number_map, rejected=refused), ensure_ascii=False, indent=1))
    sys.exit(1 if refused else 0)

if __name__ == '__main__':
    main()
