#!/usr/bin/env python3
"""Check and text extraction of the sources' material. --check changes nothing in the bank.

  python3 00-System/scripts/prepare_sources.py --check --all --report <path>
  python3 00-System/scripts/prepare_sources.py --check --source <title>
  python3 00-System/scripts/prepare_sources.py --extract --titles <file> --date <date> [--apply] [--refresh]
  python3 00-System/scripts/prepare_sources.py --extract --source <title> --material <path> --date <date> [--apply] [--refresh]
  python3 00-System/scripts/prepare_sources.py --extract --source <title> --text-layer --pdf-work <work folder>

--text-layer is the route for a short browser printout with a clean text layer: the raw bundle is made from
the PDF's own text layer without Docling, the page comparison checks the pages against the page image, and only pages where it
reports a deviation (invisible text, images on the page or almost no text) are rendered as images. The bundle is
published with --publish-pdf like a Docling bundle, with the same hash, version and citation requirements.

Result per source: ready, repair or awaiting (values in the bank's language). These are report outcomes, not source statuses.
Text-poor pages are a heuristic, not proof of an OCR error.

--check stores PDF facts (pages, characters, text-poor pages) in .local/cache/pdf-facts.json keyed by the PDF's
SHA-256, the pypdf version and the threshold for text-poor pages. The hash is computed every time, so
a changed PDF is read again; a new pypdf version reads everything again. --no-cache reads all PDFs.
"""
import argparse,collections,datetime,hashlib,json,re,sys,unicodedata
from pathlib import Path
import bank_schema
from bank_schema import term, own_term  # values and keys in the bank's language; own_term for .local/
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
UNKNOWN = NAMES.field('marker', 'unknown')  # the marker for unknown in the bank's language
from source_paths import bank_files,source_notes,reading_path,find_source,has_sender,active_block_links
import yaml
import note_io
ROOT=Path(__file__).resolve().parents[2]
ORIGINAL={term('original-file'),term('full-source-text'),term('transcript'),term('excerpt')}
# Images are not read as text; they are prepared through their PDF wrapping.
IMAGE_EXTENSIONS={'.jpg','.jpeg','.png','.gif','.webp','.tif','.tiff','.heic'}
POOR=100
EXTRACTOR='1'
SEEN=set()
def norm(s):return unicodedata.normalize('NFC',str(s))
def meta(p):
 t=p.read_text(encoding='utf-8');e=t.find('\n---',3)
 return yaml.safe_load(t[3:e]) or {}
def renewed_front(existing,front):
 """The front matter of a renewed reading edition. The fields and values are the rebuilt ones, as before:
 a field the rebuild does not set is dropped, because the text it described (a presentation form, say) is replaced.
 But an existing edition is read as it stands and gets the values field by field, so note_io leaves every line
 whose value is unchanged byte for byte; a new edition gets the front matter in full."""
 if not existing:return front
 t=existing.read_text(encoding='utf-8');e=t.find('\n---',3)
 out=note_io.Front.of({k:v for k,v in (yaml.safe_load(t[3:e]) or {}).items() if k in front},t[3:e]+'\n')
 out.update(front)
 return out
def front_text(front):
 """Field by field through note_io for an edition read from the bank; a new edition is dumped in full as before."""
 if getattr(front,'front_text',None) is None:return yaml.safe_dump(front,allow_unicode=True,sort_keys=False,width=1000)
 return note_io.front_matter(front)
def pdf_facts(path):
 from pypdf import PdfReader
 import pdf_limits; pdf_limits.raise_parsing_limit()
 r=PdfReader(str(path))
 if r.is_encrypted and not r.decrypt(''):return {'encrypted':True}
 pages=[len((x.extract_text() or '').strip()) for x in r.pages]
 return {'pages':len(pages),'chars':sum(pages),'poor_pages':[i+1 for i,n in enumerate(pages) if n<POOR]}
PDF_CACHE=None  # {'file': path, 'data': {key: facts}, 'changed': bool, 'use': bool}
def pdf_cache(root,use_count=True):
 """Load the PDF facts cache once per run. An unreadable cache is simply empty."""
 global PDF_CACHE
 if PDF_CACHE is None:
  from local_env import local_dir
  f=local_dir(root)/'cache'/own_term('pdf-facts.json')
  try:data=json.loads(f.read_text(encoding='utf-8')) if use_count else {}
  except (OSError,ValueError):data={}
  PDF_CACHE=dict(file=f,data=data if isinstance(data,dict) else {},changed=False,use=use_count)
 return PDF_CACHE
def cached_pdf_facts(root,path,digest):
 """pdf_facts for a PDF with a known hash. Only successful reads are stored; failures are retried next time."""
 from importlib.metadata import version
 c=pdf_cache(root);key='%s|pypdf %s|poor %d'%(digest,version('pypdf'),POOR)
 if c['use'] and key in c['data']:return dict(c['data'][key])
 facts=pdf_facts(path);c['data'][key]=facts;c['changed']=True
 return dict(facts)
