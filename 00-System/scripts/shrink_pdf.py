#!/usr/bin/env python3
"""Shrink PDF copies of online sources following Workflows, so text and page count are kept.

Runs the same on macOS, Windows and Linux: only Python and packages with prebuilt wheels
(see requirements-pdf.txt), no calls to operating system tools.

  python3 00-System/scripts/local_env.py --run pdf -- 00-System/scripts/shrink_pdf.py                    # dry run over all registered material folders
  python3 00-System/scripts/local_env.py --run pdf -- 00-System/scripts/shrink_pdf.py FILE.pdf --apply   # replace one file
  python3 00-System/scripts/local_env.py --run pdf -- 00-System/scripts/shrink_pdf.py FILE.pdf --apply --name publisher-short-title.pdf

Text in images: re-encoded images can contain text that pypdf does not see. So first write
the candidate in .local/, compare OCR before and after in the OCR environment, and replace
only with the passing report:

  python3 00-System/scripts/local_env.py --run pdf -- 00-System/scripts/shrink_pdf.py FILE.pdf --candidate .local/work/shrink
  python3 00-System/scripts/local_env.py --run ocr -- 00-System/scripts/shrink_image_text.py --manifest <folder>/<id>-candidate.json --engine rapidocr --models <local models> --output <report.json>
  python3 00-System/scripts/local_env.py --run pdf -- 00-System/scripts/shrink_pdf.py FILE.pdf --apply --image-text <report.json>

JPEG photos: JPEG images over 2000 px on the longest side are
downscaled and re-encoded. The candidate folder gets each original image as .jpg, and
shrink_image_text.py requires that OCR finds no text in the image, that the pages' OCR is
the same, and that the rendering does not change colours. If the image carries text, the file is kept unshrunk.
"""
from pathlib import Path
import bank_schema
from bank_schema import term, own_term  # values and keys in the bank's language; own_term for .local/
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
import yaml
from source_paths import source_notes,material_files
import argparse,datetime,hashlib,io,json,re,sys,tempfile,unicodedata
try:
 import pikepdf
 from PIL import Image
 from pypdf import PdfReader
 import pdf_limits; pdf_limits.raise_parsing_limit()
except ImportError as e:
 if not {'-h','--help'}&set(sys.argv[1:]):sys.exit('%s is missing: shrinking needs the package pdf-light, which is not installed or not the Python that ran this. Run it as python3 00-System/scripts/local_env.py --run pdf -- 00-System/scripts/shrink_pdf.py ...; if the package is not installed, ask the owner before python3 00-System/scripts/local_env.py --add pdf-light. Install nothing by hand.'%e.name)  # the help needs no packages
R=Path(__file__).resolve().parents[2]
LIST=R/term('03-Bank/curation/shrunk-attachments.json')
MIN_IMAGE=50_000;MIN_COLORS=4096;MAX_SIDE=2000;JPEG_Q=85;MAX_IMAGE_RATIO=0.70
MIN_SAVING_RATIO=0.20;MIN_SAVING_BYTES=100_000
NAME_RE=re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+)*\.pdf$')
def nfc(s):return unicodedata.normalize('NFC',s)
def rel(p):return nfc(p.resolve().relative_to(R).as_posix())
def sha(data):return hashlib.sha256(data).hexdigest()
def method(jpegs=0):
 """The method description; the JPEG part is named only when the file has downscaled JPEG images."""
 jpeg=NAMES.text('shrink_pdf_method_jpeg',max_side=MAX_SIDE,quality=JPEG_Q) if jpegs else ''
 return NAMES.text('shrink_pdf_method',pikepdf=pikepdf.__version__,qpdf=pikepdf.__libqpdf_version__,quality=JPEG_Q,max_side=MAX_SIDE,jpeg=jpeg)
def text_and_pages(data):
 r=PdfReader(io.BytesIO(data));return [nfc(p.extract_text() or '') for p in r.pages],len(r.pages)
def filters(obj):
 f=obj.get('/Filter');return [] if f is None else ([str(x) for x in f] if isinstance(f,pikepdf.Array) else [str(f)])
