"""Bounded local PDF trial: unchanged PDF, raw extract and a traceable reading draft.
No bank notes are updated. No models are downloaded. The destination must be new.
"""
import argparse
import json
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
import subprocess
import sys
from importlib.metadata import version
from text_check import digest

def dump(path, value):
    with Path(path).open('x', encoding='utf-8') as f:
        json.dump(value, f, ensure_ascii=False, indent=2);f.write('\n')

def record_failure(path, error):
    path=Path(path)
    if path.exists():
        incomplete=path.with_name(path.name+'.incomplete')
        path.rename(incomplete)
        error={**error,'incomplete_raw_file':incomplete.name}
    dump(path,error)


def extract(pdf):
    from pypdf import PdfReader
    import pdf_limits; pdf_limits.raise_parsing_limit()
    reader=PdfReader(pdf)
    if reader.is_encrypted and not reader.decrypt(''):
        raise ValueError('The PDF needs a password; the original is not changed')
    return {'format':'raw-pdf-text-v1','source_sha256':digest(Path(pdf).read_bytes()),
            'extractor':'pypdf','extractor_version':version('pypdf'),
            'pages':[{'page':i,'text':p.extract_text() or ''} for i,p in enumerate(reader.pages,1)]}

def apply_review(text, review, source_hash, raw_hash, page):
    """Correct only an exact raw version; record every visibly justified change."""
    if not review:return text, [], term('not-rechecked'), [NAMES.text('pdf_three_layers_unreviewed_issue')]
    if any(review.get(k)!=v for k,v in [('source_sha256',source_hash),('raw_text_sha256',raw_hash),('page',page)]):
        raise ValueError('Outdated page review: source, raw text or page differs')
    if not review.get('reviewer') or not review.get('date'):
        raise ValueError('A page review needs a reviewer and a date')
    import datetime
    try:datetime.date.fromisoformat(str(review['date']))
    except (ValueError,TypeError):raise ValueError('The page review date must be YYYY-MM-DD')
    if not isinstance(review['reviewer'],str) or not isinstance(review.get('changes',[]),list):
        raise ValueError('A page review needs text in reviewer and a list of changes')
    changes=[]
    for number,change in enumerate(review.get('changes',[]),1):
        if not isinstance(change,dict):raise ValueError('Each change must be an object')
        before=change.get('before');after=change.get('after')
        unique=isinstance(before,str) and ((before=='' and text=='') or (before!='' and text.count(before)==1))
        if not unique or not isinstance(after,str) or not isinstance(change.get('reason'),str) or not change['reason'].strip():
            # The refusal says which of the requirements failed.
            if isinstance(before,str) and before!='' and isinstance(after,str) and text.count(before)!=1:
                raise ValueError(f'A change needs a unique before/after and a reason: the before-text of change {number} '
                    f'stands {text.count(before)} times in the text at that point, not exactly once. Give each correction '
                    'its own surrounding text, and write a hard space (U+00A0) or a soft hyphen (U+00AD) as it stands in '
                    f'the raw text: {before[:60]!r}')
            raise ValueError(f'A change needs a unique before/after and a reason (change {number})')
        text=text.replace(before,after,1);changes.append(change)
    if review.get('reading_sha256')!=digest(text):
        raise ValueError('The reading hash does not match the page review: reading_sha256 is the SHA-256 of the exact '
            'corrected UTF-8 text, with no spaces or line breaks trimmed (apply_page_check.py computes it)')
    issues=review.get('issues',[])
    if not isinstance(issues,list) or any(not isinstance(x,str) or not x.strip() for x in issues):
        raise ValueError('Specific open items must be a list of non-empty texts')
    status=review.get('status')
    if status not in [term('checked'),term('partly-checked')] or (status==term('checked') and issues):
        raise ValueError('A page with open items cannot be marked ' + term('checked'))
    if status==term('partly-checked') and not issues:raise ValueError('A partial review needs specific open items')
    return text,changes,status,issues