def save_pdf_cache():
 c=PDF_CACHE
 if not c or not c['changed']:return
 c['file'].parent.mkdir(parents=True,exist_ok=True);tmp=c['file'].with_suffix('.tmp')
 tmp.write_text(json.dumps(c['data'],sort_keys=True),encoding='utf-8');tmp.replace(c['file'])
def text_facts(path):
 raw=path.read_text(encoding='utf-8',errors='replace');out={'chars':len(raw)}
 if raw.startswith('---\n') and re.search(r'^(type|id): ',raw[:600],re.M):out['looks_like_note']=True
 if path.suffix.lower()=='.json':
  try:json.loads(raw)
  except ValueError:out['bad_json']=True
 return out
def check_material(root,m,shrunk):
 path=m.get('path');out=dict(kind=m.get('kind'),path=path,issues=[])
 if not path:out['issues'].append('NO_FILE_PATH');return out
 f=root/path
 if not f.is_file():out['issues'].append('MISSING_FILE');return out
 data=f.read_bytes();digest=hashlib.sha256(data).hexdigest();out['sha256']=digest
 if digest!=m.get('sha256'):out['issues'].append('HASH_MISMATCH')
 if norm(path) in shrunk:out['shrunk']=True
 try:
  if f.suffix.lower() in IMAGE_EXTENSIONS:out['image']=True;return out
  if f.suffix.lower()=='.pdf':
   facts=cached_pdf_facts(root,f,digest);out.update(facts)
   if facts.get('encrypted'):out['issues'].append('ENCRYPTED')
   elif not facts['chars']:out['issues'].append('NO_PDF_TEXT')
   elif facts['poor_pages']:out['issues'].append('POOR_PAGES')
  else:
   facts=text_facts(f);out.update(facts)
   if facts.get('bad_json'):out['issues'].append('BAD_JSON')
   if facts.get('looks_like_note') and m.get('kind') in ORIGINAL and not reading_path(path):out['issues'].append('NOTE_AS_ORIGINAL')
   if not facts['chars']:out['issues'].append('EMPTY_TEXT')
 except Exception as e:out['issues'].append('UNREADABLE');out['error']=type(e).__name__
 return out
def check_source(root,p,shrunk):
 d=meta(p);mats=[check_material(root,m,shrunk) for m in d.get('materials') or []]
 issues=[];orig=[m for m in mats if m['kind'] in ORIGINAL and 'MISSING_FILE' not in m['issues'] and not reading_path(m.get('path',''))]
 if not orig:issues.append('NO_ORIGINAL')
 if str(d.get('url')) in (UNKNOWN,'None'):issues.append('NO_URL')
 if str(d.get('published')) in (UNKNOWN,'None'):issues.append('NO_DATE')
 if not has_sender(d):issues.append('NO_AUTHOR')
 text=[m for m in mats if reading_path(m.get('path') or '')]
 bad={'HASH_MISMATCH','MISSING_FILE','UNREADABLE','ENCRYPTED','NOTE_AS_ORIGINAL','BAD_JSON'}
 hard=[i for m in orig for i in m['issues'] if i in bad]
 if not orig:result=term('awaiting')
 elif text and not hard and not any(m['issues'] for m in text):result=term('ready')
 else:result=term('repair')
 # A green file check is not a text approval.
 for material in text:
  path=root/material['path'];rd=meta(path)
  if rd.get('presentation')==term('clean-v1'):
   try:
    from source_form import inspect_generic
    inspect_generic(root,path)
   except (ValueError,KeyError,TypeError,OSError) as error:
    issues.append(term('READING_FORM_OUTDATED'));result=term('repair');material['text_error']=str(error)
  if rd.get('format')==term('source-extract-v3'):
   try:
    from pdf_contract import inspect_reading
    controlled=inspect_reading(root,path)
    if controlled['manifest']['partial_pages']:
     issues.append(term('PDF_PAGE_OPEN_ITEMS'));result=term('repair')
   except (ValueError,KeyError,TypeError,OSError,ImportError) as error:
    issues.append(term('PDF_PAGE_CHECK_OUTDATED'));result=term('repair')
    material['text_error']=str(error)
 if not text and orig:issues.append('MISSING_TEXT')
 return dict(source_id=d.get('id'),title=p.stem,kind=d.get('kind'),result=result,issues=issues,materials=mats)
def escape(s):
 # Extracted text is data: it must not create links, headings, tags, blocks or html.
 s=s.replace('\\','\\\\').replace('[[','\\[\\[').replace(']]','\\]\\]').replace('<','\\<').replace('%%','\\%\\%').replace('==','\\=\\=')
 s=re.sub(r'(?<![\w&])#(?=\w)',r'\\#',s)
 s=re.sub(r'^(\s*)(#{1,6}\s|-{3,}\s*$|>|[-*+]\s|\d+\.\s)',lambda m:m.group(1)+'\\'+m.group(2),s)
 return re.sub(r'\^(?=[\w-]+\s*$)',r'\\^',s)
