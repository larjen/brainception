#!/usr/bin/env python3
"""Compare text in images before and after shrinking with local OCR. Changes nothing in the bank.

  python3 00-System/scripts/shrink_image_text.py --manifest <folder>/<id>-candidate.json \
      --engine rapidocr --models <local models> --output <report.json>

The manifest is written by `shrink_pdf.py FILE.pdf --candidate <folder>`. Each page with a
re-encoded image is rendered in both versions at the same resolution and read with the same
OCR engine. The page is equal when the word sequence is identical after Unicode NFC and
collapsing spaces; otherwise `differs`. The requirement is strict on purpose: a
difference means the file is not shrunk, not that the OCR is the answer for the source's words.

Downscaled JPEG images: the manifest names each original image as .jpg.
The image is read on its own; if OCR finds a word with a letter or digit, it is `carries text`,
and the file is not shrunk. Pages with such an image must also render with an
average colour difference of at most MAX_PIXEL_DIFF (0–255), so for example an inverted
CMYK rendering is rejected even when the OCR is the same.
Runs with the role `ocr`, which by default uses the docling environment (requirements-docling.txt); check it with
`python3 00-System/scripts/local_env.py --role ocr`.
"""
import bank_schema
from bank_schema import term, own_term  # values and keys in the bank's language; own_term for .local/
import argparse, difflib, json, re, unicodedata
from pathlib import Path
from text_check import digest
from ocr_image import LocalOCR, render_pdf

ROOT = Path(__file__).resolve().parents[2]
MAX_PIXEL_DIFF = 5.0
WORD = re.compile(r'\w', re.UNICODE)


def words(text):
    return unicodedata.normalize('NFC', text or '').split()


def compare(before, after):
    a, b = words(before), words(after)
    if a == b:
        return dict(status=term('equal'), words=len(a))
    diff = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if op != 'equal':
            diff.append(dict(op=op, before=' '.join(a[i1:i2]), after=' '.join(b[j1:j2])))
        if len(diff) >= 20:
            break
    return dict(status=term('differs'), words_before=len(a), words_after=len(b), differences=diff)


def image_words(text):
    """Words with at least one letter or digit; punctuation alone does not count as text."""
    return [w for w in words(text) if WORD.search(w.replace('_', ''))]


def pixel_diff(before, after):
    """Largest average difference per colour channel between two renderings of the same page."""
    from PIL import ImageChops, ImageStat
    if before.size != after.size:
        return 255.0
    return max(ImageStat.Stat(ImageChops.difference(before.convert('RGB'), after.convert('RGB'))).mean)


def jpeg_text(row, ocr):
    """Read one original JPEG image on its own and decide whether it carries text."""
    from PIL import Image
    data = Path(row['file']).read_bytes()
    if digest(data) != row['sha256']:
        raise ValueError('The JPEG image %s has changed since the manifest was written' % row['object'])
    with Image.open(Path(row['file'])) as im:
        result = ocr.read(im.convert('RGB'))
    found = image_words(result['text'])
    return dict(object=row['object'], pages=row.get('pages'), sha256=row['sha256'], words=len(found),
                status=term('carries text') if found else term('no text'), text=' '.join(found)[:300])


def run(manifest, engine, models, language=None, dpi=240, ocr=None):
    m = json.loads(Path(manifest).read_text(encoding='utf-8'))
    if m.get('format') != term('shrink-candidate-v1'):
        raise ValueError('Unknown candidate manifest')
    original, candidate = Path(m['original_file']), Path(m['candidate_file'])
    if digest(original.read_bytes()) != m['original_sha256']:
        raise ValueError('The original has changed since the candidate was written')
    if digest(candidate.read_bytes()) != m['candidate_sha256']:
        raise ValueError('The candidate has changed since the manifest was written')
    ocr = ocr or LocalOCR(engine, models, language)
    jpegs = m.get('jpeg_images') or []
    jpeg_pages = {p for j in jpegs for p in j.get('pages') or []}
    pages = []
    for page in m['pages']:
        img_before, img_after = render_pdf(original, page, dpi), render_pdf(candidate, page, dpi)
        before, after = ocr.read(img_before), ocr.read(img_after)
        row = dict(page=page, **compare(before['text'], after['text']))
        row.update(text_sha256_before=digest(before['text'].encode('utf-8')),
                   text_sha256_after=digest(after['text'].encode('utf-8')))
        if page in jpeg_pages:
            row['pixel_mean_diff'] = round(pixel_diff(img_before, img_after), 3)
            if row['pixel_mean_diff'] > MAX_PIXEL_DIFF:
                row.update(status=term('differs'), pixel_problem='the rendering changes more than %s on average' % MAX_PIXEL_DIFF)
        pages.append(row)
    images = [jpeg_text(j, ocr) for j in jpegs]
    return dict(format=term('shrink-image-text-v1'), original_path=m['original_path'],
                original_sha256=m['original_sha256'], candidate_sha256=m['candidate_sha256'],
                dpi=dpi, provenance=getattr(ocr, 'provenance', None), pages=pages, jpeg_images=images,
                result=term('equal') if all(p['status'] == term('equal') for p in pages) and all(i['status'] == term('no text') for i in images) else term('differs'),
                note='OCR comparison of re-encoded images; no subject or verbatim approval of the source text.')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--manifest', type=Path, required=True)
    ap.add_argument('--engine', choices=['tesseract', 'rapidocr'], required=True)
    ap.add_argument('--models', type=Path, required=True)
    ap.add_argument('--language', default='+'.join(bank_schema.ocr_languages(ROOT)))
    ap.add_argument('--dpi', type=int, default=240)
    ap.add_argument('--output', type=Path, required=True)
    a = ap.parse_args()
    from source_paths import work_path_ok
    if not work_path_ok(ROOT, a.output):
        ap.error('The report must be in ' + own_term('.local') + '/ or outside the bank')
    report = run(a.manifest, a.engine, a.models, a.language, a.dpi)
    # Existing reports are never overwritten.
    with a.output.open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(dict(result=report['result'], pages=[(p['page'], p['status']) for p in report['pages']],
                          jpeg_images=[(i['object'], i['status']) for i in report['jpeg_images']]), ensure_ascii=False))
    raise SystemExit(0 if report['result'] == term('equal') else 1)


if __name__ == '__main__':
    main()
