#!/usr/bin/env python3
"""Check notes, metadata, typed relations, wikilinks, Markdown links and attachment hashes."""
import argparse,functools,hashlib,json,re,datetime,unicodedata
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
UNKNOWN = bank_schema.names().field('marker', 'unknown')  # the marker for unknown in the bank's language
from source_paths import CAREER_KINDS,bank_files,valid_publication,valid_url_basis,invalid_filename_chars,filename_bytes,FILENAME_MAX_BYTES,FILENAME_WARN_BYTES,material_files,resolve_link,has_sender
from depth_levels import documentation as depth_doc
from urllib.parse import unquote
if __name__=='__main__':
 # run outside the validation environment, the validator restarts itself in the bank's environment if it
 # exists, so `python3 .system/scripts/validate.py` in skills works as written. The environment variable prevents a loop.
 import os,subprocess,sys
 from local_env import check as _check,env_for as _env_for,interpreter as _interpreter
 if not os.environ.get('BANK_ENVIRONMENT') and not _check('validate')['ok']:
  _py=_interpreter(_env_for('validate')[1])
  if _py.exists():
   raise SystemExit(subprocess.run([str(_py),__file__]+sys.argv[1:],env=dict(os.environ,BANK_ENVIRONMENT='validate')).returncode)
try:import yaml
except ModuleNotFoundError as e:
 # the same message as setup gives, instead of a traceback.
 import explain_errors
 raise SystemExit("a Python module is missing (%s): %s; then run the check again"%(e,explain_errors.YAML_MISSING))
ROOT=Path(__file__).resolve().parents[2]
REPEATED_FIELDS={}  # path -> lines about a top-level field that stands more than once in the front matter
def repeated_front_fields(fm):
 """A top-level field that stands more than once in a note's front matter. YAML reads only the last one, so
 the values of the earlier ones are in the file and invisible to every script. Found on the front matter text, which
 the loader has in hand anyway; only a repeated field is parsed again, to name what is hidden."""
 lines=fm.split('\n');starts=[(i,m[1]) for i,l in enumerate(lines) for m in [re.match(r'([A-Za-z_][\w-]*):(?:\s|$)',l)] if m]
 names=[k for _,k in starts]
 if len(set(names))==len(names):return []
 blocks={}
 for n,(i,k) in enumerate(starts):blocks.setdefault(k,[]).append('\n'.join(lines[i:starts[n+1][0] if n+1<len(starts) else len(lines)]))
 result=[]
 for k,parts in blocks.items():
  if len(parts)<2:continue
  try:values=[(yaml.safe_load(b) or {}).get(k) for b in parts]
  except Exception:values=None
  line=f'the field `{k}` stands {len(parts)} times in the front matter; only the last is read'
  if values is None:result.append(line+', and the earlier ones could not be read to see what they hold');continue
  items=lambda v:[x for x in v] if isinstance(v,list) else [] if v is None else [v]
  last=items(values[-1]);hidden=[]
  for v in values[:-1]:hidden+=[x for x in items(v) if x not in last and x not in hidden]
  shown=', '.join(' '.join(str(x).split())[:80] for x in hidden[:5])+(f' and {len(hidden)-5} more' if len(hidden)>5 else '')
  result.append(line+(f', which hides: {shown}' if hidden else '; the earlier ones hold nothing the last does not')+'; gather the values under one field')
 return result