def paragraphs(page):
 lines=[l.strip() for l in page.split('\n')];width=max([len(l) for l in lines]+[1]);out=[];cur=''
 for l in lines:
  if not l:
   if cur:out.append(cur);cur=''
   continue
  cur=f'{cur} {l}'.strip()
  if re.search(r'[.!?:»"”)]$',l) and len(l)<0.75*width:out.append(cur);cur=''
 if cur:out.append(cur)
 return out
def chunks(text,words=120):
 sents=re.split(r'(?<=[.!?])\s+|\s+(?=>>)',text.strip());out=[];cur=''
 for s in sents:
  cur=f'{cur} {s}'.strip()
  if len(cur.split())>=words:out.append(cur);cur=''
 if cur:out.append(cur)
 return out
def clock(sec):
 s=int(sec);return f'{s//3600:02d}:{s%3600//60:02d}:{s%60:02d}'
def read_sections(f):
 # Returns [(heading, [paragraphs])], number of pages and text-poor pages.
 ext=f.suffix.lower()
 if ext=='.pdf':
  from pypdf import PdfReader
  import pdf_limits; pdf_limits.raise_parsing_limit()
  r=PdfReader(str(f));secs=[];poor=[]
  for i,p in enumerate(r.pages,1):
   t=(p.extract_text() or '').strip()
   if len(t)<POOR:poor.append(i)
   secs.append((NAMES.text('prepare_heading_page',page=i),paragraphs(t)))
  return secs,len(r.pages),poor
 raw=f.read_text(encoding='utf-8',errors='replace')
 if ext=='.json':
  d=json.loads(raw)
  if 'snippets' in d:
   secs=[];cur=[];t0=0
   for s in d['snippets']:
    if cur and s['start']-t0>=60:secs.append((clock(t0),[' '.join(cur)]));cur=[]
    if not cur:t0=s['start']
    cur.append(s['text'].replace('\n',' '))
   if cur:secs.append((clock(t0),[' '.join(cur)]))
   return secs,None,[]
  from source_formats import is_x,x_sections
  if is_x(d):
   secs,_=x_sections(d);return secs,None,[]
  body=str(d.get('jina') or '')
  if 'Markdown Content:' in body:body=body.split('Markdown Content:',1)[1]
  if not body.strip():body=re.sub(r'<[^>]+>',' ',str((d.get('oembed') or {}).get('html','')))
  return [(NAMES.text('source_formats_heading_text'),[p.strip() for p in re.split(r'\n\s*\n',body) if p.strip()])],None,[]
 if ext=='.xml':
  import xml.etree.ElementTree as ET
  root=ET.fromstring(raw)
  if root.tag.rsplit('}',1)[-1]=='article':
   from source_formats import jats_sections
   return jats_sections(raw)[0],None,[]
  secs=[]
  for sec in root.iter('sec'):
   title=''.join(sec.findtext('title') or NAMES.text('prepare_heading_section'));ps=[' '.join(''.join(p.itertext()).split()) for p in sec.findall('p')]
   if ps:secs.append((title,ps))
  return secs,None,[]
 # A video transcript saved as text has the title and a watch link above this heading; the text is what follows it.
 body=raw.split('## Transcript',1)[-1]
 ps=[p.strip() for p in re.split(r'\n\s*\n',body) if p.strip()]
 return [(NAMES.text('source_formats_heading_text'),[c for p in ps for c in chunks(p)])],None,[]
def language_guess(sample,root=ROOT):
 """English when common English words are frequent, otherwise the bank's content language; unknown when that is English too.
 Why: only English can be told apart without word lists for every language, and most other sources are in the content language."""
 words=re.findall(r'\w+',sample)
 if words and len(re.findall(r'\b(the|and|that|of|is|to)\b',sample))/len(words)>=0.05:return 'en'
 lang=bank_schema.content_language(root)
 return lang if lang!='en' else UNKNOWN
def material_notes(f):
 # Short, agent-marked caveats about content the extract cannot render.
 ext=f.suffix.lower()
 try:
  if ext=='.json':
   d=json.loads(f.read_text(encoding='utf-8'))
   from source_formats import is_x,x_sections
   if 'snippets' not in d and is_x(d):return x_sections(d)[1]
  if ext=='.xml':
   raw=f.read_text(encoding='utf-8')
   from source_formats import jats_sections
   import xml.etree.ElementTree as ET
   if ET.fromstring(raw).tag.rsplit('}',1)[-1]=='article':return jats_sections(raw)[1]
 except (ValueError,OSError):return []
 return []
def extractor_version(f):
 # '2': an X post cleaned of platform elements. '3': a JATS XML article with author notes and the Received/Accepted
 # date line. Other formats have EXTRACTOR.
 ext=f.suffix.lower()
 if ext=='.xml':return '3'
 if ext=='.json':
  try:d=json.loads(f.read_text(encoding='utf-8'))
  except ValueError:return EXTRACTOR
  from source_formats import is_x
  if 'snippets' not in d and is_x(d):return '2'
 return EXTRACTOR
