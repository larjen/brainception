"""Local Docling extraction into a new work folder; no downloads and no publishing to the bank.

If the process crashes during a page (for example SIGSEGV in RapidOCR, exit code 245), the page and
instructions are in page-in-progress.json and Python's stack trace in crash.txt in the work folder. Both are removed when
the extraction succeeds or fails in the ordinary way (failure.json)."""
import argparse
import faulthandler
import json
import os
from pathlib import Path
import bank_schema
from bank_schema import term, own_term  # values and keys in the bank's language; own_term for .local/
ROOT = Path(__file__).resolve().parents[1]
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
UNKNOWN = NAMES.field('marker', 'unknown')  # the marker for unknown in the bank's language
from importlib.metadata import version
from text_check import digest
from pdf_contract import image_required
from ocr_image import offline, model_files, render_pdf
from pdf_three_layers import extract

def write_json(path, data):
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, default=str)
        stream.write('\n')

def initialize(config):
    """All models must exist locally before the first conversion."""
    folder = Path(config['docling_models']).resolve()
    if not folder.is_dir() or not any(folder.rglob('*.safetensors')):
        raise ValueError('Local Docling models are missing; downloading needs the owner\'s permission')
    engine = config.get('ocr', 'rapidocr')
    threads = int(config.get('threads', 2))
    if threads < 1:
        raise ValueError('threads must be positive')
    os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
                      HF_HUB_DISABLE_TELEMETRY='1', DO_NOT_TRACK='1',
                      TOKENIZERS_PARALLELISM='false', OMP_THREAD_LIMIT=str(threads))
    import torch
    torch.set_num_threads(threads)
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, RapidOcrOptions, TesseractOcrOptions
    from docling.datamodel.accelerator_options import AcceleratorOptions, AcceleratorDevice
    from docling.document_converter import DocumentConverter, PdfFormatOption
    if engine == 'rapidocr':
        import rapidocr
        import onnxruntime
        onnxruntime.disable_telemetry_events()
        models = Path(config.get('ocr_models') or Path(rapidocr.__file__).parent / 'models').resolve()
        paths = {key: models / filename for key, filename in [
            ('det_model_path', 'PP-OCRv6_det_small.onnx'),
            ('cls_model_path', 'ch_ppocr_mobile_v2.0_cls_mobile.onnx'),
            ('rec_model_path', 'PP-OCRv6_rec_small.onnx')]}
        inventory = model_files(paths.values())
        ocr = RapidOcrOptions(lang=config.get('languages', ['iso:' + bank_schema.content_language(ROOT)]), backend='onnxruntime',
            force_full_page_ocr=bool(config.get('force_ocr', False)),
            **{key: str(path) for key, path in paths.items()},
            rapidocr_params={'EngineConfig.onnxruntime.intra_op_num_threads': threads,
                             'EngineConfig.onnxruntime.inter_op_num_threads': 1})
    elif engine == 'tesseract':
        models = Path(config['ocr_models']).resolve()
        languages = config.get('languages', bank_schema.ocr_languages(ROOT))
        if not (models / 'osd.traineddata').is_file():
            # Docling's Tesseract model always starts a page orientation reader
            raise ValueError('Tesseract needs osd.traineddata in ocr_models; downloading needs the owner\'s permission')
        inventory = model_files([models / (lang + '.traineddata') for lang in languages + ['osd']])
        ocr = TesseractOcrOptions(lang=languages, path=str(models),
                                  force_full_page_ocr=bool(config.get('force_ocr', True)))
    else:
        raise ValueError('ocr must be rapidocr or tesseract')
    weights = [p for p in sorted(folder.rglob('*')) if p.is_file() and p.suffix in ('.safetensors', '.bin', '.json', '.yaml')]
    inventory += [dict(path=p.relative_to(folder).as_posix(), sha256=digest(p.read_bytes()), bytes=p.stat().st_size) for p in weights]
    do_ocr = config.get('do_ocr', True)
    if not isinstance(do_ocr, bool):
        raise ValueError('do_ocr must be true or false')
    # do_ocr=false uses only the PDF's text layer; for born-digital PDFs where OCR crashes
    options = PdfPipelineOptions(artifacts_path=folder, ocr_options=ocr, do_ocr=do_ocr,
        enable_remote_services=False, allow_external_plugins=False,
        accelerator_options=AcceleratorOptions(device=AcceleratorDevice.CPU, num_threads=threads))
    converter = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)})
    settings = dict(tool='docling', version=version('docling'), core_version=version('docling-core'),
                    ocr=engine, settings=options.model_dump(mode='json'), models=inventory,
                    network='Local models; remote services/plugins off; HF offline and Python socket blocking. No network blocking at OS level.')
    settings['versions'] = {name: version(name) for name in ['torch', 'pypdf', 'pypdfium2']}
    if engine == 'tesseract':
        import tesserocr
        settings['versions'].update(tesserocr=version('tesserocr'), tesseract=tesserocr.tesseract_version().splitlines()[0])
    else:
        settings['versions'].update(rapidocr=version('rapidocr'), onnxruntime=version('onnxruntime'))
    return converter, settings