def build(bundle, selected, reviews=None, title=None):
    """Only selected pages are included. Pages not selected are listed explicitly as missing."""
    title=title or NAMES.text('pdf_three_layers_trial_title')
    bundle=Path(bundle);data=json.loads((bundle/'raw-pdf.json').read_text(encoding='utf-8'))
    sh=digest((bundle/'original.pdf').read_bytes())
    if sh!=data['source_sha256']:raise ValueError('Original PDF and raw extract do not match')
    pages={p['page']:p['text'] for p in data['pages']}
    selected=sorted(set(selected))
    if not selected or not set(selected)<=pages.keys():raise ValueError('Invalid page selection')
    reviews=reviews or {};metadata=list(dict.fromkeys(item for review in reviews.values() for item in review.get('preserved_metadata',[])));manifest={'format':term('ocr-trial-v1'),'source_sha256':sh,
        'raw_pdf_sha256':digest((bundle/'raw-pdf.json').read_bytes()),'coverage':term('excerpt'),'pages':[],
        'not_in_reading':[p for p in pages if p not in selected]}
    md=[f'# {title}', '', NAMES.text('pdf_three_layers_trial_intro'),
        NAMES.text('pdf_three_layers_trial_preserved'),
        NAMES.text('pdf_three_layers_trial_original',sha256=sh),
        NAMES.text('pdf_three_layers_trial_omitted',pages=', '.join(map(str,manifest['not_in_reading'])) or NAMES.text('pdf_three_layers_trial_none')), '']
    if metadata:
        manifest['preserved_metadata']=metadata
        md+=['## '+NAMES.text('pdf_three_layers_trial_metadata_heading'),'']+['- '+x for x in metadata]+['']
    for p in selected:
        native=pages[p];basis='native';rawtext=native;inputs={}
        for engine in ['tesseract','rapidocr']:
            path=bundle/f'page-{p:03d}-{engine}.json'
            if path.exists():
                result=json.loads(path.read_text(encoding='utf-8'));inputs[engine]={'file':path.name,'sha256':digest(path.read_bytes()),'error':result.get('error')}
                if len(native.strip())<100 and engine=='tesseract' and result.get('text'):
                    rawtext=result['text'];basis=engine
        review=reviews.get(str(p))
        text,changes,status,issues=apply_review(rawtext,review,sh,digest(rawtext),p)
        if not review:
            if basis=='tesseract':issues+=[NAMES.text('pdf_three_layers_trial_ocr_issue')]
            else:issues+=[NAMES.text('pdf_three_layers_trial_native_issue')]
        pm={'page':p,'basis':basis,'raw_text_sha256':digest(rawtext),'reading_sha256':digest(text),
            'status':status,'issues':issues,'changes':changes,'ocr_inputs':inputs}
        if review:pm['review']=review
        manifest['pages'].append(pm)
        md.extend([f'<a id="{term("pdf-page-")}{p}"></a>','## '+NAMES.text('pdf_contract_page_heading',page=p), '',NAMES.text('pdf_three_layers_trial_status',status=status,basis=basis),
                   NAMES.text('pdf_three_layers_trial_links',page=p), ''])
        if issues:md+=[NAMES.text('pdf_three_layers_trial_open_items')]+['- '+x for x in issues]+['']
        # HTML characters are escaped; the raw text and its hash are kept separately. Pre keeps spaces and rows.
        import html
        md+=['<pre>'+html.escape(text)+'</pre>','']
    if not manifest['not_in_reading'] and all(p['status']==term('checked') for p in manifest['pages']):manifest['coverage']=term('full')
    else:manifest['coverage']=term('excerpt') if manifest['not_in_reading'] else term('partial')
    return '\n'.join(md), manifest

def prepare(pdf, out, selected, modeldirs, dpi=240):
    from ocr_image import render_pdf
    pdf=Path(pdf);out=Path(out)
    # No partial destinations on an invalid page selection or an unreadable PDF.
    raw=extract(pdf);total=len(raw['pages']);selected=sorted(set(selected))
    if not selected or min(selected)<1 or max(selected)>total:raise ValueError('Invalid page selection')
    out.mkdir(parents=True,exist_ok=False)
    with (out/'original.pdf').open('xb') as f:f.write(pdf.read_bytes())
    dump(out/'raw-pdf.json',raw)
    for p in selected:
        image=render_pdf(out/'original.pdf',p,dpi);imagepath=out/f'page-{p:03d}.png';image.save(imagepath)
        for engine,models in modeldirs.items():
            dest=out/f'page-{p:03d}-{engine}.json'
            command=[sys.executable,str(Path(__file__).with_name('ocr_image.py')),str(imagepath),
                '--engine',engine,'--models',str(models),'--output',str(dest)]
            try:
                proc=subprocess.run(command,capture_output=True,text=True, encoding='utf-8',timeout=180)
                if proc.returncode:record_failure(dest,{'error':'process-exit-'+str(proc.returncode),'detail':proc.stderr[-3000:]})
            except subprocess.TimeoutExpired:record_failure(dest,{'error':'timeout','seconds':180})
    return out

def main():
    ap=argparse.ArgumentParser(description=__doc__);sub=ap.add_subparsers(dest='cmd',required=True)
    p=sub.add_parser('prepare');p.add_argument('pdf',type=Path);p.add_argument('output',type=Path)
    p.add_argument('--pages',type=int,nargs='+',required=True);p.add_argument('--dpi',type=int,default=240)
    p.add_argument('--tesseract-models',type=Path);p.add_argument('--rapidocr-models',type=Path)
    p=sub.add_parser('build');p.add_argument('bundle',type=Path);p.add_argument('--pages',type=int,nargs='+',required=True)
    p.add_argument('--reviews',type=Path);p.add_argument('--title')
    args=ap.parse_args()
    if args.cmd=='prepare':
        models={k:v for k,v in [('tesseract',args.tesseract_models),('rapidocr',args.rapidocr_models)] if v}
        prepare(args.pdf,args.output,args.pages,models,args.dpi)
    else:
        reviews=json.loads(args.reviews.read_text(encoding='utf-8')) if args.reviews else None
        text,manifest=build(args.bundle,args.pages,reviews,args.title)
        # Never overwrite an earlier reading edition or its manifest.
        if any((args.bundle/name).exists() for name in [term('reading-edition.md'),term('reading-manifest.json')]):
            raise FileExistsError('A reading edition already exists; use a new trial copy')
        with (args.bundle/term('reading-edition.md')).open('x',encoding='utf-8') as f:f.write(text)
        dump(args.bundle/term('reading-manifest.json'),manifest)
        print(json.dumps({'coverage':manifest['coverage'],'pages':len(manifest['pages'])}))

if __name__=='__main__':main()