TEXT_LAYER_VERSION='2'  # images of any size and vector graphics require a page image
FIGURE=0.02  # share of the page an image must cover to count as a figure
VECTOR=50   # drawn paths on a page before it counts as having vector graphics (diagram, QR code); text pages have 0–20
def page_graphics(pdf):
 """Per page: figures (images covering more than FIGURE of the page), images (all raster images, also small ones) and paths (vector graphics)."""
 import pypdfium2 as pdfium
 import pypdfium2.raw as raw
 doc=pdfium.PdfDocument(str(pdf));out={}
 try:
  for n in range(1,len(doc)+1):
   page=doc[n-1]
   try:
    w,h=page.get_size();area=w*h or 1;g=dict(figures=0,images=0,paths_drawn=0)
    for obj in page.get_objects(max_depth=15):
     if obj.type==raw.FPDF_PAGEOBJ_IMAGE:
      g['images']+=1
      l,b,r,t=obj.get_bounds()
      if max(0,min(r,w)-max(l,0))*max(0,min(t,h)-max(b,0))/area>=FIGURE:g['figures']+=1
     elif obj.type==raw.FPDF_PAGEOBJ_PATH:g['paths_drawn']+=1
    out[n]=g
   finally:page.close()
 finally:doc.close()
 return out
def figures(pdf):
 """Images per page that cover at least FIGURE of the page."""
 return {p:g['figures'] for p,g in page_graphics(pdf).items()}
def graphics_reason(g):
 """Why a text-layer page must be seen as an image because of graphics, or None."""
 if g.get('images'):return 'the page has images that the text layer does not render'
 if g.get('paths_drawn',0)>=VECTOR:return 'the page has vector graphics (e.g. a diagram or QR code) that the text layer does not render'
 return None
def text_layer_package(pdf,out,without_docling=False):
 """Raw bundle for a short browser printout from the PDF's text layer. The same files as a Docling bundle, so
 publication and the validator use the same contract; the raw text is the text layer split into paragraphs, nothing else.
 without_docling: for a bank without the package pdf-full. A PDF of any length is taken, and a page without a
 usable text layer (empty, or a scan) is not refused: it gets a page image and the mark `transcription`, and the agent
 transcribes it from the image. The extraction is marked `without_docling`, and publication carries the marks on."""
 from pdf_three_layers import extract as text_layer_path
 from pdf_contract import image_required,SHORT_BROWSER_PRINTOUT,TEXT_LAYER_FORMAT,TRANSCRIPTION
 from page_compare import pdf_pages
 from importlib.metadata import version
 pdf=Path(pdf);out=Path(out)
 if out.exists():raise FileExistsError('The work folder already exists; raw results are not overwritten')
 native=text_layer_path(pdf);sha=native['source_sha256'];pages=native['pages']
 if len(pages)>SHORT_BROWSER_PRINTOUT and not without_docling:raise ValueError(f'The text-layer route is only for short browser printouts (at most {SHORT_BROWSER_PRINTOUT} pages); use Docling. Without the package pdf-full, and after the owner\'s no to adding it: --text-layer --without-docling')
 is_empty=[x['page'] for x in pages if not (x['text'] or '').strip()]
 if is_empty and not without_docling:raise ValueError(f'Page {is_empty} has no text layer; use Docling. Without the package pdf-full, and after the owner\'s no to adding it: --text-layer --without-docling')
 facts=pdf_pages(pdf);scan=[p for p,f in facts.items() if f.get('scanning')]
 if scan and not without_docling:raise ValueError(f'Page {scan} is a scan; the text layer is not clean, use Docling. Without the package pdf-full, and after the owner\'s no to adding it: --text-layer --without-docling')
 no_layer=set(is_empty)|set(scan)
 graphics=page_graphics(pdf)
 def dump(path,value):
  with path.open('x',encoding='utf-8') as f:json.dump(value,f,ensure_ascii=False,indent=2);f.write('\n')
 out.mkdir(parents=True);(out/'docling-pages').mkdir()
 dump(out/'raw-pdf.json',native)
 dump(out/'extraction.json',dict(tool=term('pdf-text-layer'),version=TEXT_LAYER_VERSION,extractor='pypdf',extractor_version=version('pypdf'),
  pypdfium2=version('pypdfium2'),method="The PDF's text layer split into paragraphs at line breaks; no Docling and no OCR.",
  **(dict(without_docling=True,transcribe_pages=sorted(no_layer),without_docling_reason='The package pdf-full was not installed. Pages without a usable text layer are transcribed from the page image by the agent and marked as such.') if without_docling else {})))
 artifacts=['raw-pdf.json','extraction.json'];reviews={};requires_list=[]
 import pypdfium2 as pdfium
 for x in pages:
  p=x['page'];text='\n\n'.join(paragraphs(x['text'].strip()))
  invisible=facts.get(p,{}).get('invisible') or []
  dump(out/f'docling-pages/{p:03d}.json',dict(format=term('text-layer-page-v1'),page=p,chars=len(x['text']),figures=graphics.get(p,{}).get('figures',0),images=graphics.get(p,{}).get('images',0),
   paths_drawn=graphics.get(p,{}).get('paths_drawn',0),vector_graphics=graphics.get(p,{}).get('paths_drawn',0)>=VECTOR,invisible=invisible))
  for suffix in ('reading','all-text'):
   with (out/f'docling-pages/{p:03d}-{suffix}.txt').open('x',encoding='utf-8') as f:f.write(text)
  artifacts+=[f'docling-pages/{p:03d}.json',f'docling-pages/{p:03d}-reading.txt',f'docling-pages/{p:03d}-all-text.txt']
  reason_text=(NAMES.text('prepare_no_text_layer') if p in no_layer else graphics_reason(graphics.get(p,{})) or ('the text layer has invisible text' if invisible else image_required(text,term('checked'))))
  from pdf_postprocess import ligatures
  lig_text,lig=ligatures(text)  # ligature characters as letters, as a machine proposal
  review=dict(source_sha256=sha,page=p,raw_file=f'docling-pages/{p:03d}-reading.txt',raw_text_sha256=digest_text(text),
   reading_file=f'docling-pages/{p:03d}' + term('-checked.txt'),reading_sha256=digest_text(lig_text),status=term('not-rechecked'),
   reviewer=UNKNOWN,date=None,agent=UNKNOWN,model=UNKNOWN,model_version=UNKNOWN,model_id=UNKNOWN,observations=[],seen_as=None,
   image_needed=reason_text,issues=[NAMES.text('prepare_review_unchecked')],changes=lig,preserved_metadata=[])
  if p in no_layer:review['transcription']=dict(method=TRANSCRIPTION,agent=UNKNOWN,model=UNKNOWN,model_id=UNKNOWN,date=None)
  if reason_text:
   # A page image only where the comparison requires it.
   doc=pdfium.PdfDocument(str(pdf))
   try:
    page=doc[p-1];bitmap=page.render(scale=2)
    try:bitmap.to_pil().save(out/f'page-{p:03d}.png')
    finally:bitmap.close();page.close()
   finally:doc.close()
   review['render_sha256']=hashlib.sha256((out/f'page-{p:03d}.png').read_bytes()).hexdigest();requires_list.append(p)
  reviews[str(p)]=review
 if hashlib.sha256(pdf.read_bytes()).hexdigest()!=sha:raise ValueError('PDF changed during extraction; the work result must not be used')
 dump(out/'reviews-template.json',reviews)
 dump(out/'bundle.json',dict(format=TEXT_LAYER_FORMAT,source_sha256=sha,total_pages=len(pages),
  artifacts={n:hashlib.sha256((out/n).read_bytes()).hexdigest() for n in artifacts}))
 return requires_list
