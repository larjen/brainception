"""Local OCR block. No model downloads and no bank changes; JSON on stdout or to the chosen file.

RapidOCR runs in a subprocess per image, so a crash (SIGSEGV in onnxruntime) does not take the whole run
down; the engine is tried again with a white border and downscaled, and otherwise the program stops with exit code 3
and directions to use Tesseract."""
import bank_schema
from bank_schema import term, own_term  # values and keys in the bank's language; own_term for .local/
import argparse
from contextlib import contextmanager
from importlib.metadata import version
import json
import os
from pathlib import Path
import socket
import sys
import time
# The content language and English by default.
OCR_LANGUAGE = '+'.join(bank_schema.ocr_languages(Path(__file__).resolve().parents[1]))
from text_check import digest

@contextmanager
def offline():
    """Refuse Python network calls. This is not network blocking at operating system level."""
    targets=[(socket,'create_connection'),(socket,'getaddrinfo'),(socket.socket,'connect'),(socket.socket,'connect_ex')]
    previous=[(obj,name,getattr(obj,name)) for obj,name in targets]
    def deny(*args,**kwargs):
        raise RuntimeError('OCR_NETWORK_ACCESS_REFUSED: network access refused; download models separately with the owner\'s permission')
    for obj,name,_ in previous:setattr(obj,name,deny)
    try:yield
    finally:
        for obj,name,fn in previous:setattr(obj,name,fn)

def model_files(paths):
    result=[]
    for path in paths:
        p=Path(path)
        if not p.is_file():raise ValueError('Local model missing: '+str(p))
        result.append({'name':p.name,'sha256':digest(p.read_bytes()),'bytes':p.stat().st_size})
    return result

class LocalOCR:
    def __init__(self,engine,models,language=None,threads=2):
        self.engine=engine;self.models=Path(models);self.language=language or OCR_LANGUAGE
        self.runtime=None;self.threads=threads
        os.environ.setdefault("OMP_THREAD_LIMIT", str(threads))
        if engine=='tesseract':
            import tesserocr
            self.provenance={'engine':'tesseract','wrapper':'tesserocr','wrapper_version':version('tesserocr'),
                             'engine_version':tesserocr.tesseract_version().splitlines()[0],
                             'languages':self.language,'models':model_files([self.models/(lang+'.traineddata') for lang in self.language.split('+')]),
                             'page_segmentation':'AUTO'}
        elif engine=='rapidocr':
            files={key:self.models/name for key,name in [('Det','PP-OCRv6_det_small.onnx'),('Cls','ch_ppocr_mobile_v2.0_cls_mobile.onnx'),('Rec','PP-OCRv6_rec_small.onnx')]}
            self.provenance={'engine':'rapidocr','engine_version':version('rapidocr'),
                             'runtime':'onnxruntime','runtime_version':version('onnxruntime'),
                             'models':model_files(files.values()),'model_family':'PP-OCRv6 multilingual small',
                             'text_score':0.3,'max_side_len':3500,'threads':threads}
            self.params={'Global.log_level':'error','Global.text_score':0.3,'Global.max_side_len':3500,
                         'EngineConfig.onnxruntime.intra_op_num_threads':threads,'EngineConfig.onnxruntime.inter_op_num_threads':1,
                         **{key+'.model_path':str(path.resolve()) for key,path in files.items()}}
        else:raise ValueError('Unknown engine')

    def read(self,image):
        start=time.perf_counter()
        with offline():
            if self.engine=='tesseract':
                import tesserocr
                # Library and models live outside the bank; the raw result is not rewritten.
                with tesserocr.PyTessBaseAPI(path=str(self.models),lang=self.language,psm=tesserocr.PSM.AUTO) as api:
                    api.SetImage(image);api.Recognize();text=api.GetUTF8Text();it=api.GetIterator();lines=[]
                    if it:
                        while True:
                            value=it.GetUTF8Text(tesserocr.RIL.TEXTLINE)
                            if value:
                                lines.append({'text':value,'bbox':list(it.BoundingBox(tesserocr.RIL.TEXTLINE)),
                                              'confidence':it.Confidence(tesserocr.RIL.TEXTLINE)/100})
                            if not it.Next(tesserocr.RIL.TEXTLINE):break
            else:
                import onnxruntime
                onnxruntime.disable_telemetry_events()
                from rapidocr import RapidOCR
                if self.runtime is None:self.runtime=RapidOCR(params=self.params)
                result=self.runtime(image);lines=[]
                for text,box,score in zip(result.txts or [], result.boxes if result.boxes is not None else [],result.scores or []):
                    pts=box.tolist();xs=[p[0] for p in pts];ys=[p[1] for p in pts]
                    lines.append({'text':text,'polygon':pts,'bbox':[min(xs),min(ys),max(xs),max(ys)],'confidence':float(score)})
                text='\n'.join(line['text'] for line in lines)
        return {'provenance':self.provenance,'text':text,'lines':lines,'width':image.width,'height':image.height,
                'seconds':time.perf_counter()-start,'network':'Python socket calls blocked; ONNX telemetry disabled; no OS network sandbox'}