def recode(obj):
 """Re-encode one image as JPEG if it is photo-like and stored lossless; return True when replaced."""
 if filters(obj)!=['/FlateDecode'] or obj.get('/ImageMask',False) or '/Decode' in obj or int(obj.get('/BitsPerComponent',8))!=8:return False
 raw=obj.read_raw_bytes()
 if len(raw)<MIN_IMAGE:return False
 cs=obj.get('/ColorSpace');n={'/DeviceRGB':3,'/DeviceGray':1}.get(str(cs)) if not isinstance(cs,pikepdf.Array) else (int(cs[1].get('/N',0)) if str(cs[0])=='/ICCBased' else 0)
 if n not in (1,3):return False
 try:img=pikepdf.PdfImage(obj).as_pil_image()
 except Exception:return False
 img=img.convert('L' if n==1 else 'RGB')
 if img.getcolors(MIN_COLORS) is not None:return False
 if max(img.size)>MAX_SIDE:img.thumbnail((MAX_SIDE,MAX_SIDE),Image.LANCZOS)
 buf=io.BytesIO();img.save(buf,'JPEG',quality=JPEG_Q,optimize=True);jpg=buf.getvalue()
 if len(jpg)>MAX_IMAGE_RATIO*len(raw):return False
 obj.write(jpg,filter=pikepdf.Name.DCTDecode)
 obj.Width,obj.Height=img.size;obj.BitsPerComponent=8
 if not isinstance(cs,pikepdf.Array):obj.ColorSpace=pikepdf.Name.DeviceGray if n==1 else pikepdf.Name.DeviceRGB
 if '/DecodeParms' in obj:del obj['/DecodeParms']
 return True
JPEG_MODES={1:'L',3:'RGB',4:'CMYK'}
def recode_jpeg(obj):
 """Downscale and re-encode one JPEG image over MAX_SIDE px; return details with the original's bytes, else None.
 Images with a mask, /Decode, other than 8 bits or an unknown colour space are not touched."""
 if filters(obj)!=['/DCTDecode'] or obj.get('/ImageMask',False) or '/Decode' in obj or int(obj.get('/BitsPerComponent',8))!=8:return None
 w,h=int(obj.get('/Width',0)),int(obj.get('/Height',0))
 if max(w,h)<=MAX_SIDE:return None
 cs=obj.get('/ColorSpace');n={'/DeviceRGB':3,'/DeviceGray':1,'/DeviceCMYK':4}.get(str(cs)) if not isinstance(cs,pikepdf.Array) else (int(cs[1].get('/N',0)) if str(cs[0])=='/ICCBased' else 0)
 if n not in JPEG_MODES:return None
 raw=obj.read_raw_bytes()
 try:img=pikepdf.PdfImage(obj).as_pil_image()
 except Exception:return None
 if img.mode!=JPEG_MODES[n] or img.size!=(w,h):return None
 img.thumbnail((MAX_SIDE,MAX_SIDE),Image.LANCZOS)
 buf=io.BytesIO();img.save(buf,'JPEG',quality=JPEG_Q,optimize=True);jpg=buf.getvalue()
 if len(jpg)>MAX_IMAGE_RATIO*len(raw):return None
 obj.write(jpg,filter=pikepdf.Name.DCTDecode)
 obj.Width,obj.Height=img.size
 if '/DecodeParms' in obj:del obj['/DecodeParms']
 return dict(object='%d %d'%obj.objgen,width=w,height=h,new_width=img.size[0],new_height=img.size[1],raw=raw)
def xobjects(res,seen):
 """Image objects in a resource dictionary, also in nested Form XObjects."""
 out=set()
 if not isinstance(res,pikepdf.Dictionary):return out
 xo=res.get('/XObject')
 if not isinstance(xo,pikepdf.Dictionary):return out
 for _,obj in xo.items():
  if not isinstance(obj,pikepdf.Stream) or obj.objgen in seen:continue
  seen.add(obj.objgen)
  if obj.get('/Subtype')=='/Image':out.add(obj.objgen)
  elif obj.get('/Subtype')=='/Form':out|=xobjects(obj.get('/Resources'),seen)
 return out
