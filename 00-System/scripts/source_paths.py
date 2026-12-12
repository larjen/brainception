"""Shared paths for source folders."""
from pathlib import Path
import bank_schema
from bank_schema import term, own_term  # values and keys in the bank's language; own_term for .local/
UNKNOWN = bank_schema.names().field('marker', 'unknown')  # the marker for unknown in the bank's language
from functools import lru_cache
import hashlib,json,unicodedata
# Names in the bank's language (bank_schema).
N=bank_schema.names()
SOURCES=N.folder('sources')
MATERIAL_PARTS=(N.sub('source_material'),N.sub('historic_notes'),N.sub('text_extracts'))
def source_folder(title,source_id,length=10):
 return SOURCES+'/'+title+' — '+hashlib.sha256(source_id.encode()).hexdigest()[:length]
PROGRAM_FOLDERS=('scripts','hooks')  # the folders of 00-System that hold code, not notes
def bank_files(root,pattern='*'):
 """The bank's files without hidden folders (.git, .local, .obsidian and others) and without the program's code in
 00-System/scripts and 00-System/hooks. The walk never enters them, so local environments and models in .local/
 neither slow it down nor give false findings, and a file of the program is never taken for a note."""
 import fnmatch,os
 system=Path(root)/'00-System'
 for dirpath,dirnames,filenames in os.walk(Path(root)):
  dirnames[:]=sorted(d for d in dirnames if not d.startswith('.') and d!='__pycache__' and not (Path(dirpath)==system and d in PROGRAM_FOLDERS))
  for f in sorted(filenames):
   if not f.startswith('.') and fnmatch.fnmatchcase(f,pattern):yield Path(dirpath)/f
LOCAL=own_term('.local')
def work_path_ok(root,path):
 """Work files must not lie among the bank's notes: only outside the bank or in the hidden .local/."""
 root=Path(root).resolve();path=Path(path).resolve()
 return not path.is_relative_to(root) or path.is_relative_to(root/LOCAL)
# Career sources: attachments from the owner's working life are the evidence behind a career note,
# not a source of statements. They are kept out of extraction, source coverage, source check and nightly maintenance.
CAREER_KINDS={N.field('kind',k,'source') for k in ('certificate','letter','agreement','screenshot','document')}
def career_source(meta):
 """True for a source note with one of the career kinds; sources that only back a career note are decided by the caller from sources."""
 return meta.get('type')=='source' and meta.get('kind') in CAREER_KINDS
def source_notes(root):
 import yaml
 for p in sorted((Path(root)/SOURCES).rglob('*.md')):
  if any(x in p.parts for x in MATERIAL_PARTS):continue
  text=p.read_text(encoding='utf-8')
  if text.startswith('---\n') and (yaml.safe_load(text.split('---',2)[1]) or {}).get('type')=='source':yield p
def reading_path(path):
 p=Path(path)
 return p.parent.parent.name==SOURCES and p.stem.startswith(N.file('reading_edition'))
def material_files(root,suffix=None):
 root=Path(root)
 for parent in [root/SOURCES,root/N.folder('archive')/N.sub('archived_originals')]:
  if not parent.exists():continue
  for p in parent.rglob('*'):
   if p.is_file() and (parent.name!=SOURCES or any(x in p.parts for x in MATERIAL_PARTS)) and (suffix is None or p.suffix.lower()==suffix):yield p
def material_folder(source):
 source=Path(source)
 return source.parent/N.sub('source_material')
def find_source(root,ref):
 root=Path(root);ref=str(ref).removesuffix('.md');direct=root/(ref+'.md')
 if direct.is_file():return direct
 matches=[p for p in source_notes(root) if p.stem==ref or p.relative_to(root).with_suffix('').as_posix()==ref]
 if len(matches)!=1:raise ValueError('The source is missing or ambiguous: '+ref)
 return matches[0]
@lru_cache(maxsize=None)
def _renamed(root):
 """Notes that have been renamed or merged, so old links in logs still point correctly (types.json "renamed")."""
 try:return json.loads((Path(root)/'00-System/types.json').read_text(encoding='utf-8')).get('renamed',{})
 except (OSError,ValueError):return {}