def digest_text(text):return hashlib.sha256(text.encode('utf-8')).hexdigest()
def extract(root,title,date,apply,shrunk,refresh=False,pdf_options=None,actor=None,material=None):
 sys.path.insert(0,str(ROOT/'00-System/scripts'))
 from note_io import Note
 path=find_source(root,title);n=Note(path,date);d=n.meta;done=[]
 originals=[m for m in d.get('materials') or [] if m.get('kind') in ORIGINAL and m.get('path') and not reading_path(m['path'])]
 originals=[m for m in originals if Path(m['path']).suffix.lower() not in IMAGE_EXTENSIONS]  # the wrapping is prepared, not the image
 originals.sort(key=lambda m:(m.get('kind')!=term('original-file'),m['path']))
 # A whole booklet that the source's pages were split from is not prepared; the derived PDF is.
 split_off={str((m.get('processing') or {}).get('original_sha256')) for m in originals if str((m.get('processing') or {}).get('method','')).startswith(term('split-off'))}
 originals=[m for m in originals if m.get('sha256') not in split_off]
 if not originals:return [dict(title=title,status='no original')]
 chosen=[m for m in originals if m.get('kind')==term('original-file')] or [m for m in originals if m.get('kind')!=term('excerpt')] or originals
 chosen=list({m['sha256']:m for m in reversed(chosen)}.values())[::-1]
 numbered=list(enumerate(chosen,1))
 if material:
  # a specific material, e.g. an XML next to a PDF, can be chosen and renewed; the number follows the usual choice.
  want=norm(material)
  numbered=[(i,m) for i,m in enumerate(originals,1) if norm(m['path'])==want]
  if not numbered:raise ValueError('The material is not an original of the source: '+material)
  i0=next((i for i,m in enumerate(chosen,1) if norm(m['path'])==want),None)
  numbered=[(i0 or 1,numbered[0][1])]
 for i,m in numbered:
  f=root/m['path'];sha=hashlib.sha256(f.read_bytes()).hexdigest();key=shrunk.get(norm(m['path'])) or sha
  existing=next((root/x['path'] for x in d.get('materials',[]) if reading_path(x.get('path','')) and (meta(root/x['path']).get('material_path')==m['path'])),None)
  # Checked text must not silently be replaced by a new v1 extract.
  if existing and meta(existing).get('format')==term('source-extract-v3') and not (pdf_options and refresh):
   done.append(dict(title=title,path=existing.relative_to(root).as_posix(),status=term('protected-reading'),reason='A checked reading edition requires version preservation and a new page check; no files changed.'))
   continue
  if f.suffix.lower()=='.pdf':
   if sha!=m.get('sha256'):raise ValueError("The PDF original's registered hash does not match; resolve the change first")
   if not pdf_options:
    done.append(dict(title=title,path=m['path'],status=term('awaiting-docling'),reason='A PDF requires --pdf-config and --pdf-work (or --text-layer and --pdf-work for a short browser printout, or with --without-docling in a bank without the package pdf-full); no pypdf reading edition is written.'))
    continue
   import subprocess
   from pdf_contract import inside,read_json
   work=Path(pdf_options['work']).resolve()
   from source_paths import work_path_ok
   if not work_path_ok(root,work):raise ValueError('The PDF work folder must be in ' + own_term('.local') + '/ or outside the bank')
   if pdf_options.get('text_layer'):
    reduced=bool(pdf_options.get('without_docling'))
    out=work/d['id']/(sha[:12]+term('-text-layer-')+TEXT_LAYER_VERSION+('-without-docling' if reduced else ''))
    if out.exists():
     bundle=read_json(out/'bundle.json')
     if bundle['source_sha256']!=sha:raise ValueError('The work bundle has another PDF version')
     for name,h in bundle['artifacts'].items():
      if hashlib.sha256(inside(out,name).read_bytes()).hexdigest()!=h:raise ValueError('An existing raw result has changed')
     requires_list=[int(p) for p,r in read_json(out/'reviews-template.json').items() if r.get('image_needed')]
    else:requires_list=text_layer_package(f,out,reduced)
    done.append(dict(title=title,path=m['path'],status=term('draft-for-page-check'),bundle=str(out),image_needed=requires_list,
     reason=('Raw bundle from the text layer, made without Docling and marked as such. Look at the pages in image_needed as images; a page marked transcription in reviews-template.json has no usable text layer and is transcribed from its image. Compare the rest as text, and publish with --publish-pdf. The bank has not been changed yet.' if reduced else 'Raw bundle from the text layer (short browser printout). Look at the pages in image_needed as images, compare the rest as text, and publish with --publish-pdf. The bank has not been changed yet.')))
    continue
   config=Path(pdf_options['config']).resolve();settings=read_json(config)
   out=work/d['id']/(sha[:12]+'-'+hashlib.sha256(config.read_bytes()).hexdigest()[:12])
   if out.exists():
    bundle=read_json(out/'bundle.json')
    if bundle['source_sha256']!=sha:raise ValueError('The work bundle has another PDF version')
    for name,h in bundle['artifacts'].items():
     if hashlib.sha256(inside(out,name).read_bytes()).hexdigest()!=h:raise ValueError('An existing raw result has changed')
   else:
    command=[sys.executable,str(Path(__file__).with_name('pdf_docling.py')),str(f),str(out),'--config',str(config)]
    process=subprocess.run(command,capture_output=True,text=True, encoding='utf-8')
    if process.returncode:
     # a partial raw bundle is moved aside with a failure mark, so a new run can start
     aside=out.with_name(out.name+term('-failed-')+datetime.datetime.now().strftime('%Y%m%dT%H%M%S'))
     if out.exists():out.rename(aside)
     raise ValueError(f'Docling failed (return code {process.returncode}); partial raw results kept in {aside.name}. '
      'If OCR crashes on a born-digital PDF, try a configuration with "do_ocr": false. '+process.stderr[-2000:])
   done.append(dict(title=title,path=m['path'],status=term('draft-for-page-check'),bundle=str(out),reason='Review all pages and then publish with --publish-pdf. The bank has not been changed yet.'))
   continue
  try:secs,pages,poor=read_sections(f)
  except Exception as e:done.append(dict(title=title,path=m['path'],status='errors',error=type(e).__name__));continue
  words=sum(len(p.split()) for _,ps in secs for p in ps);name=NAMES.text('prepare_reading_title',title=title)+(f' {i}' if i>1 else '')
  coverage=term('excerpt') if m.get('kind')==term('excerpt') else term('partial') if poor and pages and len(poor)/pages>0.25 else term('full')
  sample=' '.join(p for _,ps in secs for p in ps[:3])[:4000].lower()
  lang=language_guess(sample,root)
  existing=next((root/x['path'] for x in d.get('materials',[]) if reading_path(x.get('path','')) and (meta(root/x['path']).get('material_path')==m['path'])),None)
  rel=existing.relative_to(root).as_posix() if existing else (path.parent/(NAMES.file('reading_edition')+(' '+str(i) if i>1 else '')+'.md')).relative_to(root).as_posix()
  uid=meta(existing)['id'] if existing else f'source-text-{key[:12]}'
  if not existing and uid in SEEN:uid+='-'+hashlib.sha256(d['id'].encode()).hexdigest()[:8]
  SEEN.add(uid)
  front=dict(id=uid,type='source_text',format=term('source-extract-v1'),origin='agent',method=NAMES.field('method', 'extracted'),created=meta(existing).get('created',date) if existing else date,updated=date,domains=d.get('domains'),source_ids=[d['id']],material_id=(meta(existing).get('material_id') if existing else None) or f'mat-{key}',material_path=m['path'],material_sha256=sha,coverage=coverage,language=lang,extractor=dict(name='pypdf' if f.suffix.lower()=='.pdf' else f.suffix.lower().lstrip('.'),version=extractor_version(f)),ocr_pages=[],poor_pages=poor)
  if pages:front['page_count']=pages
  if d.get('confidential') is True:front['confidential'],front['confidential_reasons']=True,list(d.get('confidential_reasons') or [])  # the source's mark and reasons
  # a renewal rebuilds the text from scratch, but the reading edition's earlier ai_history is kept.
  old_history=list(meta(existing).get('ai_history') or []) if existing else []
  if old_history:front['ai_history']=old_history
  import os
  original_link=Path(os.path.relpath(f,(root/rel).parent)).as_posix()
  source_link=path.relative_to(root).with_suffix('').as_posix()
  lines=[f'# {name}','',NAMES.text('prepare_reading_intro',source_link=source_link,title=title,original_link=original_link),'']
  lines+=[x for n in material_notes(f) for x in (NAMES.text('prepare_reading_remark',note=n),'')]
  for s,(head,ps) in enumerate(secs,1):
   lines+=[f'## {head}','']
   if not ps:lines+=[NAMES.text('prepare_reading_empty_page'),'']
   for b,p in enumerate(ps,1):lines+=[f'{escape(p)} ^p{s:04d}-b{b:04d}','']
  front=renewed_front(existing,front)
  text='---\n'+front_text(front)+'---\n'+'\n'.join(lines).rstrip()+'\n'
  out=root/rel;digest=hashlib.sha256(text.encode()).hexdigest()
  done.append(dict(title=title,path=rel,kind=m.get('kind'),pages=pages,words=words,poor=len(poor),coverage=coverage,language=lang,status='ready to write'))
  full=note_io.take_fallbacks()
  if full:done[-1]['written_in_full']=full  # the front matter could not be written field by field
  if apply and refresh and any(x.get('path')==rel for x in d.get('materials') or []):
   before=out.read_bytes()
   if before==text.encode('utf-8'):
    done[-1]['status']=term('unchanged');continue
   # New paragraphs get new numbers: old block links must not silently point to other text.
   linked=active_block_links(root,out)
   if linked:raise ValueError('Active old block links to the reading edition; resolve them before renewal: '+', '.join(linked[:5]))
   if actor:
    from pdf_publish import actor_event
    front['ai_history']=old_history+[actor_event(actor,uid,date,[NAMES.text('prepare_scope_renewed',path=m['path'],version=extractor_version(f),folder=NAMES.sub('historic_notes'))])]
    text='---\n'+front_text(front)+'---\n'+'\n'.join(lines).rstrip()+'\n'
    digest=hashlib.sha256(text.encode()).hexdigest()
   hist=out.parent/NAMES.sub('historic_notes')/(NAMES.text('edition_before_refresh',name=NAMES.file('reading_edition'),date=date)+' — '+hashlib.sha256(before).hexdigest()[:16])
   hist.mkdir(parents=True,exist_ok=True)
   if not (hist/term('Reading-edition-before.txt')).exists():(hist/term('Reading-edition-before.txt')).write_bytes(before)
   out.write_text(text,encoding='utf-8')
   full=note_io.take_fallbacks()
   if full:done[-1]['written_in_full']=full
   else:done[-1].pop('written_in_full',None)
   # The renewal must also correct provenance: otherwise tool/date still claim the old extractor version.
   mats=[dict(x) for x in (n.meta.get('materials') or [])]
   for mm in mats:
    if mm.get('path')==rel:
     mm['sha256']=digest;mm['bytes']=len(text.encode())
     prov=dict(mm.get('provenance') or {});prov['tool']=f'prepare_sources {extractor_version(f)}';prov['date']=date;mm['provenance']=prov
   n.set_items('materials',yaml.safe_dump(mats,allow_unicode=True,sort_keys=False,width=1000).rstrip().split('\n'))
   if actor:
    from pdf_publish import actor_event
    n.events.append(actor_event(actor,n.meta['id'],date,[f'materials/{rel}']))
   n.write();n=Note(path,date)
   done[-1]['status']=term('renewed')
  elif apply and not any(x.get('path')==rel for x in d.get('materials') or []):
   out.parent.mkdir(exist_ok=True);out.write_text(text,encoding='utf-8')
   entry=yaml.safe_dump([dict(kind=term('transcript') if m.get('kind')==term('transcript') else term('excerpt') if coverage==term('excerpt') else term('full-source-text'),path=rel,sha256=digest,bytes=len(text.encode()),provenance=dict(derived_from=m['path'],tool=f'prepare_sources {extractor_version(f)}',date=date))],allow_unicode=True,sort_keys=False,width=1000).rstrip().split('\n')
   n.set_items('materials',n.items('materials')+entry);n.write();n=Note(path,date)
   done[-1]['status']='written'
 return done