def shrink_info(data):
 """Shrunk PDF, number of re-encoded images, the pages (from 1) that show a re-encoded image, and the downscaled JPEG images."""
 seen=set();recoded=set();jpegs={}
 with pikepdf.open(io.BytesIO(data)) as pdf:
  for obj in pdf.objects:
   if isinstance(obj,pikepdf.Stream) and obj.get('/Subtype')=='/Image' and obj.objgen not in seen:
    seen.add(obj.objgen)
    if recode(obj):recoded.add(obj.objgen)
    else:
     j=recode_jpeg(obj)
     if j:recoded.add(obj.objgen);jpegs[obj.objgen]=j
  shown=[xobjects(page.obj.get('/Resources'),set()) for page in pdf.pages]
  pages=[i for i,s in enumerate(shown,1) if s&recoded]
  # If a re-encoded image cannot be placed on a page, all pages are checked.
  placed=set().union(*shown) if shown else set()
  if recoded-placed:pages=list(range(1,len(pdf.pages)+1))
  for g,j in jpegs.items():j['pages']=[i for i,s in enumerate(shown,1) if g in s] or list(range(1,len(pdf.pages)+1))
  out=io.BytesIO();pdf.save(out,object_stream_mode=pikepdf.ObjectStreamMode.generate,deterministic_id=True)
 return dict(new=out.getvalue(),count=len(recoded),pages=pages,jpegs=sorted(jpegs.values(),key=lambda j:j['pages'][0]))
def shrink_details(data):
 """Shrunk PDF, number of re-encoded images and the pages (from 1) that show a re-encoded image."""
 i=shrink_info(data);return i['new'],i['count'],i['pages']
def image_text_problem(report_path,data,new,pages,jpegs=()):
 """Several reports from different OCR engines: one passing report is enough."""
 if isinstance(report_path,(list,tuple)):
  if not report_path:return image_text_problem(None,data,new,pages,jpegs)
  probs=[image_text_problem(r,data,new,pages,jpegs) for r in report_path]
  return None if any(x is None for x in probs) else '; '.join('%s: %s'%(Path(r).name,x) for r,x in zip(report_path,probs))
 return _image_text_problem(report_path,data,new,pages,jpegs)
def _image_text_problem(report_path,data,new,pages,jpegs=()):
 """None when the report covers exactly this original and candidate, all affected pages are the same,
 and each downscaled JPEG image was read without text."""
 if not pages:return None
 if not report_path:return 'text in images not checked: run --candidate and shrink_image_text.py'
 try:r=json.loads(Path(report_path).read_text(encoding='utf-8'))
 except (OSError,ValueError) as e:return 'the image text report cannot be read: %s'%e
 if r.get('format')!=term('shrink-image-text-v1'):return 'the image text report has the wrong format'
 if r.get('original_sha256')!=sha(data) or r.get('candidate_sha256')!=sha(new):return 'the image text report is for another original or candidate'
 checked={p.get('page'):p.get('status') for p in r.get('pages',[])}
 missing=[p for p in pages if p not in checked]
 if missing:return 'the image text report is missing page %s'%', '.join(map(str,missing))
 bad=[p for p in pages if checked[p]!=term('equal')]
 if bad:return 'text in images differs after shrinking on page %s'%', '.join(map(str,bad))
 if jpegs:
  read={i.get('object'):i for i in r.get('jpeg_images') or []}
  for j in jpegs:
   i=read.get(j['object'])
   if not i or i.get('sha256')!=sha(j['raw']):return 'JPEG image %s is not checked for text; run --candidate and shrink_image_text.py again'%j['object']
   if i.get('status')!=term('no text'):return 'JPEG image %s carries text; the file is kept unshrunk'%j['object']
 return None
def notes_for(path):
 """Source notes whose materials have the file as the original file."""
 return [p for p in source_notes(R) if any(nfc(m.get('path',''))==path for m in (yaml.safe_load(p.read_text(encoding='utf-8').split('---',2)[1]) or {}).get('materials',[]))]
def has_processing(notes,path):
 """Whether the material already carries a processing record in any of its source notes: a PDF split off an issue, an
 image wrapper or an earlier shrinking. A material has one record, so such a file is not shrunk."""
 return any(m.get('processing') for p in notes for m in (yaml.safe_load(p.read_text(encoding='utf-8').split('---',2)[1]) or {}).get('materials',[]) if nfc(m.get('path',''))==path)