class OCRCrash(RuntimeError):
    """The OCR engine crashed in a subprocess (for example SIGSEGV in RapidOCR/onnxruntime)."""

def _child(engine,models,language,threads,image,conn):
    """Subprocess: one OCR reading. A crash here hits only the subprocess."""
    try:conn.send(('ok',LocalOCR(engine,models,language,threads).read(image)))
    except Exception as error:conn.send(('errors',f'{type(error).__name__}: {error}'))
    finally:conn.close()

def _isolated(ocr,image,timeout=900,target=None):
    """Read image in a fresh subprocess. Return (result, None) or (None, exit code or error)."""
    import multiprocessing
    ctx=multiprocessing.get_context('spawn')
    parent,child=ctx.Pipe(duplex=False)
    proc=ctx.Process(target=target or _child,args=(ocr.engine,str(ocr.models),ocr.language,ocr.threads,image,child))
    proc.start();child.close()
    message=None
    try:
        if parent.poll(timeout):message=parent.recv()
    except EOFError:pass  # the subprocess died without an answer
    proc.join(10)
    if proc.is_alive():proc.kill();proc.join()
    if message and message[0]=='ok':return message[1],None
    if message:raise RuntimeError(message[1])
    return None,proc.exitcode

def _shift(result,dx,dy,sx,sy):
    """Line positions back to the original image's coordinates; sx and sy are the width and height scales."""
    for line in result['lines']:
        if 'bbox' in line:line['bbox']=[(v-dx)/sx if i%2==0 else (v-dy)/sy for i,v in enumerate(line['bbox'])]
        if 'polygon' in line:line['polygon']=[[(x-dx)/sx,(y-dy)/sy] for x,y in line['polygon']]
    return result