def main():
 ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
 ap.add_argument('--check',action='store_true');ap.add_argument('--extract',action='store_true');ap.add_argument('--titles');ap.add_argument('--date');ap.add_argument('--apply',action='store_true');ap.add_argument('--refresh',action='store_true')
 ap.add_argument('--all',action='store_true');ap.add_argument('--source');ap.add_argument('--report');ap.add_argument('--root',default=str(ROOT));ap.add_argument('--no-cache',action='store_true',help='read all PDFs again and renew the cache')
 ap.add_argument('--pdf-config',type=Path);ap.add_argument('--pdf-work',type=Path)
 ap.add_argument('--material',help='bank path of the material to extract or renew, e.g. an XML next to a PDF');ap.add_argument('--text-layer',action='store_true',help="short browser printout: raw bundle from the PDF's text layer without Docling")
 ap.add_argument('--without-docling',action='store_true',help="with --text-layer, in a bank without the package pdf-full and after the owner's no to adding it: a PDF of any length, pages without a text layer are transcribed by the agent, and the reading edition is marked")
 ap.add_argument('--publish-pdf',type=Path);ap.add_argument('--reviews',type=Path);ap.add_argument('--actor',type=Path)
 ap.add_argument('--publish-form',action='store_true');ap.add_argument('--source-note',type=Path)
 ap.add_argument('--replace-reading',help="bank path of the reading edition that a new original of the same source replaces after the owner's decision (ingest-source step 2.2); it is renewed as a new version",default=None)
 a=ap.parse_args();root=Path(a.root)
 if a.publish_form:
  if not all([a.source,a.source_note,a.actor,a.date]):ap.error('--publish-form requires --source, --source-note, --actor and --date')
  from source_form import publish_form
  result=publish_form(root,a.source,a.source_note.read_text(encoding='utf-8'),json.loads(a.actor.read_text(encoding='utf-8')),a.date,a.apply)
  print(json.dumps(result,ensure_ascii=False,indent=2));return
 if a.publish_pdf:
  if not all([a.source,a.reviews,a.actor,a.date]):ap.error('--publish-pdf requires --source, --reviews, --actor and --date')
  from pdf_publish import publish
  result=publish(root,a.source,a.publish_pdf,a.reviews,json.loads(a.actor.read_text(encoding='utf-8')),a.date,a.apply,source_note=a.source_note.read_text(encoding='utf-8') if a.source_note else None,replaces=a.replace_reading)
  print(json.dumps(result,ensure_ascii=False,indent=2));return
 if a.extract:
  sp=root/term('03-Bank/curation/shrunk-attachments.json')
  shrunk={norm(x['path']):x['original_sha256'] for x in json.loads(sp.read_text(encoding='utf-8'))['files']} if sp.exists() else {}
  for p in bank_files(root,(NAMES.file('reading_edition') + '*.md')):SEEN.add(meta(p).get('id'))
  if not a.titles and not a.source:ap.error('--extract requires --titles or --source')
  titles=Path(a.titles).read_text(encoding='utf-8').split('\n') if a.titles else [a.source]
  if a.text_layer:
   if not a.pdf_work or a.pdf_config:ap.error('--text-layer is used with --pdf-work and without --pdf-config')
   pdf_options=dict(work=a.pdf_work,text_layer=True,without_docling=a.without_docling)
  else:
   if a.without_docling:ap.error('--without-docling is used with --text-layer')
   if bool(a.pdf_config)!=bool(a.pdf_work):ap.error('--pdf-config and --pdf-work are used together')
   pdf_options=dict(config=a.pdf_config,work=a.pdf_work) if a.pdf_config else None
  actor=json.loads(a.actor.read_text(encoding='utf-8')) if a.actor else None
  if a.material and len([t for t in titles if t.strip()])!=1:ap.error('--material is used with one source')
  rows=[r for t in titles if t.strip() for r in extract(root,t.strip(),a.date,a.apply,shrunk,a.refresh,pdf_options,actor,a.material)]
  print(json.dumps(rows,ensure_ascii=False,indent=1));return
 if not a.check:ap.error('give --check or --extract')
 sp=root/term('03-Bank/curation/shrunk-attachments.json')
 shrunk={norm(x['path']) for x in json.loads(sp.read_text(encoding='utf-8'))['files']} if sp.exists() else set()
 files=list(source_notes(root))
 if a.source:files=[find_source(root,a.source)]
 elif not a.all:ap.error('give --all or --source')
 pdf_cache(root,use_count=not a.no_cache)
 rows=[check_source(root,p,shrunk) for p in files];save_pdf_cache()
 c=collections.Counter(r['result'] for r in rows)
 issues=collections.Counter(i for r in rows for i in r['issues'])+collections.Counter(i for r in rows for m in r['materials'] if m['kind'] in ORIGINAL for i in m['issues'])
 summary=dict(sources=len(rows),result=dict(c),issues=dict(issues.most_common()))
 if a.report:Path(a.report).write_text(json.dumps(dict(summary=summary,sources=rows),ensure_ascii=False,indent=1),encoding='utf-8')
 print(json.dumps(summary if a.all else rows,ensure_ascii=False,indent=1))
if __name__=='__main__':main()