def update_note(note,old,new,old_data,new_data,today,image_check=None,jpegs=0):
 image_check=image_check or NAMES.text('shrink_pdf_no_recoded_images')
 text=note.read_bytes().decode('utf-8');eol='\r\n' if '\r\n' in text else '\n';lines=text.split(eol)
 i=next(k for k,l in enumerate(lines) if l.strip().startswith('path:') and nfc(str(yaml.safe_load(l.strip()[5:])))==old)
 ind=lines[i][:len(lines[i])-len(lines[i].lstrip())]
 lines[i]=ind+'path: '+json.dumps(new,ensure_ascii=False)
 j=i+1;ins=i+1
 while j<len(lines) and lines[j].startswith(ind) and not lines[j].startswith(ind+' '):
  key=lines[j][len(ind):].split(':')[0]
  # Update both sha256 and bytes in any order, and insert the block after the last of them, not inside provenance.
  if key=='sha256':lines[j]=ind+'sha256: '+sha(new_data);ins=j+1
  elif key=='bytes':lines[j]=ind+'bytes: '+str(len(new_data));ins=j+1
  elif key=='processing':raise ValueError('the material already has a processing record; a second one would hide the first: '+old)
  j+=1
 q=lambda s:"'"+s.replace("'","''")+"'"
 block=['processing:','  method: '+q(method(jpegs)),'  date: '+q(today),'  text_check: '+NAMES.text('shrink_pdf_text_check'),'  image_text_check: '+q(image_check),'  original_path: '+q(old),'  original_sha256: '+sha(old_data),'  original_bytes: '+str(len(old_data))]
 lines[ins:ins]=[ind+b for b in block]
 out=eol.join(lines);out=re.sub(r"^updated: .*$","updated: '%s'"%today,out,count=1,flags=re.M)
 note.write_bytes(out.encode('utf-8'))