def renamed(root):return _renamed(str(root))
def resolve_link(root,target,current,names=None):
 root=Path(root);current=Path(current);target=target.split('|')[0].split('#')[0]
 if not target:return current
 new_item=renamed(root).get(target)
 if new_item and (root/(new_item+'.md')).is_file():return root/(new_item+'.md')
 for base in [root,current.parent]:
  for t in [target,target+'.md']:
   q=base/t
   if q.is_file():return q
 if names is None:
  matches=[p for p in bank_files(root) if p.name.casefold() in [target.casefold(),(target+'.md').casefold()]]
 else:
  matches=[]
  for k in [target,target+'.md']:matches+=names.get(unicodedata.normalize('NFC',k).casefold(),[])
 unique=list(dict.fromkeys(matches))
 return unique[0] if len(unique)==1 else None
def has_sender(d):
 """True when the source note has at least one sender: authors, publisher or a sender reference."""
 return bool(d.get('authors') or d.get('publisher') or d.get('author_reference'))
def active_block_links(root,reading):
 """Active notes with [[...#^...]] to exactly this reading edition. History, archive, conversations and hidden folders do not count."""
 import re
 hits=[]
 for candidate in bank_files(root,'*.md'):
  parts=candidate.relative_to(root).parts
  if any(x.startswith('.') for x in parts) or any(x in parts for x in (N.sub('historic_notes'),N.folder('archive'),N.folder('conversations'))):continue
  text=candidate.read_text(encoding='utf-8')
  if '#^' not in text:continue
  for target in re.findall(r'\[\[([^\]\n]+)\]\]',text):
   ref=target.split('|')[0]
   if '#^' in ref and resolve_link(root,ref,candidate)==reading:hits.append(candidate.relative_to(root).as_posix());break
 return hits

def rebase_wikilinks(root, body, origin):
 """Keep local wiki targets when a readable history note is moved; snapshots are not touched."""
 import re
 def replace(match):
  target, sep, alias = match[1].partition('|')
  ref, mark, fragment = target.partition('#')
  # Pure local heading/block links still belong to the historical note.
  if not ref:
   return match[0]
  dest = resolve_link(root, ref, origin)
  if dest is None:
   return match[0]
  label = alias if sep else Path(ref).stem
  return '[[' + dest.relative_to(root).as_posix() + (mark + fragment if mark else '') + '|' + label + ']]'
 return re.sub(r'\[\[([^\]\n]+)\]\]', replace, body)
def valid_publication(v):
 """published is YYYY, YYYY-MM, YYYY-MM-DD or the unknown marker."""
 import datetime,re
 v=str(v)
 if v==UNKNOWN:return True
 if re.fullmatch(r'\d{4}',v):return True
 if re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',v):return True
 try:return len(v)==10 and bool(datetime.date.fromisoformat(v))
 except ValueError:return False
# Where the source's url was read. The base value comes first; a short remark may follow after a comma or in parentheses.
URL_BASES={term('pdf-footer'):"the address is in the PDF's footer",term('pdf-header'):"the address is in the PDF's header",
 term('pdf-text'):"the address or DOI is visible in the PDF's text",term('pdf-doi'):'the DOI line in the PDF written as https://doi.org/<doi>',
 term('pdf-metadata'):"DOI or address from the PDF's document properties",term('pdf-link'):'the address is only a link annotation; its position is checked against the page image',
 term('pdf-host-page'):"the host page (e.g. ResearchGate, Academia.edu) that the PDF itself gives, because the real original's address is missing",
 term('web-search'):"the address was not read in the source's file; found by a web search and accepted because title and sender match (a PDF that lacks it, or a page fetched from the address)",
 term('owner-link'):"the address was not read in the source's file; the owner sent it as a link for this source (a PDF that lacks it, or a page or PDF fetched from the link)"}
def valid_url_basis(v):
 import re
 m=re.match(r'[a-z-]+',str(v))
 return bool(m) and m.group(0) in URL_BASES and (len(str(v))==m.end() or str(v)[m.end()] in ', (')
INVALID_FILENAME_CHARS='<>:"/\\|?*'
def invalid_filename_chars(name_text):
 """Characters that Windows and Obsidian do not accept in a file name."""
 return sorted({c for c in str(name_text) if c in INVALID_FILENAME_CHARS})
# Most file systems take at most 255 bytes in a file name, counted in UTF-8, and Git refuses to check out a longer one
#. Above FILENAME_WARN_BYTES the whole path may pass Windows' 260 characters once the bank lies in a deep folder.
FILENAME_MAX_BYTES,FILENAME_WARN_BYTES=255,200
def filename_bytes(name_text):
 """The length of a file name in bytes as most file systems count it (UTF-8, NFC as macOS and Git write it)."""
 return len(unicodedata.normalize('NFC',str(name_text)).encode('utf-8'))
