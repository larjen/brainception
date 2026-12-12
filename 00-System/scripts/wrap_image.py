#!/usr/bin/env python3
"""Wrap a JPEG image in a single-page PDF without re-encoding.

An image as a source (for example a newspaper page pasted into the chat) is prepared through the bank's PDF chain:
Docling, page review, publishing and quote binding. The image is the original and is kept unchanged; the PDF is a
derived wrapping where the JPEG stream is embedded byte-identically with DCTDecode on one page, 1 px = 1 pt. The tool
checks that the stream in the PDF has the same SHA-256 as the image, and makes the material entry following Ontology's
pattern for derived copies.

  python3 00-System/scripts/local_env.py --run pdf -- 00-System/scripts/wrap_image.py <image.jpg> --out <wrapping.pdf> --date YYYY-MM-DD [--apply]

create_source_note.py calls it itself for an image entry in the source queue. Only JPEG is supported, because other formats
cannot be embedded without re-encoding.
"""
import argparse, hashlib, json, sys
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language

ROOT = Path(__file__).resolve().parents[2]
JPEG = {'.jpg', '.jpeg'}


def wrap_bytes(data):
    """Return (pdf bytes, width, height) with the JPEG stream embedded unchanged."""
    import io
    import pikepdf
    from PIL import Image
    with Image.open(io.BytesIO(data)) as img:
        if img.format != 'JPEG':
            raise ValueError('only JPEG can be wrapped without re-encoding (got %s)' % img.format)
        w, h = img.size
        color = {'L': '/DeviceGray', 'RGB': '/DeviceRGB', 'CMYK': '/DeviceCMYK'}.get(img.mode)
        if not color:
            raise ValueError('unknown colour space for JPEG: %s' % img.mode)
    pdf = pikepdf.new()
    image_result = pikepdf.Stream(pdf, data)  # raw stream: bytes are written unchanged
    image_result.Type, image_result.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
    image_result.Width, image_result.Height, image_result.BitsPerComponent = w, h, 8
    image_result.ColorSpace, image_result.Filter = pikepdf.Name(color), pikepdf.Name.DCTDecode
    if color == '/DeviceCMYK':
        image_result.Decode = pikepdf.Array([1, 0, 1, 0, 1, 0, 1, 0])  # Adobe JPEGs store CMYK inverted
    content_text = pikepdf.Stream(pdf, b'q %d 0 0 %d 0 0 cm /Im0 Do Q' % (w, h))
    page_part = pikepdf.Dictionary(Type=pikepdf.Name.Page, MediaBox=[0, 0, w, h], Contents=content_text,
                              Resources=pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=image_result)))
    pdf.pages.append(pikepdf.Page(page_part))
    buf = io.BytesIO(); pdf.save(buf)
    out = buf.getvalue()
    # Check: the stream in the saved PDF is byte-identical with the image.
    with pikepdf.open(io.BytesIO(out)) as check_value:
        raw = check_value.pages[0].Resources.XObject.Im0.read_raw_bytes()
    if hashlib.sha256(raw).digest() != hashlib.sha256(data).digest():
        raise ValueError('the image stream in the PDF is not byte-identical with the image')
    return out, w, h


def material_item(root, image_result, pdf_rel, pdf_bytes, date_text):
    import pikepdf
    data = Path(image_result).read_bytes()
    rel = lambda p: Path(p).resolve().relative_to(Path(root).resolve()).as_posix()
    name_list = bank_schema.names(root)
    return dict(kind=term('original-file'), path=pdf_rel, sha256=hashlib.sha256(pdf_bytes).hexdigest(), bytes=len(pdf_bytes),
                provenance=dict(derived_from=rel(image_result), tool=name_list.text('wrap_image_tool', version=pikepdf.__version__),
                                date=date_text, purpose=name_list.text('wrap_image_purpose')),
                processing=dict(method=name_list.text('wrap_image_method', version=pikepdf.__version__), date=date_text,
                                text_check=name_list.text('source_note_wrapper_text_check'),
                                original_path=rel(image_result), original_sha256=hashlib.sha256(data).hexdigest(), original_bytes=len(data)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('image'); ap.add_argument('--out', required=True); ap.add_argument('--date', required=True)
    ap.add_argument('--apply', action='store_true'); ap.add_argument('--root', default=str(ROOT))
    a = ap.parse_args()
    try:
        out, w, h = wrap_bytes(Path(a.image).read_bytes())
    except (ValueError, OSError) as problems_found:
        sys.exit('wrap_image: %s' % problems_found)
    result_out = Path(a.out)
    if a.apply:
        if result_out.exists():
            sys.exit('wrap_image: %s already exists' % result_out)
        result_out.write_bytes(out)
        print(json.dumps(material_item(a.root, a.image, result_out.resolve().relative_to(Path(a.root).resolve()).as_posix(), out, a.date), ensure_ascii=False, indent=1))
    else:
        print('dry run: %d × %d px, PDF of %d bytes' % (w, h, len(out)))


if __name__ == '__main__':
    main()