def instructions(engine):
    """What the agent does when the extraction crashes without a Python error."""
    if engine == 'rapidocr':
        return ('If Docling crashed here (exit code 245 or -11 is SIGSEGV), it is almost always RapidOCR. First try again: '
                'the crashes do not depend on the page and image size alone. Born-digital PDF '
                'with a full text layer: run with "do_ocr": false in a copy of pdf-config. Scan: use '
                + own_term('.local') + '/pdf-config-tesseract.json. Single pages can be read with ocr_image.py, which isolates RapidOCR.')
    return 'If Docling crashed here, run the page again and see ' + term('crash.txt') + ' for the place in the code.'

def prepare(pdf, output, config, converter=None):
    pdf, output = Path(pdf).resolve(), Path(output).resolve()
    if output.exists():
        raise FileExistsError('The work folder already exists; raw results are not overwritten')
    native = extract(pdf)
    source_hash = native['source_sha256']
    with offline():
        if converter is None:
            converter, settings = initialize(config)
        else:
            converter, settings = converter
        from docling_core.types.doc import ContentLayer
        output.mkdir(parents=True, exist_ok=False)
        crash = (output / term('crash.txt')).open('w', encoding='utf-8')
        faulthandler.enable(file=crash)  # a SIGSEGV in a C extension leaves a stack trace here
        try:
            write_json(output / 'raw-pdf.json', native)
            write_json(output / 'extraction.json', settings)
            artifacts = ['raw-pdf.json', 'extraction.json']
            reviews = {}
            for entry in native['pages']:
                p = entry['page']
                folder = output / 'docling-pages'
                folder.mkdir(exist_ok=True)
                marker = output / term('page-in-progress.json')
                marker.write_text(json.dumps(dict(page=p, page_count=len(native['pages']), ocr=settings.get('ocr'),
                                                  instructions=instructions(settings.get('ocr'))), ensure_ascii=False, indent=2) + '\n',
                                  encoding='utf-8')
                result = converter.convert(pdf, page_range=(p, p))
                if str(result.status).split('.')[-1].lower() != 'success' or result.errors:
                    raise ValueError(f'Docling could not extract all of PDF page {p}: {result.status}')
                doc = result.document
                jsonpath = folder / f'{p:03d}.json'
                write_json(jsonpath, doc.export_to_dict())
                raw = doc.export_to_markdown(traverse_pictures=True)
                alltext = doc.export_to_markdown(traverse_pictures=True,
                    included_content_layers={ContentLayer.BODY, ContentLayer.FURNITURE})
                for suffix, text in [('reading', raw), ('all-text', alltext)]:
                    with (folder / f'{p:03d}-{suffix}.txt').open('x', encoding='utf-8') as stream:
                        stream.write(text)
                image = output / f'page-{p:03d}.png'
                render_pdf(pdf, p, int(config.get('dpi', 144))).save(image)
                metadata = [x.get('text', '') for x in doc.export_to_dict().get('texts', []) if x.get('content_layer') == 'furniture']
                reviews[str(p)] = dict(source_sha256=source_hash, page=p,
                    raw_file=f'docling-pages/{p:03d}-reading.txt', raw_text_sha256=digest(raw),
                    reading_file=f'docling-pages/{p:03d}' + term('-checked.txt'), reading_sha256=digest(raw),
                    render_sha256=digest(image.read_bytes()), status=term('not-rechecked'),
                    reviewer=UNKNOWN, date=None, agent=UNKNOWN, model=UNKNOWN,
                    model_version=UNKNOWN, model_id=UNKNOWN, observations=[], seen_as=None,
                    image_needed=image_required(raw, term('checked')),
                    issues=[NAMES.text('prepare_review_unchecked')],
                    changes=[], preserved_metadata=metadata)
                artifacts += [str(x.relative_to(output).as_posix()) for x in [jsonpath, folder / f'{p:03d}-reading.txt', folder / f'{p:03d}-all-text.txt']]
            if digest(pdf.read_bytes()) != source_hash:
                raise ValueError('The PDF changed during extraction; the work result must not be used')
            write_json(output / 'reviews-template.json', reviews)
            write_json(output / 'bundle.json', dict(format='docling-bank-input-v1', source_sha256=source_hash,
                total_pages=len(native['pages']), artifacts={name: digest((output / name).read_bytes()) for name in artifacts}))
        except Exception as error:
            write_json(output / 'failure.json', dict(error=type(error).__name__, detail=str(error)))
            raise
        finally:
            faulthandler.disable()
            crash.close()
            for name in (term('crash.txt'), term('page-in-progress.json')):
                (output / name).unlink(missing_ok=True)
    return dict(status=term('draft-for-page-check'), bundle=str(output), pages=len(native['pages']), source_sha256=source_hash)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pdf', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--config', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(prepare(args.pdf, args.output, json.loads(args.config.read_text(encoding='utf-8'))), ensure_ascii=False, indent=2))

if __name__ == '__main__':
    main()
