#!/usr/bin/env python3
"""Remove PDF duplicates in the material folders, so each PDF exists only once.

Two files are duplicates when they have the same bytes or were shrunk from the same original.
The kept copy is the one with the most readable name. Notes then point
to it; the materials' provenance is kept, and removed files are recorded in
00-Settings/curation/pdf-duplicates.json, so the duplicates are not stored again.

  python3 .system/scripts/remove_pdf_duplicates.py           # dry run
  python3 .system/scripts/remove_pdf_duplicates.py --apply   # remove the duplicates
"""
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
FOLDER_VALUE = NAMES.folder
from source_paths import material_files
import argparse,collections,datetime,hashlib,json,re,unicodedata
import yaml
R=Path(__file__).resolve().parents[2]
LIST=R/term('00-Settings/curation/pdf-duplicates.json')
SHRUNK=R/term('00-Settings/curation/shrunk-attachments.json')
def nfc(s):return unicodedata.normalize('NFC',s)
def rel(p):return nfc(p.relative_to(R).as_posix())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p,default):return json.loads(p.read_text(encoding='utf-8')) if p.exists() else default
def groups():
 shrunk={f['path']:f['original_sha256'] for f in load(SHRUNK,{'files':[]})['files']}
 by=collections.defaultdict(list)
 for p in sorted(material_files(R,'.pdf')):
  h=sha(p);by[shrunk.get(rel(p),h)].append((rel(p),h,p.stat().st_size))
 # Readable name first: the shortest (without -2 suffix and hash codes).
 key=lambda f:(len(Path(f[0]).name),f[0])
 return {o:sorted(fs,key=key) for o,fs in by.items() if len(fs)>1}
def notes():
 # Conversation logs, the rule notes and the bank's own pages are history and are not touched.
 skip={'.system',bank_schema.BANK,FOLDER_VALUE('conversations')}
 return [p for p in R.glob('[0-9]*/**/*.md') if p.relative_to(R).parts[0] not in skip]
PATH_LINE=re.compile(r'^(\s*)(- )?path:[ \t]*(.*)$')
def key_indent(m):return len(m.group(1))+(2 if m.group(2) else 0)
def scalar(raw):
 """The YAML value of a path line, quoted (as shrink_pdf.py writes it) or plain."""
 try:v=yaml.safe_load(raw)
 except yaml.YAMLError:return raw.strip()
 return nfc(str(v)) if v is not None else ''
def rewrite(text,old,new,new_sha,new_bytes):
 eol='\r\n' if '\r\n' in text else '\n';lines=text.split(eol);handled=set()
 for i,l in enumerate(lines):
  m=PATH_LINE.match(l)
  if not m or scalar(m.group(3))!=old:continue
  ind=key_indent(m);lines[i]=m.group(1)+(m.group(2) or '')+'path: '+json.dumps(new,ensure_ascii=False);handled.add(i)
  # The material item runs from its "- " line to the next line indented less than its keys; sha256 and bytes may come before or after path.
  first=i
  while not m.group(2) and first>0:
   first-=1;s=lines[first]
   if s.strip() and len(s)-len(s.lstrip())<ind:break
  last=i+1
  while last<len(lines) and (not lines[last].strip() or len(lines[last])-len(lines[last].lstrip())>=ind):last+=1
  for k in range(first,last):
   km=re.match(r'^(\s*)(- )?(sha256|bytes):',lines[k])
   if km and key_indent(km)==ind:
    lines[k]=km.group(1)+(km.group(2) or '')+km.group(3)+': '+(new_sha if km.group(3)=='sha256' else str(new_bytes))
 out=[];seen=set()
 for i,l in enumerate(lines):
  # original_path in processing must keep pointing to the original.
  if i not in handled and old in l and not l.strip().startswith('original_path:'):l=l.replace(old,new)
  # A material list must not name the same file more than once.
  if l.lstrip().startswith('- ') and '[['+new+']]' in l:
   if l in seen:continue
   seen.add(l)
  out.append(l)
 return eol.join(out)
def main():
 ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
 ap.add_argument('--apply',action='store_true',help='remove duplicates and update notes; otherwise only a dry run')
 a=ap.parse_args();today=datetime.date.today().isoformat()
 listing=load(LIST,{'decision':NAMES.text('remove_pdf_duplicates_decision'),'files':[]})
 shrunk_orig={f['path']:f['original_sha256'] for f in load(SHRUNK,{'files':[]})['files']}
 report=[];changed=set();texts={p:p.read_bytes().decode('utf-8') for p in notes()}
 for original,files in groups().items():
  keep,keep_sha,keep_bytes=files[0];row={'keep':keep,'remove':[],'bytes':0,'notes':set()}
  for path,h,size in files[1:]:
   row['remove'].append(path);row['bytes']+=size
   for p,t in texts.items():
    if path in nfc(t):
     texts[p]=rewrite(nfc(t),path,keep,keep_sha,keep_bytes);row['notes'].add(rel(p));changed.add(p)
   if a.apply:
    listing['files'].append({'path':path,'canonical_path':keep,'original_sha256':shrunk_orig.get(path,h),'sha256':h,'bytes':size,'canonical_sha256':keep_sha,'date':today})
  row['notes']=sorted(row['notes']);report.append(row)
 if a.apply and report:
  for p in changed:
   t=texts[p]
   if p.relative_to(R).parts[0]==FOLDER_VALUE('sources'):t=re.sub(r"^updated: .*$","updated: '%s'"%today,t,count=1,flags=re.M)
   p.write_bytes(t.encode('utf-8'))
  for row in report:
   for path in row['remove']:(R/path).unlink()
  LIST.parent.mkdir(parents=True,exist_ok=True);LIST.write_bytes((json.dumps(listing,ensure_ascii=False,indent=2)+'\n').encode('utf-8'))
 print(json.dumps({'apply':a.apply,'groups':len(report),'removed':sum(len(r['remove']) for r in report),'saved_bytes':sum(r['bytes'] for r in report),'details':report},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