def main():
 ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
 ap.add_argument('files',nargs='*',type=Path,help='PDF files; without an argument all registered material folders are checked')
 ap.add_argument('--apply',action='store_true',help='replace files and update notes; otherwise only a dry run')
 ap.add_argument('--without-history',action='store_true',help='allow --apply in a bank without Git, where the original is not kept anywhere (only on the owner\'s yes)')
 ap.add_argument('--name',help='new file name in the same folder, for example publisher-short-title.pdf (only with one file)')
 ap.add_argument('--candidate',type=Path,help='write candidate PDF and manifest in ' + own_term('.local') + '/ or outside the bank; changes nothing in the bank')
 ap.add_argument('--image-text',type=Path,action='append',help='report from shrink_image_text.py (only with one file); can be given more than once, for example one per OCR engine, and one passing report is enough')
 a=ap.parse_args()
 if a.image_text and len(a.files)!=1:sys.exit('--image-text needs exactly one file')
 if a.apply and not a.without_history and not __import__('vcs').repository(R):sys.exit('the bank is not under Git, so the original would not be kept anywhere; tell the owner, and on the owner\'s yes run again with --without-history')
 if a.candidate:
  a.candidate=a.candidate.resolve()
  from source_paths import work_path_ok
  if not work_path_ok(R,a.candidate):sys.exit('--candidate must be in ' + own_term('.local') + '/ or outside the bank')
  if a.apply:sys.exit('--candidate is a read-only trial and cannot be used with --apply')
 if a.name and (len(a.files)!=1 or not NAME_RE.match(a.name)):sys.exit('--name needs one file and a name of lowercase letters, digits and hyphens ending in .pdf')
 listing=json.loads(LIST.read_text(encoding='utf-8')) if LIST.exists() else {'files':[]};done={f['path'] for f in listing['files']}
 files=[f.resolve() for f in a.files] if a.files else sorted(material_files(R,'.pdf'))
 today=datetime.date.today().isoformat();report=[]
 for f in files:
  path=rel(f);row={'path':path}
  if path in done:row['skip']='already shrunk';report.append(row);continue
  notes=notes_for(path)
  if not notes:row['skip']='no source note; own documents are not shrunk without agreement';report.append(row);continue
  if has_processing(notes,path):row['skip']='the material already has a processing record (a split-off PDF, an image wrapper or an earlier shrinking); it is not shrunk';report.append(row);continue
  data=f.read_bytes()
  try:info=shrink_info(data)
  except Exception as e:row['skip']='error: %s'%e;report.append(row);continue
  new,count,pages,jpegs=info['new'],info['count'],info['pages'],info['jpegs']
  row.update(bytes=len(data),new_bytes=len(new),images_recoded=count,image_pages=pages)
  if jpegs:row['jpegs_downscaled']=[{k:v for k,v in j.items() if k!='raw'} for j in jpegs]
  if len(data)-len(new)<max(MIN_SAVING_BYTES,MIN_SAVING_RATIO*len(data)):row['skip']='does not get small enough';report.append(row);continue
  t0,p0=text_and_pages(data);t1,p1=text_and_pages(new)
  if p0!=p1 or t0!=t1:row['skip']='text or page count differs';report.append(row);continue
  dest=f.with_name(a.name) if a.name else f;newpath=rel(dest) if a.name else path;row['new_path']=newpath
  if a.candidate:
   a.candidate.mkdir(parents=True,exist_ok=True);stem=sha(data)[:12]+term('-candidate')
   cpdf=a.candidate/(stem+'.pdf');cman=a.candidate/(stem+'.json')
   if not cpdf.exists():cpdf.write_bytes(new)
   elif sha(cpdf.read_bytes())!=sha(new):sys.exit('The existing candidate differs; choose a new folder: '+str(cpdf))
   jpeg_rows=[]
   for j in jpegs:
    # The original image is saved as .jpg, so the OCR environment can decide whether it carries text.
    jf=a.candidate/(sha(data)[:12]+term('-candidate-jpeg-')+j['object'].replace(' ','-')+'.jpg')
    if not jf.exists() or sha(jf.read_bytes())!=sha(j['raw']):jf.write_bytes(j['raw'])
    jpeg_rows.append(dict({k:v for k,v in j.items() if k!='raw'},file=str(jf),sha256=sha(j['raw'])))
   manifest=dict(format=term('shrink-candidate-v1'),original_path=path,original_file=str(f),original_sha256=sha(data),candidate_file=str(cpdf),candidate_sha256=sha(new),pages=pages,jpeg_images=jpeg_rows,method=method(len(jpegs)))
   cman.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');row['candidate']=str(cman)
  problem=image_text_problem(a.image_text,data,new,pages,jpegs)
  row['image_text_check']=problem or ('passed' if pages else NAMES.text('shrink_pdf_no_recoded_images'))
  if problem and a.apply:row['skip']=problem;report.append(row);continue
  image_check=NAMES.text('shrink_pdf_no_recoded_images')
  if pages and not problem:
   passed=next(r for r in a.image_text if image_text_problem(r,data,new,pages,jpegs) is None)
   rep=json.loads(passed.read_text(encoding='utf-8'))
   image_check=NAMES.text('shrink_pdf_image_check',pages=', '.join(map(str,pages)),engine=(rep.get('provenance') or {}).get('engine',NAMES.text('shrink_pdf_unknown_engine')),report=sha(passed.read_bytes())[:16])
   if jpegs:image_check+=NAMES.text('shrink_pdf_image_check_jpeg',count=len(jpegs),max_side=MAX_SIDE)
  if a.apply:
   if dest!=f and dest.exists():sys.exit('already exists: '+newpath)
   with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False,suffix='.tmp') as tmp:tmp.write(new)
   Path(tmp.name).replace(dest)
   if dest!=f:f.unlink()
   for n in notes:update_note(n,path,newpath,data,new,today,image_check,len(jpegs))
   if newpath!=path:
    # Wikilinks in notes follow along.
    for md in R.glob('[0-9]*/**/*.md'):
     s=md.read_bytes().decode('utf-8')
     # original_path in processing must keep pointing to the original.
     if path in nfc(s):md.write_bytes(re.sub(r'^(?!\s*original_path:).*$',lambda m:m.group(0).replace(path,newpath),nfc(s),flags=re.M).encode('utf-8'))
   listing['files'].append({'original_path':path,'path':newpath,'original_sha256':sha(data),'original_bytes':len(data),'sha256':sha(new),'bytes':len(new),'pages':p1,'images_recoded':count,**({'jpegs_downscaled':len(jpegs)} if jpegs else {}),'date':today,'method':method(len(jpegs)),'text_check':'pypdf %s'%sys.modules['pypdf'].__version__,'image_text_check':image_check})
   # Write the list at once, so an interrupted run does not leave a replaced file unregistered.
   LIST.parent.mkdir(parents=True,exist_ok=True);LIST.write_bytes((json.dumps(listing,ensure_ascii=False,indent=2)+'\n').encode('utf-8'))
   row['applied']=True;row['notes']=[rel(n) for n in notes]
  report.append(row)
 ok=[r for r in report if 'skip' not in r]
 print(json.dumps({'apply':a.apply,'checked':len(report),'shrinkable':len(ok),'saved_bytes':sum(r['bytes']-r['new_bytes'] for r in ok),'files':ok if not a.files else report},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