def adjustments(image):
    """Images to try when RapidOCR crashes: unchanged, with a white border up to a multiple of 32, and
    downscaled to at most 2000 pixels on the long side. (name, image, dx, dy, sx, sy); each side is rounded to a multiple of 32 on its own,
    so the width and height scales differ."""
    from PIL import Image,ImageOps
    w,h=image.size
    yield 'unchanged',image,0,0,1.0,1.0
    pw,ph=-(-(w+32)//32)*32,-(-(h+32)//32)*32
    yield f'white border to {pw}x{ph}',ImageOps.expand(image,border=((pw-w)//2,(ph-h)//2,pw-w-(pw-w)//2,ph-h-(ph-h)//2),fill='white'),(pw-w)//2,(ph-h)//2,1.0,1.0
    scale=min(1.0,2000/max(w,h))
    sw,sh=max(32,int(w*scale)//32*32),max(32,int(h*scale)//32*32)
    yield f'scaled to {sw}x{sh}',image.resize((sw,sh),Image.LANCZOS),0,0,sw/w,sh/h

def read_safely(ocr,image):
    """RapidOCR in a subprocess, so a crash does not take the whole run down. If the engine crashes, the
    image is tried again with a white border and downscaled; positions are mapped back to the original image.
    If every attempt crashes, OCRCrash is raised with directions to use Tesseract. Tesseract is read directly, without a subprocess."""
    if ocr.engine!='rapidocr':return ocr.read(image)
    crashes=[]
    for name,candidate,dx,dy,sx,sy in adjustments(image):
        result,code=_isolated(ocr,candidate)
        if result is not None:
            result=_shift(result,dx,dy,sx,sy)
            result.update(width=image.width,height=image.height)
            if crashes:result['guard']={'crash':crashes,'read_as':name,
                'remark':'RapidOCR crashed on the original image; positions mapped back'}
            return result
        crashes.append({'attempts':name,'return_code':code})
    raise OCRCrash(f'RapidOCR crashed (exit code {crashes[0]["return_code"]}; -11/245 is SIGSEGV) on the image '
                     f'{image.width}x{image.height}, also with a white border and downscaled. Read the image with Tesseract: '
                     '--engine tesseract --models ' + own_term('.local') + '/' + own_term('models/tessdata') + '.')

def render_pdf(path,page,dpi=240):
    import pypdfium2 as pdfium
    pdf=pdfium.PdfDocument(str(path))
    try:
        if not 1<=page<=len(pdf):raise ValueError('The page does not exist')
        p=pdf[page-1]
        try:
            bitmap=p.render(scale=dpi/72)
            try:return bitmap.to_pil().convert('RGB').copy()
            finally:bitmap.close()
        finally:p.close()
    finally:pdf.close()

def post_lookup(image,rotation=0,split_spread=False,spine_value=None):
    """Rotate the image (degrees counter-clockwise) and split a scanned spread into two book pages at the spine.
    The spine is the lightest column in the middle fifth, unless spine_value (share of the width, 0-1) is given."""
    if rotation:image=image.rotate(rotation,expand=True)
    if not split_spread:return [(term('whole'),image)]
    w,h=image.size
    if spine_value is None:
        gray=image.convert('L');lo,hi=int(w*0.4),int(w*0.6)
        px=gray.load();step=max(1,h//400)
        def ink(x):return sum(255-px[x,y] for y in range(0,h,step))
        x=min(range(lo,hi),key=ink)
    else:
        if not 0<spine_value<1:raise ValueError('the spine must be a share of the width between 0 and 1')
        x=int(w*spine_value)
    return [(term('left'),image.crop((0,0,x,h))),(term('right'),image.crop((x,0,w,h)))]

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input',type=Path);parser.add_argument('--page',type=int)
    parser.add_argument('--engine',choices=['tesseract','rapidocr'],required=True)
    parser.add_argument('--models',type=Path,required=True);parser.add_argument('--language',default=OCR_LANGUAGE)
    parser.add_argument('--dpi',type=int,default=240);parser.add_argument('--output',type=Path)
    parser.add_argument('--rotate',type=int,choices=[0,90,180,270],default=0,help='rotate the image counter-clockwise before OCR')
    parser.add_argument('--spread',action='store_true',help='split a scanned spread into two book pages at the spine')
    parser.add_argument('--spine',type=float,help='position of the spine as a share of the width (0-1); found automatically otherwise')
    args=parser.parse_args()
    if args.input.suffix.lower()=='.pdf':
        if not args.page:parser.error('a PDF needs --page')
        image=render_pdf(args.input,args.page,args.dpi)
    else:
        from PIL import Image
        image=Image.open(args.input).convert('RGB')
    parts=post_lookup(image,args.rotate,args.spread,args.spine)
    ocr=LocalOCR(args.engine,args.models,args.language)
    try:
        if len(parts)==1 and not args.rotate:
            result=read_safely(ocr,image)
        else:
            result={'parts':[dict({'part':label},**read_safely(ocr,part)) for label,part in parts],'rotation':args.rotate,'spread':args.spread}
            result['text']='\n\n'.join(d['text'] for d in result['parts'])
    except OCRCrash as error:
        print(json.dumps({'errors':term('OCR_CRASH'),'message':str(error)},ensure_ascii=False),file=sys.stderr)
        raise SystemExit(3)
    result.update(format=term('ocr-image-v1'),input_sha256=digest(args.input.read_bytes()),page=args.page,dpi=args.dpi if args.page else None)
    data=json.dumps(result,ensure_ascii=False,indent=2)+'\n'
    if args.output:
        # Existing raw results are never overwritten.
        with args.output.open('x',encoding='utf-8') as stream:stream.write(data)
    else:print(data,end='')

if __name__=='__main__':main()