def load(p):
 text=p.read_text(encoding='utf-8')
 if not text.startswith('---\n'):return {},text
 _,fm,body=text.split('---',2)
 faults=repeated_front_fields(fm)
 if faults:REPEATED_FIELDS[p]=faults
 else:REPEATED_FIELDS.pop(p,None)
 return yaml.load(fm, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or {},body

def find_citation_gaps(root,notes,resolve,formats):
 """New checked statements from sources with checked PDF text, but without an exact quote."""
 from citation_refs import CUTOFF_KEY
 cutoff=bank_schema.rule_start(root,CUTOFF_KEY)
 controlled=set()
 for p,(d,body) in list(notes.items()):
  if d.get('type')=='source_text' and d.get('format') in formats and not d.get('snapshot_of'):controlled.update(d.get('source_ids') or [])
 gaps=[]
 # a quote statements.py wrote unbound has its page and the reason in the source check section. It is
 # still a gap, but it is named as what it is, so it can be told from a statement with no place at all.
 unbound_mark=N.text('statement_unbound',reason_text='').strip()
 for p,(d,body) in list(notes.items()):
  if d.get('type') not in ('claim','first_principle','opinion') or d.get('origin')==N.value('values','own','origin') or d.get('endorsement'):continue
  if str(d.get('created',''))<cutoff or d.get('source_check')!=N.value('values','checked','source_check') or d.get('text_citations'):continue
  srcs=[resolve(ref[2:-2],p) for ref in d.get('sources') or [] if isinstance(ref,str) and ref.startswith('[[')]
  if any(q in notes and notes[q][0].get('id') in controlled for q in srcs):
   if unbound_mark and unbound_mark in (body or ''):
    gaps.append(f'{Path(p).relative_to(root)}: checked statement with an unbound quote: the page and the reason are in the source check section; bind it with citation_refs.py --quote when the page is fully checked')
   else:
    gaps.append(f'{Path(p).relative_to(root)}: checked statement without text_citations; use citation_refs.py --quote')
 return gaps

def validate_skill_links(root):
 canonical=root/'.claude'/'skills';discovery=root/'.agents'/'skills'
 if not discovery.is_symlink() and not discovery.exists():
  return []  # not made where the system allows no links (Windows outside developer mode); the skills are in .claude/skills
 if not discovery.is_symlink():
  return ['.agents/skills must be one relative symlink to ../.claude/skills; copies and folders are not allowed']
 try:
  valid=(discovery.readlink()==Path('../.claude/skills')
         and canonical.is_dir() and not canonical.is_symlink()
         and discovery.resolve(strict=True)==canonical.resolve(strict=True))
 except (OSError,RuntimeError):valid=False
 return [] if valid else ['Invalid skill symlink: .agents/skills must point to ../.claude/skills']

@functools.lru_cache(maxsize=4)
def career_cited(root):
 """Names (NFC, casefold) that the career branch links to: the sources that back a career note are career evidence."""
 out=set()
 for p in sorted((Path(root)/F('career')).rglob('*.md')) if (Path(root)/F('career')).is_dir() else []:
  out.update(unicodedata.normalize('NFC',x.split('|')[0].split('#')[0].split('/')[-1].removesuffix('.md')).casefold() for x in re.findall(r'\[\[([^\]]+)\]\]',p.read_text(encoding='utf-8')))
 return frozenset(out)

def validate_skill_contracts(root):
 """Every skill has a ## Contract section with kind block or recipe, and »Uses« names only skills that exist.

 »Uses« is also complete. Every skill the text names, in backticks or as a link to its SKILL.md, is in the row:
 a call before the first semicolon, anything else (a hand-over, the caller, a neighbour, where a rule lives) after it
 with a word that says which. The other rows of the contract table and the header's description are not read."""
 base=root/'.claude'/'skills';errors=[]
 if not base.is_dir():return errors
 names={p.parent.name for p in base.glob('*/SKILL.md')};calls={}
 values=locale_values(root)
 for p in sorted(base.glob('*/SKILL.md')):
  t=p.read_text(encoding='utf-8');n=p.parent.name
  # the header must be strict YAML with name and description, so every agent can read it.
  fm=re.match(r'---\n(.*?)\n---\n',t,re.S)
  try:head=yaml.safe_load(fm.group(1)) if fm else None
  except yaml.YAMLError:head=None
  if not isinstance(head,dict) or head.get('name')!=n or not str(head.get('description') or '').strip():
   errors.append(f'skill {n}: the header must be valid YAML with name ({n}) and description')
  m=re.search(r'(?ms)^## Contract\n(.*?)(?=^## |\Z)',t)
  if not m:errors.append(f'skill {n}: missing ## Contract');continue
  rows=dict(re.findall(r'(?m)^\| ([^|]+?) \| (.*) \|$',m.group(1)))
  for field in ['Kind','Takes','Delivers','Object types','Uses',"Needs the owner's yes",'Runs without the owner']:
   if not rows.get(field,'').strip():errors.append(f'skill {n}: the contract is missing {field}')
  if not re.match(r'(block|recipe)\b',rows.get('Kind','')):errors.append(f'skill {n}: Kind must be block or recipe')
  for ref in re.findall(r'`([a-z0-9-]+)`',rows.get('Uses','')):
   if ref not in names:errors.append(f'skill {n}: Uses names unknown skill {ref}')
  # Every skill reports gaps and errors through the shared block.
  if 'log-improvement' in names and n!='log-improvement' and '`log-improvement`' not in rows.get('Uses',''):
   errors.append(f'skill {n}: Uses must name `log-improvement`')
  calls[n]=[r for r in re.findall(r'`([a-z0-9-]+)`',rows.get('Uses','').split(';')[0]) if r in names]
  prose=t[fm.end() if fm else 0:m.start()]+re.sub(r'(?m)^\|.*\|$','',m.group(0))+t[m.end():]
  # A skill name that is also a value in the bank's language (e.g. the history action `counterpoint` in an English bank) counts only as a link.
  named={x for x in [y for y in re.findall(r'`([a-z0-9-]+)`',prose) if y not in values]+re.findall(r'\.\./([a-z0-9-]+)/SKILL\.md',prose) if x in names and x not in (n,'log-improvement')}  # log-improvement has its own message above
  for ref in sorted(named-set(re.findall(r'`([a-z0-9-]+)`',rows.get('Uses','')))):
   errors.append(f'skill {n}: the text names `{ref}`, which is not in Uses (a call before the semicolon; a hand-over, caller or neighbour after it)')
  # a skill must not refer to a script that does not exist, and must itself say that gaps are
  # recorded, not only name the block in the contract.
  for s in sorted(set(re.findall(r'.system/scripts/([A-Za-z0-9_]+\.py)\b',t))):
   if not (root/'.system/scripts'/s).exists():errors.append(f'skill {n}: names .system/scripts/{s}, which does not exist')
  if 'log-improvement' in names and n!='log-improvement' and '`log-improvement`' not in t[m.end():]:
   errors.append(f'skill {n}: the text after the contract does not say that gaps are recorded with `log-improvement`')
 errors.extend(skill_loops(calls))
 return errors

def locale_values(root):
 """Every word the bank's locale uses as a name or value; empty for a folder without a schema (tests)."""
 try:data=bank_schema.locale(root)
 except Exception:return set()
 out=set()
 def walk(x):
  if isinstance(x,dict):
   for v in x.values():walk(v)
  elif isinstance(x,list):
   for v in x:walk(v)
  elif isinstance(x,str):out.add(x)
 walk(data);return out

def validate_standards(root):
 """Every curation standard names a skill that exists. A new bank has no standards file yet."""
 path=root/term('00-Settings/curation/standards.json')
 if not path.exists():return []
 try:
  found=json.loads(path.read_text(encoding='utf-8'))['standards']
  pairs=[(s['id'],s['skill']) for s in found]
 except (OSError,ValueError,KeyError,TypeError) as e:
  return [f'{path.name}: cannot be read as a list of standards with id and skill ({type(e).__name__}: {e})']
 return [f'{path.name}: standard {i} names unknown skill {s}' for i,s in pairs
         if not isinstance(s,str) or not re.fullmatch(r'[a-z0-9-]+',s) or not (root/'.claude'/'skills'/s/'SKILL.md').is_file()]

def skill_warnings(root):
 """a skill that runs without the owner calls a skill that does not. This is a warning, because the call
 may be limited in the text; the chain must be looked at, not rejected. Once the call is settled, it is written in
 »Uses« as »`skill` (only with the owner)«, and then there is no warning."""
 base=root/'.claude'/'skills';without_items={};calls={}
 for p in sorted(base.glob('*/SKILL.md')) if base.is_dir() else []:
  m=re.search(r'(?ms)^## Contract\n(.*?)(?=^## |\Z)',p.read_text(encoding='utf-8'))
  if not m:continue
  rows=dict(re.findall(r'(?m)^\| ([^|]+?) \| (.*) \|$',m.group(1)))
  without_items[p.parent.name]=rows.get('Runs without the owner','').strip().lower()
  calls[p.parent.name]=[r for r,only_kind in re.findall(r'`([a-z0-9-]+)`( \(only with the owner\))?',rows.get('Uses','').split(';')[0]) if not only_kind]
 return [f'skill {n} runs without the owner, but uses {r}, which does not' for n in sorted(calls) if without_items[n].startswith('yes')
         for r in calls[n] if without_items.get(r,'').startswith('no')]

def skill_loops(calls):
 """Skills must not call each other in a loop. Only references before the first semicolon in »Uses« are
 calls; after the semicolon come hand-overs (e.g. »; afterwards `source-check`«). Each loop is reported once,
 starting at the alphabetically first name."""
 loops=[]
 def walk(start,path,seen):
  for r in calls.get(path[-1],[]):
   if r==start:loops.append(' → '.join(path+[start]))
   elif r>start and r not in seen:walk(start,path+[r],seen|{r})
 for n in sorted(calls):walk(n,[n],{n})
 return [f'skill loop: {l}' for l in sorted(loops)]

AI_ACTIONS={term('extraction'),term('source-check'),term('relations'),term('counterpoint'),'triage',term('merge'),'migration'}
def validate_ai_history(data):
 """Validate recorded events; a note without ai_history gets no invented provenance."""
 if 'ai_history' not in data:return []
 history=data['ai_history'];errors=[]
 if not isinstance(history,list):return ['ai_history must be a list']
 actions=AI_ACTIONS
 for i,event in enumerate(history,1):
  prefix=f'ai_history entry {i}: '
  if not isinstance(event,dict):
   errors.append(prefix+'must be an object');continue
  for field in ['agent','model','model_version','model_id','evidence','note_id','log']:
   if not isinstance(event.get(field),str) or not event[field].strip():errors.append(prefix+'missing text in '+field)
  try:datetime.date.fromisoformat(str(event.get('date')))
  except (ValueError,TypeError):errors.append(prefix+'invalid date')
  if not isinstance(event.get('action'),str) or event['action'] not in actions:errors.append(prefix+'invalid action')
  if not re.fullmatch(r'[a-z][a-z0-9-]+',str(event.get('note_id',''))):errors.append(prefix+'invalid note_id')
  scope=event.get('scope')
  if not isinstance(scope,list) or not scope or any(not isinstance(x,str) or not x.strip() for x in scope):errors.append(prefix+'scope must be a non-empty list of strings')
  if not re.fullmatch(r'\[\[[^\[\]\n]+\]\]',str(event.get('log',''))):errors.append(prefix+'log must be a wikilink')
 return errors

def relation_justifications(d,body,schema,older=None):
 """Argument and bridge connections must be justified with a line under the connections heading (the relation registry).
 Returns (errors, gaps): errors for relations that always need a justification; gaps for other argument relations
 on notes updated from the date the registry gives. The same gaps on notes last updated before that date are
 appended to `older` when a list is given, so they are seen before a check or a correction touches the note."""
 fam=schema.get('relation_families') or {}
 required=set(fam.get('reason_required',[]));checked=set(fam.get('argument',[])+fam.get('bridge',[]))-{'related'}
 since=str(fam.get('reason_required_from','9999'))
 sections=re.findall(r'(?ms)^## '+re.escape(N.heading('connections'))+r'\n(.*?)(?=^## |\Z)',body)
 lines=[l for s in sections for l in s.splitlines() if l.lstrip().startswith('- ')]
 errors=[];gaps=[]
 for field in sorted(checked):
  for ref in d.get(field) or []:
   if not isinstance(ref,str) or not ref.startswith('[['):continue
   target=ref[2:-2].split('|')[0].split('#')[0]
   name=target.split('/')[-1].removesuffix('.md')
   if any('[['+target in l or '[['+name in l for l in lines):continue
   if field in required:errors.append(f'{field} [[{name}]] has no justification under ## {N.heading("connections")}')
   else:
    gap=f'{field} [[{name}]] has no justification line under ## {N.heading("connections")}'
    if str(d.get('updated',''))>=since:gaps.append(gap)
    elif older is not None:older.append(gap)
 return errors,gaps

BLOCK_ID=re.compile(r'(?<![A-Za-z0-9-])(p\d{4}-b\d{4}|b\d{4})(?![A-Za-z0-9])')
def reading_anchors(root,source_path,cache):
 """Block anchors in the current reading editions in a source's folder: anchors in the text and in a PDF reading
 edition's manifest. Reads only those files, never the original, and writes nothing. A clean reading edition without
 block addresses gives an empty set: every block id pointing at it is from an earlier edition. None when the folder
 has no current reading edition, so nothing can be said about a block id."""
 folder=Path(source_path).parent
 if folder in cache:return cache[folder]
 from pdf_contract import ANCHOR
 found=set();current=False
 for q in sorted(folder.glob(N.file('reading_edition')+'*.md')):
  try:
   d,body=load(q)
   if d.get('type')!='source_text' or d.get('snapshot_of'):continue
   current=True
   found.update(m[1] for m in ANCHOR.finditer(body))
   if isinstance(d.get('text_manifest'),str):
    mf=(root/d['text_manifest']).resolve()
    if mf.is_relative_to(root.resolve()) and mf.is_file():
     found.update(b['anchor'] for b in json.loads(mf.read_text(encoding='utf-8')).get('blocks') or [] if isinstance(b,dict) and isinstance(b.get('anchor'),str))
  except Exception:continue
 cache[folder]=found if current else None
 return cache[folder]

def stale_block_references(root,p,d,body,notes,resolve,cache):
 """Reasoning lines under the connections heading that name a block id (p0001-b0004 or b0023) which no current reading
 edition of the sources behind the line has. The sources are the note's own and those of the notes the line
 links to. A line is skipped when none of those sources has a current reading edition."""
 sections=re.findall(r'(?ms)^## '+re.escape(N.heading('connections'))+r'\n(.*?)(?=^## |\Z)',body)
 result=[]
 for line in (l for s in sections for l in s.splitlines() if l.lstrip().startswith('- ')):
  ids=sorted(set(BLOCK_ID.findall(line)))
  if not ids:continue
  holders=[(p,d)]
  for ref in re.findall(r'\[\[([^\]|#]+)',line):
   q=resolve(ref,p)
   if q is not None and q in notes:holders.append((q,notes[q][0]))
  anchors=set();known=False
  for hp,hd in holders:
   if hd.get('type')=='source':candidates=[hp]
   else:candidates=[resolve(r[2:-2],hp) for r in (hd.get('sources') or []) if isinstance(r,str) and r.startswith('[[')]
   for sp in candidates:
    if sp is None or sp not in notes or notes[sp][0].get('type')!='source':continue
    found=reading_anchors(root,sp,cache)
    if found is not None:known=True;anchors|=found
  if not known:continue
  missing=[i for i in ids if not any(a==i or a.endswith('-'+i) for a in anchors)]
  if missing:result.append('block id '+', '.join(missing)+f' under ## {N.heading("connections")} is not in the current reading edition of the sources; give the page or a quote instead')
 return result

def premise_links(p,d,body,notes,resolve):
 """Body text that names another statement as a premise – »builds on« or »as described in« right before a wikilink –
 although the linked statement is not in the note's `based_on`. The premise words are the locale file's pattern `premise_before_link`; at most
 three words may stand between the words and the link, on the same line. The sections for connections, proposals,
 counterpoint, source check and navigation are left out, and so are the owner's own and endorsed notes, links to the
 note itself and links to anything that is not a statement. Reads only what the validator has loaded; writes nothing."""
 if d.get('type') not in ('claim','first_principle','opinion') or d.get('origin')==N.value('values','own','origin') or d.get('endorsement'):return []
 skipped=tuple(N.heading(k) for k in ('connections','proposed_connections','counterpoint','source_check','navigation'))
 parts=re.split(r'(?m)^## ',body)
 text=parts[0]+''.join('## '+x for x in parts[1:] if not x.split('\n',1)[0].strip().startswith(skipped))
 based=set()
 for ref in d.get('based_on') or []:
  if isinstance(ref,str) and ref.startswith('[['):based.add(resolve(ref[2:-2],p))
 words=N.pattern('premise_before_link').pattern
 result=[];seen=set()
 for m in re.finditer(r'(?i)(?<!\w)('+words+r')[ \t]+(?:[^\s\[\].!?]+[ \t]+){0,3}\[\[([^\]|#]+)',text):
  q=resolve(m[2],p)
  if q is None or q==p or q in based or q in seen or q not in notes:continue
  if notes[q][0].get('type') not in ('claim','first_principle','opinion'):continue
  seen.add(q)
  result.append(f'the body text says »{m[1]}« about [[{q.stem}]], which is not in based_on; after a source check, correct the text or the relation')
 return result

def connection_section_faults(body):
 """A connections heading that stands twice in a note, and a line or paragraph that stands more than once under it
. Lines under 80 characters are not counted: a short label, such as the import's line for a relation's
 earlier kind, may stand once per relation."""
 sections=re.findall(r'(?ms)^## '+re.escape(N.heading('connections'))+r'[ \t]*\n(.*?)(?=^## |\Z)',body)
 result=[]
 if len(sections)>1:result.append(f'## {N.heading("connections")} stands {len(sections)} times; gather the lines under one heading')
 counts={}
 for s in sections:
  for line in s.splitlines():
   key=' '.join(line.split())
   if len(key)>=80:counts[key]=counts.get(key,0)+1
 repeated=sorted((k,n) for k,n in counts.items() if n>1)
 if repeated:result.append(f'{len(repeated)} line(s) stand more than once under ## {N.heading("connections")}, up to {max(n for _,n in repeated)} times, e.g. »{repeated[0][0][:60]}«; keep one copy and put the rest in the note history')
 return result

def load_schema(root):
 # The value lists are keys in types.json and are read in the bank's language (bank_schema.types).
 return bank_schema.types(root)

STATEMENTS=['claim','first_principle','opinion']

# Project folders: one project per folder 36-Projects/<Title>/ with the project note <Title>.md, drafts and
# conversation logs; finished projects are archived in 99-Archive/Projects/<Title>/. The folder is the exception to »the folder
# gives the type«, so the exception is kept narrow here: only project, piece and conversation, exactly one project note, and
# everything else in the folder points to the project. Folder names in the bank's language (bank_schema).
N=bank_schema.names();F=N.folder
ARCHIVED_PROJECTS=F('archive')+'/'+N.sub('archived_projects')
PROJECT_FOLDERS=(F('projects'),ARCHIVED_PROJECTS)
PROJECT_TYPES={'project','piece','conversation'}
def project_folder(root,p):
 """The project folder the note lies in (36-Projects/<Title>/ or 99-Archive/Projects/<Title>/), otherwise None."""
 rel=p.relative_to(root).as_posix()
 for base in PROJECT_FOLDERS:
  if rel.startswith(base+'/') and rel.count('/')>base.count('/')+1:return root/base/rel[len(base)+1:].split('/')[0]
 return None
def _stem(ref):
 return str(ref).strip().removeprefix('[[').removesuffix(']]').split('|')[0].split('#')[0].split('/')[-1].removesuffix('.md')
def validate_project_folders(root,notes,only=None):
 """Errors: a foreign type in the folder, wrong number or name of the project note, a draft or log without part_of to the
 project, and a finished piece (ready, published) in an archived folder, because the product must leave the workshop before
 the folder is deleted. Warnings: a loose project note directly in 36-Projects/ and a closed project that is not archived."""
 errors=[];warnings=[]
 for base in PROJECT_FOLDERS:
  b=root/base
  if not b.is_dir():continue
  for folder in sorted(q for q in b.iterdir() if q.is_dir()):
   if only is not None and folder not in only:continue  # scoped check: only the affected project folders
   rel=folder.relative_to(root).as_posix()
   inside=[(p,d) for p,(d,_) in notes.items() if p.is_relative_to(folder)]
   project_rows=[p for p,d in inside if d.get('type')=='project']
   for p,d in inside:
    if d.get('type') not in PROJECT_TYPES:errors.append(f'{rel}: {p.name} has type {d.get("type")}; a project folder holds only project, piece and conversation')
    elif d.get('type')!='project' and not any(_stem(ref)==folder.name for ref in d.get('part_of') or [] if isinstance(ref,str)):errors.append(f'{rel}: {p.name} is missing part_of to the project [[{folder.name}]]')
    if base==ARCHIVED_PROJECTS and d.get('type')=='piece' and d.get('status') in (N.field('status','ready','piece'),N.field('status','published','piece')):errors.append(f'{rel}: {p.name} is a finished piece ({d["status"]}) in an archived project folder; move it to {F("pieces")}/')
   if len(project_rows)!=1:errors.append(f'{rel}: the project folder must have exactly one project note; found {len(project_rows)}')
   elif project_rows[0].stem!=folder.name:errors.append(f'{rel}: the project note must have the folder\'s name; found {project_rows[0].name}')
   elif base==F('projects') and notes[project_rows[0]][0].get('status') in (N.field('status','completed','project'),N.field('status','abandoned','project')):warnings.append(f'{rel}: the project is {notes[project_rows[0]][0]["status"]}, but the folder is not archived in {ARCHIVED_PROJECTS}/')
  if base==F('projects') and only is None:
   for p in sorted(b.glob('*.md')):
    if p in notes and notes[p][0].get('type')=='project':warnings.append(f'{p.relative_to(root).as_posix()}: loose project note without a project folder; move it to {F("projects")}/{p.stem}/')
 return errors,warnings

# The career branch: every career type has its own folder under 40-Career/, so the folder gives the type, as
# Ontology requires. The link between type and folder applies only to the career types. Career sources are
# attachments from the owner's working life and always confidential.
CAREER_FOLDERS={kind_name:N.career_folder(kind_name) for kind_name in N.data['career_folders']}  # e.g. position -> 40-Career/Positions
# Career terms are split by kind into subfolders, so the folder shows that roles, levels, industries, competence
# areas etc. are eight different things and not one bag of terms. One place for the names; scripts, tests
# and the validator use career_folder.
# Keyed on the kind value the notes carry (e.g. role -> Roles); the names are in the locale file.
TERM_FOLDERS={N.value('kinds',k,'career_term'):folder for k,folder in N.data['career_term_folders'].items()}
def career_folder(kind_name,kind=None):
 """The folder for a career note: the type's folder, and for a career term the subfolder for its kind."""
 folder=CAREER_FOLDERS[kind_name]
 if kind_name=='career_term':
  if kind not in TERM_FOLDERS:return None
  return folder+'/'+TERM_FOLDERS[kind]
 return folder
CAREER_SOURCE_KINDS=CAREER_KINDS  # one place: source_paths.py
EVIDENCE=list(N.data['values']['evidence'].values());CAREER=N.field('domain','career')

def validate_career_note(root,p,d):
 """The fields on the career types. Each check says why it exists."""
 kind_name=d.get('type');kind=d.get('kind');errors=[];folder=career_folder(kind_name,kind)
 if folder is None:errors.append('career term without a known kind; the folder cannot be determined')
 elif not p.relative_to(root).as_posix().startswith(folder+'/'):errors.append(f'{kind_name}{" ("+kind+")" if kind_name=="career_term" else ""} belongs in the folder {folder}')
 # Positions, deliverables and competence areas get 1–3 subdomains; competences and other terms get none.
 topics=d.get('topics')
 if kind_name in ('position','deliverable') or (kind_name=='career_term' and kind==N.field('kind','competency-area','career_term')):
  if not isinstance(topics,list) or not 1<=len(topics)<=3:errors.append('must have 1–3 subdomains in topics')
 elif kind_name=='competence' and topics:errors.append('competences get no topics; they reach them through the competence area')
 elif kind_name=='career_term' and topics:errors.append('topics only on career_term with kind '+N.field('kind','competency-area','career_term'))
 if topics and not d.get('domains'):errors.append('topics without domains')
 # Career notes belong to the owner's own working life, the career domain: it is always the first domain.
 if (d.get('domains') or [None])[0]!=CAREER:errors.append(f'career notes have {CAREER} as the first domain')
 # Only levels have rank; it orders the levels from 1 (most junior) upwards, so level can be drawn over time.
 if 'rank' in d and not (kind_name=='career_term' and kind==N.field('kind','seniority','career_term') and isinstance(d['rank'],int) and d['rank']>=1):errors.append('rank only on career_term with kind '+N.field('kind','seniority','career_term')+', as an integer from 1')
 # A recommendation is another person's verbatim assessment of the owner's work in a position: quote, sender and position are required.
 if kind_name=='recommendation':
  if not isinstance(d.get('quote'),str) or not d['quote'].strip():errors.append('recommendation without quote')
  errors.extend(f'recommendation without {field}' for field in ('by','about_position') if not d.get(field))
 # A result says with evidence how the effect is known; confidence exists only on statements from sources.
 if kind_name=='result':
  if 'confidence' in d:errors.append('a result has evidence, not confidence')
  if d.get('evidence') is not None and d['evidence'] not in EVIDENCE:errors.append('invalid evidence')
 # Position and deliverable have no status: an empty date_end means ongoing. time_share is the share of a full-time year.
 if kind_name in ('position','deliverable') and 'status' in d:errors.append(f'{kind_name} has no status')
 if kind_name=='position' and 'time_share' in d and not (isinstance(d['time_share'],(int,float)) and 0<d['time_share']<=1):errors.append('time_share must be above 0 and at most 1')
 # Dates may be year, month or day, as far as they are known; empty means ongoing or unknown.
 for field in ('date_start','date_end','at_date','valid_until'):
  v=d.get(field)
  if v not in (None,'') and not re.fullmatch(r'\d{4}(-\d{2}(-\d{2})?)?',str(v)):errors.append(f'invalid {field}')
 return errors

class ScopedNotes(dict):
 """Notes in the scoped check: the affected ones are loaded; a neighbour is loaded only when a check asks for it."""
 def __init__(self,root):super().__init__();self.root=root;self.lazy=False;self.failed=set()
 def __contains__(self,p):
  if dict.__contains__(self,p):return True
  if not self.lazy or p is None or p in self.failed:return False
  p=Path(p)
  try:rel=p.relative_to(self.root)
  except ValueError:return False
  if p.suffix!='.md' or not p.is_file() or any(x.startswith('.') for x in rel.parts) or bank_schema.is_template(p) or p.name in ['README.md','AGENTS.md','CLAUDE.md']:return False
  try:self[p]=load(p);return True
  except Exception:self.failed.add(p);return False

def validate(root,scope=None,changed_pdfs=None,scope_reason=None):
 """Full check, or with scope (paths) only the affected notes and what they point to.
 Global promises are kept in the scoped check without reading the whole bank: file names from the folder listing, duplicate
 id and broken links to deleted files via git grep, duplicate PDF by comparing the changed PDFs with files of the same size
 and, for a shrunk copy, of the original's size. scope_reason is why the scope was chosen; it is shown in the result."""
 schema=load_schema(root);errors=[];ids={};names={};topic_warnings=[];subdomain=None
 scoped=scope is not None;scope={Path(x) for x in scope} if scoped else None
 notes=ScopedNotes(root) if scoped else {}
 files=sorted(bank_files(root))
 in_source_folder={}  # file name → all occurrences so far lie inside a source folder (the same name is allowed there)
 filename_length_warnings=[]
 for p in files:
  # A name longer than most file systems take cannot be checked out on another machine.
  size=filename_bytes(p.name)
  if size>FILENAME_MAX_BYTES:errors.append(f'File name too long: {p.relative_to(root)} is {size} bytes; most file systems take at most {FILENAME_MAX_BYTES}, so give the note a shorter title')
  elif size>FILENAME_WARN_BYTES:filename_length_warnings.append(f'{p.relative_to(root).as_posix()}: {size} bytes')
  key=unicodedata.normalize('NFC',p.name).casefold();parts=p.relative_to(root).parts;inside=len(parts)>=3 and parts[0]==F('sources')
  if key in names and not (inside and in_source_folder[key]):errors.append(f'Duplicate file name: {p.relative_to(root)} / {names[key][0].relative_to(root)}')
  in_source_folder[key]=in_source_folder.get(key,True) and inside
  names.setdefault(key,[]).append(p)
  if p.suffix!='.md' or bank_schema.is_template(p) or p.name in ['README.md','AGENTS.md','CLAUDE.md']:continue
  # A Markdown file the owner sent as a source is an original, not a note: in the queue and in a source's material folder.
  if parts[:2]==(F('inbox'),N.sub('queue')) or (inside and N.sub('source_material') in parts[2:-1]):continue
  if scoped and p not in scope:continue
  try:d,body=load(p)
  except Exception as e:errors.append(f'YAML {p.name}: {e}');continue
  notes[p]=(d,body)
  errors.extend(f'{p.name}: {e}' for e in validate_ai_history(d))
  for field in ['id','type','origin','created','updated']:
   if not d.get(field):errors.append(f'{p.name}: missing {field}')
  id=d.get('id')
  if id in ids:errors.append(f'Duplicate id {id}')
  ids[id]=p
  kind_name=d.get('type')
  if kind_name not in schema['types']:errors.append(f'{p.name}: unknown type {kind_name}')
  if not re.fullmatch(r'[a-z][a-z0-9-]+',str(id)):errors.append(f'{p.name}: invalid id')
  if d.get('origin') not in schema['values']['origin']:errors.append(f'{p.name}: invalid origin')
  if d.get('origin')==N.value('values','agent','origin') and d.get('method') not in schema['values']['method']:errors.append(f'{p.name}: missing AI method')
  for field in ['created','updated']:
   try:datetime.date.fromisoformat(str(d.get(field)))
   except (ValueError,TypeError):errors.append(f'{p.name}: invalid {field}')
  # Domains are for subject notes; actors and products do not belong to a theme.
  if kind_name in ['person','organization','product']:
   if d.get('domains'):errors.append(f'{p.name}: people, organisations and products have no domains')
  elif kind_name in CAREER_FOLDERS:
   # Career notes have the career domain first and the topics' domains after it; the requirement is in validate_career_note.
   if d.get('domains') is not None and (not isinstance(d['domains'],list) or not set(d['domains'])<=set(schema['domains'])):errors.append(f'{p.name}: invalid domains')
  elif kind_name not in ['system','inbox']:
   # A bank without any domain yet (a new bank) cannot require one; the requirement starts with the first domain.
   if not isinstance(d.get('domains'),list) or (not d['domains'] and schema['domains']) or not set(d['domains'])<=set(schema['domains']):errors.append(f'{p.name}: invalid domains')
   # The career domain is the owner's own working life: only the career branch, the career sources (the five career kinds and
   # the sources the career branch cites), notes marked confidential and the owner's reflections.
   # Statements, theme sources, reading editions and subdomains about working life as a theme use another domain.
   elif CAREER in d['domains'] and kind_name in ['claim','opinion','first_principle','tension','source','source_text','own_words','topic'] \
     and F('archive') not in p.parts and N.sub('historic_notes') not in p.parts \
     and not (kind_name=='source' and d.get('kind') in CAREER_SOURCE_KINDS) and not (kind_name=='topic' and d.get('kind')==N.field('kind','domain','topic')) \
     and d.get('confidential') is not True and not (kind_name=='source' and unicodedata.normalize('NFC',p.stem).casefold() in career_cited(root)):errors.append(f'{p.name}: the domain {CAREER} is the owner\'s career; working life as a theme is another domain')
  # Topics are subdomains from Theme structure, and the domains are derived from them. The career domain is outside the
  # derivation; its rule is above. A warning, not an error, because the agent can correct it with classify_notes.py.
  if isinstance(d.get('topics'),list) and d['topics'] and kind_name not in ['person','organization','product','topic'] and F('archive') not in p.parts:
   if subdomain is None:
    from classify_notes import subdomains;subdomain=subdomains(root)
   topic_names=[str(t).strip('[]').split('|')[0] for t in d['topics']]
   bad=[t for t in topic_names if t not in subdomain]
   if bad:topic_warnings.append(f'{p.relative_to(root).as_posix()}: topics that are not subdomains: {", ".join(bad)}')
   else:
    derived=list(dict.fromkeys(subdomain[t]['domain'] for t in topic_names))
    if set(d.get('domains') or [])-{CAREER}!=set(derived):topic_warnings.append(f'{p.relative_to(root).as_posix()}: domains {d.get("domains")} do not match the topics\' {derived}')
  # Projects get kind in a project folder; a loose project note directly in 36-Projects/ is reported as a warning until it is moved.
  if kind_name in schema['kinds'] and d.get('kind') not in schema['kinds'][kind_name] and not (kind_name=='project' and d.get('kind') is None and not project_folder(root,p)):errors.append(f'{p.name}: invalid kind')
  if kind_name in schema['statuses'] and d.get('status') not in schema['statuses'][kind_name]:errors.append(f'{p.name}: invalid status')
  if kind_name in schema.get('optional_kinds',{}) and d.get('kind') not in schema['optional_kinds'][kind_name]+[None]:errors.append(f'{p.name}: invalid kind')
  if d.get('endorsement') is not None:
   if d['endorsement'] not in schema['endorsement'] or kind_name not in STATEMENTS:errors.append(f'{p.name}: invalid endorsement')
   if '## '+N.heading('counterpoint') not in body or not d.get('approval_reference'):errors.append(f'{p.name}: missing counterpoint section or approval')
  if d.get('identity') not in [None,N.field('identity','incomplete')] or (d.get('identity') and kind_name not in ['person','organization']):errors.append(f'{p.name}: invalid identity')
  if kind_name in STATEMENTS:
   if not d.get('sources') and not d.get('endorsement'):errors.append(f'{p.name}: statement without a source')
   if d.get('source_check') not in schema['values']['source_check']:errors.append(f'{p.name}: invalid source_check')
   if kind_name=='opinion':
    if 'confidence' in d:errors.append(f'{p.name}: an opinion or advice has no confidence rating')
    if not d.get('by'):errors.append(f'{p.name}: opinion or advice without a sender')
   elif d.get('confidence') not in schema['values']['confidence']:errors.append(f'{p.name}: invalid confidence')
   if d.get('source_check')==N.value('values','checked','source_check') and '## '+N.heading('source_check') not in depth_doc(root,d,body):errors.append(f'{p.name}: check without documentation')
  if kind_name=='source':
   if d.get('presentation')==term('short-v1'):
    try:
     from source_form import inspect_source
     inspect_source(root,p,d)
    except (ValueError,KeyError,TypeError,OSError) as error:errors.append(f'{p.name}: source form: {error}')
   for field in ['url','reference','published','materials']:
    if field not in d:errors.append(f'{p.name}: missing {field}')
   if d.get('url_basis') and not valid_url_basis(d['url_basis']):errors.append(f'{p.name}: url_basis has an unknown basis value')
   if 'published' in d and not valid_publication(d['published']):errors.append(f'{p.name}: published must be YYYY, YYYY-MM, YYYY-MM-DD or {UNKNOWN}')
  # The career branch. `position` is a job held; stances are opinion with endorsement and are checked above.
  if kind_name in CAREER_FOLDERS:errors.extend(f'{p.name}: {e}' for e in validate_career_note(root,p,d))
  # locale is optional; without the field the note is in the content language. If present, it is a short language code such as da or en.
  if 'locale' in d and not re.fullmatch(r'[a-z]{2,3}(-[A-Za-z]{2,4})?',str(d.get('locale'))):errors.append(f'{p.name}: invalid locale')
  # The whole bank is confidential. `confidential: true` says more: also in a piece the owner publishes, the note may only be used
  # as the lesson in the owner's own words, with no name, no quote and nothing that identifies the person or the case. The reasons
  # say who can lift the mark, so a mark without a reason, or a reason without the mark, is an error. No type gets the mark by itself.
  if 'job_confidential' in d:errors.append(f'{p.name}: job_confidential is replaced by confidential: true with confidential_reasons')
  reasons=d.get('confidential_reasons')
  if 'confidential' in d and d['confidential'] is not True:errors.append(f'{p.name}: confidential is true or absent')
  if d.get('confidential') is True and (not isinstance(reasons,list) or not reasons or len(set(map(str,reasons)))!=len(reasons) or not set(map(str,reasons))<=set(schema['values']['confidential_reasons'])):
   errors.append(f'{p.name}: confidential: true needs confidential_reasons, one or more of: '+', '.join(schema['values']['confidential_reasons']))
  if reasons is not None and d.get('confidential') is not True:errors.append(f'{p.name}: confidential_reasons without confidential: true')
  if kind_name=='source_text':
   # A format the checks do not know must be an error: the PDF check only looks at the formats it knows.
   if not d.get('snapshot_of') and d.get('format') not in (term('source-extract-v1'),term('source-extract-v3')):errors.append(f'{p.name}: unknown reading edition format {d.get("format")}')
   if d.get('presentation')==term('clean-v1'):
    try:
     from source_form import inspect_generic
     inspect_generic(root,p,d,body)
    except (ValueError,KeyError,TypeError,OSError) as error:errors.append(f'{p.name}: form check: {error}')
   for field in ['format','source_ids','material_id','material_path','material_sha256','coverage','language','extractor']:
    if not d.get(field):errors.append(f'{p.name}: missing {field}')
   if d.get('coverage') not in [term('full'),term('partial'),term('excerpt')]:errors.append(f'{p.name}: invalid coverage')
   f=root/str(d.get('material_path'))
   if not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest()!=d.get('material_sha256'):errors.append(f'{p.name}: original does not match')
  if kind_name=='project':
   for field in ['goal','next_step','paused_at']:
    if not d.get(field):errors.append(f'{p.name}: missing {field}')
  for material in d.get('materials',[]):
   if material.get('kind') not in [term('original-file'),term('full-source-text'),term('transcript'),term('excerpt'),term('ai-summary'),'reference',UNKNOWN]:errors.append(f'{p.name}: invalid material kind')
   if material.get('path'):
    f=root/material['path']
    if not f.is_file():errors.append(f'{p.name}: missing material {material["path"]}')
    elif hashlib.sha256(f.read_bytes()).hexdigest()!=material.get('sha256'):errors.append(f'{p.name}: material changed {material["path"]}')
  if d.get('type')=='own_words' and not d.get('approval_reference'):errors.append(f'{p.name}: own words without approval_reference')
  # A piece on its way out that draws on a marked note needs the owner's yes after having seen the list (confidential_check.py).
  if d.get('type')=='piece' and d.get('status') in (N.field('status','ready','piece'),N.field('status','published','piece')) and not d.get('confidential_review'):
   import confidential_check
   drawn=[m['note'].rsplit('/',1)[-1].removesuffix('.md') for m in confidential_check.findings(root,p)[0]]
   if drawn:errors.append(f'{p.name}: the piece is {d["status"]} and draws on notes marked confidential ('+', '.join(drawn)+') without confidential_review; run confidential_check.py and get the owner\'s yes')
  # Moved history (tidy_history.py) lies in the hidden .history/ and must exist and belong to the note.
  if 'history' in d:
   h=str(d['history']);hf=root/h
   if not h.startswith(term('.history/')) or not hf.is_file():errors.append(f'{p.name}: missing history file {h}')
   else:
    try:hd=yaml.safe_load(hf.read_text(encoding='utf-8').split('---',2)[1]) or {}
    except Exception:hd={}
    if hd.get('snapshot_of')!=d.get('id'):errors.append(f'{p.name}: the history file does not belong to the note {h}')
  # The text of the source checks lies in the hidden .evidence/ and must exist and belong to the note.
  if 'evidence_file' in d:
   e=str(d['evidence_file']);ef=root/e
   if not e.startswith(term('.evidence')+'/') or not ef.is_file():errors.append(f'{p.name}: missing evidence file {e}')
   else:
    try:ed=yaml.safe_load(ef.read_text(encoding='utf-8').split('---',2)[1]) or {}
    except Exception:ed={}
    if ed.get('evidence_of')!=d.get('id'):errors.append(f'{p.name}: the evidence file does not belong to the note {e}')
 if scoped:
  from scope_check import ids_with
  for i,path_list in ids_with(root,[d.get('id') for d,_ in notes.values() if d.get('id')]).items():
   other_items=[root/x for x in path_list if root/x not in scope]
   for q in other_items:
    try:
     if load(q)[0].get('id')==i:errors.append(f'Duplicate id {i}')
    except Exception:pass
 # PDF approvals are bound to the exact original, raw layers, page text and reading edition.
 from pdf_contract import FORMATS,inspect_reading,citation_errors
 pdf_readings={};text_warnings=[]
 # A deficient environment must not look like errors in the sources or stop the check halfway.
 from local_env import check as environment_check
 environment=environment_check('validate')
 if not environment['ok']:
  # Only an error when something is left unchecked: a PDF reading edition or a bound citation. A bank without either skips nothing.
  if any(isinstance(d,dict) and ((d.get('type')=='source_text' and d.get('format') in FORMATS and not d.get('snapshot_of')) or d.get('text_citations')) for d,_ in notes.values()):
   errors.append('Environment: PDF text check skipped ('+'; '.join(environment['problems'])+'). Build the environment with the owner\'s yes: python3 .system/scripts/local_env.py --find-python docling, then --build docling --python <the python found>')
 for p,(d,body) in notes.items():
  if not environment['ok']:break
  if d.get('type')=='source_text' and d.get('format') in FORMATS and not d.get('snapshot_of'):
   try:
    control=inspect_reading(root,p,d,body)
    pdf_readings[d['id']]=control
   except (ValueError,KeyError,TypeError,OSError,ImportError) as error:errors.append(f'{p.relative_to(root)}: PDF text check: {error}')
 # Scoped: a changed statement may cite an unchanged source's reading edition; it is loaded too, so the quote is not reported as an error.
 # The reading edition's own errors are not reported here; they are reported when it is itself in scope.
 if scoped and environment['ok']:
  from scope_check import ids_with
  is_cited={c['reading_id'] for d,_ in list(notes.values()) for c in (d.get('text_citations') or []) if isinstance(c,dict) and isinstance(c.get('reading_id'),str)}-set(pdf_readings)
  for i,path_list in ids_with(root,sorted(is_cited)).items():
   for x in path_list:
    q=root/x
    try:
     d,body=load(q)
     if d.get('id')==i and d.get('type')=='source_text' and d.get('format') in FORMATS and not d.get('snapshot_of'):pdf_readings[i]=inspect_reading(root,q,d,body)
    except Exception:pass
 for p,(d,body) in notes.items():
  citations=d.get('text_citations',[])
  if not isinstance(citations,list):
   errors.append(f'{p.name}: text_citations must be a list');continue
  for i,citation in enumerate(citations,1):
   required=['reading_id','anchor','quote','reading_sha256','source_sha256','review_sha256']
   if not isinstance(citation,dict) or any(not isinstance(citation.get(key),str) or not citation[key] for key in required):
    errors.append(f'{p.name}: text citation {i} lacks the quote\'s identity and version binding');continue
   if isinstance(citation,dict) and citation.get('status')==term('awaiting-recheck'):
    text_warnings.append(f'{p.relative_to(root)}: text citation {i} awaits re-check');continue
   if isinstance(citation,dict) and citation.get('status',term('checked'))!=term('checked'):
    errors.append(f'{p.name}: invalid text citation status');continue
   if environment['ok']:errors.extend(f'{p.name}: text citation {i}: {error}' for error in citation_errors(root,citation,pdf_readings))
 owners=[d.get('id') for d,_ in notes.values() if d.get('type')=='person' and d.get('kind')==N.value('optional_kinds','owner','person')];owner_id=bank_schema.owner(root)
 # The bank's own settings and the schema's locale files.
 errors.extend(bank_schema.check(root))
 if scoped:
  if owner_id and any(o!=owner_id for o in owners):errors.append(f'Owner person does not match the type registry: {owners}')
 elif owner_id and owners!=[owner_id]:errors.append(f'Owner person does not match the type registry: {owners}')
 # The originals live in .claude/skills; Codex finds them through one relative folder symlink.
 errors.extend(validate_skill_links(root))
 errors.extend(validate_skill_contracts(root))
 errors.extend(validate_standards(root))
 # The improvement register: nothing stands as approved or done without the owner's quoted yes.
 from improvement_register import validate_register
 errors.extend(validate_register(root))
 # A PDF may exist only once; shrunk copies are compared through the original's hash.
 shrinkpath=root/term('00-Settings/curation/shrunk-attachments.json')
 shrunk_files=json.loads(shrinkpath.read_text(encoding='utf-8'))['files'] if shrinkpath.exists() else []
 shrunk={f['path']:f['original_sha256'] for f in shrunk_files}
 pdfs={}
 if scoped:
  # Equal bytes have equal size: only PDFs with the same size as a changed PDF, and shrunk copies via the register, are hashed.
  changed=[Path(x) for x in changed_pdfs or [] if Path(x).is_file()]
  if changed:
   sizes={q.stat().st_size for q in changed}
   # A changed shrunk copy stands for its original: an unshrunk copy of the same original has the original's size.
   changed_rel={q.relative_to(root).as_posix() for q in changed if q.is_relative_to(root)}
   sizes|={f['original_bytes'] for f in shrunk_files if f['path'] in changed_rel and type(f.get('original_bytes')) is int}
   for p in material_files(root,'.pdf'):
    rel=p.relative_to(root).as_posix()
    if p in changed or rel in shrunk or p.stat().st_size in sizes:
     h=shrunk.get(rel) or hashlib.sha256(p.read_bytes()).hexdigest()
     if h in pdfs and (p in changed or pdfs[h] in changed):errors.append(f'Duplicate PDF: {p.relative_to(root)} / {pdfs[h].relative_to(root)}; use .system/scripts/remove_pdf_duplicates.py')
     pdfs.setdefault(h,p)
 else:
  for p in material_files(root,'.pdf'):
   h=shrunk.get(p.relative_to(root).as_posix()) or hashlib.sha256(p.read_bytes()).hexdigest()
   if h in pdfs:errors.append(f'Duplicate PDF: {p.relative_to(root)} / {pdfs[h].relative_to(root)}; use .system/scripts/remove_pdf_duplicates.py')
   pdfs[h]=p
 def resolve(ref,current):
  target=ref.split('|')[0].split('#')[0]
  if not target:return current
  target=unquote(target)
  return resolve_link(root,target,current,names)
 # Files deleted with empty-trash are listed in .history/deleted.json and can be recovered from Git; links to them are not broken.
 try:
  from empty_trash import deleted
  deleted_names,deleted_paths=deleted(root)
 except ImportError:  # a bank without the housekeeping module has deleted nothing with it
  deleted_names,deleted_paths=set(),set()
 def deleted_link(ref):
  t=unquote(ref.split('|')[0].split('#')[0]).strip()
  return unicodedata.normalize('NFC',t.removesuffix('.md').rsplit('/',1)[-1]).casefold() in deleted_names

 from depth_levels import schema as depth_schema_of,validate_note as depth_rules
 depth_schema=depth_schema_of(root);depth_warnings={}
 linkcount=0;archived_logs={};relation_gaps=[];relation_gaps_older=[];block_reference_warnings=[];anchor_cache={};premise_link_warnings=[];connection_section_warnings=[];repeated_field_warnings=[]
 if scoped:notes.lazy=True
 for p in (files if not scoped else [q for q in files if q in scope]):
  if p.suffix!='.md' or bank_schema.is_template(p):continue
  d,body=notes[p] if dict.__contains__(notes,p) else load(p)
  def strings(value):
   if isinstance(value,str):return [value]
   if isinstance(value,dict):return [s for v in value.values() for s in strings(v)]
   if isinstance(value,list):return [s for v in value for s in strings(v)]
   return []
  text=body+'\n'+'\n'.join(strings(d))
  for ref in re.findall(r'\[\[([^\]]+)\]\]',text):
   linkcount+=1
   # A target starting with '<' is a placeholder in an example: '<' cannot be in a file name.
   if not ref.startswith('<') and resolve(ref,p) is None and not deleted_link(ref):errors.append(f'{p.name}: broken wikilink {ref}')
  for ref in re.findall(r'(?<!!)\[[^\]]*\]\(([^)]+)\)',text):
   ref=ref.strip('<>')
   if re.match(r'^[a-zA-Z]+:|^#',ref):continue
   f=(p.parent/unquote(ref.split('#')[0])).resolve()
   if not f.is_file() and not (f.is_relative_to(root.resolve()) and f.relative_to(root.resolve()).as_posix() in deleted_paths):errors.append(f'{p.name}: broken Markdown link {ref}')
  if p not in notes:continue
  d,body=notes[p]
  history=d.get('ai_history',[])
  for event in history if isinstance(history,list) else []:
   if not isinstance(event,dict) or not isinstance(event.get('log'),str):continue
   ref=event['log']
   if not re.fullmatch(r'\[\[[^\[\]\n]+\]\]',ref):continue
   dest=resolve(ref[2:-2],p)
   if dest is None and deleted_link(ref[2:-2]):continue
   if dest is not None and dest not in notes and dest.is_relative_to(root/term('.history/conversations')):
    # Batch logs lie hidden in the archive (write-log); they are still conversation logs.
    if dest not in archived_logs:archived_logs[dest]=load(dest)[0]
    if archived_logs[dest].get('type')=='conversation':continue
   if dest not in notes or notes[dest][0].get('type')!='conversation':errors.append(f'{p.name}: ai_history log must point to a conversation log')
  # Read depth and check depth: missing fields are warnings until depth_strict.
  srcnotes=[notes[q][0] for q in (resolve(ref[2:-2],p) for ref in (d.get('sources') or []) if isinstance(ref,str) and ref.startswith('[[')) if q in notes and notes[q][0].get('type')=='source']
  dep_errors,dep_warnings=depth_rules(d,depth_doc(root,d,body),srcnotes,depth_schema)
  errors+=[f'{p.name}: {e}' for e in dep_errors]
  for w in dep_warnings:
   depth_warnings[w]=depth_warnings.get(w,0)+1
  rel_older=[]
  rel_errors,rel_gaps=relation_justifications(d,body,schema,rel_older)
  errors+=[f'{p.name}: {e}' for e in rel_errors]
  relation_gaps+=[f'{p.name}: {g}' for g in rel_gaps]
  relation_gaps_older+=[f'{p.name}: {g}' for g in rel_older]
  premise_link_warnings+=[f'{p.name}: {w}' for w in premise_links(p,d,body,notes,resolve)]
  connection_section_warnings+=[f'{p.name}: {w}' for w in connection_section_faults(body)]
  repeated_field_warnings+=[f'{p.name}: {w}' for w in REPEATED_FIELDS.get(p,[])]
  if BLOCK_ID.search(body):block_reference_warnings+=[f'{p.name}: {w}' for w in stale_block_references(root,p,d,body,notes,resolve,anchor_cache)]
  for field,rule in schema['relations'].items():
   if field not in d:continue
   if not isinstance(d[field],list):errors.append(f'{p.name}: {field} must be a list');continue
   for ref in d[field]:
    if not isinstance(ref,str) or not re.fullmatch(r'\[\[.+\]\]',ref):errors.append(f'{p.name}: relation is not a wikilink {field}');continue
    q=resolve(ref[2:-2],p)
    if q not in notes:errors.append(f'{p.name}: relation without an entity target {field}');continue
    dest=notes[q][0].get('type')
    # The owner edge points only to the owner's person note, found through owner in bank.json and never by name.
    if field=='held_by' and notes[q][0].get('id')!=bank_schema.owner(root):errors.append(f'{p.name}: held_by must point to the owner\'s person note')
    # Career notes get subdomains like all subject notes, not domain notes or archived topics.
    if field=='topics' and d.get('type') in CAREER_FOLDERS and notes[q][0].get('kind')!=N.field('kind','subdomain','topic'):errors.append(f'{p.name}: career notes get only subdomains in topics')
    if '*' not in rule['from'] and d['type'] not in rule['from']:errors.append(f'{p.name}: illegal from-type {field}')
    if '*' not in rule['to'] and dest not in rule['to']:errors.append(f'{p.name}: illegal target type {field} → {dest}')
 # The project folders: types, project note, part_of and finished pieces in the archive.
 touched=None
 if scoped:
  touched={f for f in (project_folder(root,q) for q in scope if q.is_relative_to(root)) if f}
  for folder in touched:
   for x in folder.rglob('*.md'):x in notes
 project_errors,project_warnings=validate_project_folders(root,notes,touched);errors+=project_errors
 # New checked statements from sources with checked PDF text must have an exact quote (from the bank's rule_start 'bound_citation').
 if scoped:
  # The reading editions of the affected statements' sources, so the citation gap can be decided without reading every source.
  for p,(d,body) in list(notes.items()):
   if d.get('type') not in ('claim','first_principle','opinion'):continue
   for ref in d.get('sources') or []:
    q=resolve(ref[2:-2],p) if isinstance(ref,str) and ref.startswith('[[') else None
    if q is not None and q in notes:
     for x in q.parent.glob(N.file('reading_edition')+'*.md'):x in notes
 citation_gaps=find_citation_gaps(root,notes,resolve,FORMATS)
 # The queue's files: a warning, not an error, because settling it may need the owner's answer.
 from queue_source import entries as queue_items,file_state as queue_state
 queue_warnings=[]
 if (root/F('inbox')/N.sub('queue')).is_dir():
  for item in queue_items(root):
   state=queue_state(root,item)['state']
   if state not in ('ok','link'):queue_warnings.append(f"{item['id']}: {state} ({item.get('file')}); see queue_source.py --verify")
 # File names with characters Windows does not accept: a warning, because a renaming needs the owner's yes.
 filename_warnings=sorted(p.relative_to(root).as_posix() for p in notes if invalid_filename_chars(p.stem))
 # Sources without a sender: a warning, because the owner approves a sender or rejects the source.
 sender_warnings=sorted(p.relative_to(root).as_posix() for p,(d,_) in ((q,notes[q]) for q in notes) if isinstance(d,dict) and d.get('type')=='source' and not has_sender(d))
 # Generated pages (the opinion overview and people's sections, navigation and the browse overviews) must be up to date;
 # a warning, because a script recreates them.
 overview_warnings=[]
 if (root/F('overviews')/(N.file('overview_opinions')+'.md')).exists():
  from opinion_overview import plan as overview_plan
  overview_warnings=[f'{q.relative_to(root).as_posix()}: not up to date; run .system/scripts/opinion_overview.py' for q in overview_plan(root)]
  from navigation import Bank,not_up_to_date as navigation_stale
  bank=Bank(root)  # built once and shared by navigation and overviews
  overview_warnings+=[f'{q}: navigation is not up to date; run .system/scripts/navigation.py {q} --apply' for q in navigation_stale(root,bank,note_list=scope if scoped else None)]
  from browse_overviews import not_up_to_date as overviews_stale
  overview_warnings+=[f'{q}: the overview is not up to date; run .system/scripts/browse_overviews.py' for q in overviews_stale(root,bank)]
 result={'scope':term('scoped') if scoped else term('full'),'scope_reason':scope_reason or ('the notes given or changed' if scoped else 'no scope was asked for'),'notes':len(notes),'ids':len(ids),'wikilinks':linkcount,'files':len(files),'pdf_readings_checked':len(pdf_readings),'text_reference_warnings':text_warnings,'citation_gaps':citation_gaps,'relation_gaps':relation_gaps,'relation_gaps_older':relation_gaps_older,'block_reference_warnings':block_reference_warnings,'premise_link_warnings':premise_link_warnings,'connection_section_warnings':connection_section_warnings,'repeated_field_warnings':repeated_field_warnings,'depth_warnings':dict(sorted(depth_warnings.items())),'queue_warnings':queue_warnings,'overview_warnings':overview_warnings,'project_warnings':project_warnings,'filename_warnings':filename_warnings,'filename_length_warnings':filename_length_warnings,'sender_warnings':sender_warnings,'topic_warnings':topic_warnings,'skill_warnings':skill_warnings(root),'errors':errors}
 return result
def scope_with_reason(root,since_value=None):
 """(affected notes, changed PDFs, why): notes and PDFs are None when the whole bank must be checked."""
 from scope_check import modifications,full_required,referrers,shrunk_entries,SHRUNK
 import vcs
 # Without Git nothing says what changed, and a repository without a commit yet (a bank being set up) has nothing to compare with: check the whole bank.
 if not vcs.repository(root):return None,None,'the bank is not under Git'
 if not since_value and not vcs.has_commit(root):return None,None,'the repository has no commit yet'
 ae=modifications(root,since_value);entries=[];reason='the changes since '+(since_value or 'HEAD')
 if full_required(ae):
  # One governing file can be scoped: the register of shrunk attachments, when only entries were added or changed.
  entries,reason=shrunk_entries(root,ae,since_value)
  if entries is None:return None,None,reason
 scope={root/x for x in ae['changed'] if x.endswith('.md')}|{root/x for x in referrers(root,ae['deleted'])}
 # A changed file that is not a note (material, the reading edition's attachments) is checked through the notes that name it.
 # The files of the register's changed entries count as changed too, so their source notes and the duplicate check follow.
 entry_files=[e['path'] for e in entries]
 other_items=[x for x in ae['changed'] if not x.endswith('.md') and x!=SHRUNK]+entry_files
 if other_items:scope|={root/x for x in referrers(root,other_items)}
 return scope,[root/x for x in sorted({x for x in ae['changed'] if x.lower().endswith('.pdf')}|{x for x in entry_files if x.lower().endswith('.pdf')})],reason
def scope_from_git(root,since_value=None):
 """Affected notes and changed PDFs from Git, or None when the whole bank must be checked."""
 return scope_with_reason(root,since_value)[:2]
if __name__=='__main__':
 ap=argparse.ArgumentParser(description='Without flags: the whole bank. --changed: only notes affected by the changes in the working copy.')
 ap.add_argument('--root',type=Path,default=ROOT);ap.add_argument('--changed',action='store_true',help='only what the changes since HEAD (or --since) can affect')
 ap.add_argument('--since',help='commit the changes are counted from (with --changed)');ap.add_argument('note_list', metavar='note',nargs='*',type=Path,help='check only these notes')
 args=ap.parse_args();root=args.root.resolve();scope=pdfs=reason=None
 if args.note_list:scope={(root/x if not x.is_absolute() else x).resolve() for x in args.note_list};pdfs=[x for x in scope if x.suffix.lower()=='.pdf'];reason='the notes given on the command line'
 elif args.changed:scope,pdfs,reason=scope_with_reason(root,args.since)
 r=validate(root,scope,pdfs,reason);print(json.dumps(r,ensure_ascii=False,indent=2));raise SystemExit(bool(r['errors']))
