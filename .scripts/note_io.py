#!/usr/bin/env python3
"""Shared functions for notes: read and write a note, change its front matter, and make a slug and a digest.

A note that is read with `load` or `load_note` and written with `dump` or `note_bytes` keeps every field of its
front matter that was not changed exactly as it stood: only changed fields are written anew, and a list that got
new entries keeps its old entries as they stood. When that cannot be done safely the whole front matter is
dumped as before, and the reason is put in `fallbacks` and written on stderr."""
import explain_errors  # an error is explained in plain words above the traceback
import hashlib, json, re, sys, unicodedata
from pathlib import Path
import yaml

def digest(data): return hashlib.sha256(data).hexdigest()
class Front(dict):
    """Front matter as it was read from a note. It remembers the text it was read from, so a write can leave the
    fields that were not changed byte for byte as they stood. A copy made with dict(...) is an ordinary dict and is
    dumped in full."""
    front_text = None

    @classmethod
    def of(cls, data, text):
        front = cls(data or {})
        front.front_text = text
        return front


for _dumper in (yaml.SafeDumper, getattr(yaml, 'CSafeDumper', None)):
    if _dumper is not None:
        _dumper.add_representer(Front, yaml.representer.SafeRepresenter.represent_dict)

fallbacks = []  # reasons why a note's front matter was dumped in full although it was read from a note


def take_fallbacks():
    """The reasons collected in `fallbacks` since the last call, and an empty list from here on. A tool whose result
    is JSON puts them in the result (`written_in_full`), so a note written in full is seen where the result is read."""
    taken = list(fallbacks)
    del fallbacks[:]
    return taken


def _read(text):
    return yaml.load(text, Loader=getattr(yaml, 'CSafeLoader', yaml.SafeLoader))


def _dump(value):
    return yaml.safe_dump(value, allow_unicode=True, sort_keys=False, width=110)


def same(a, b):
    """Equal in value, type and order, so 1 and True, or two orders of the same keys, are not the same."""
    if isinstance(a, dict) and isinstance(b, dict):
        return list(a) == list(b) and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return type(a) is type(b) and a == b


def _field_lines(lines, old):
    """The lines of each top-level field of a front matter, or (None, reason) when the fields cannot be told apart
    with certainty: every field's lines must parse alone to exactly that field."""
    parts = []
    for line in lines:
        if line and line[0] not in ' \t-#':
            parts.append([line])
        elif parts:
            parts[-1].append(line)
        else:
            return None, 'the front matter does not begin with a field'
    found = {}
    for part in parts:
        try:
            value = _read('\n'.join(part) + '\n')
        except yaml.YAMLError:
            return None, 'a field cannot be read alone: %s' % part[0][:40]
        if not isinstance(value, dict) or len(value) != 1:
            return None, 'a field cannot be told apart from its neighbours: %s' % part[0][:40]
        key = next(iter(value))
        if key in found or key not in old or not same(value[key], old[key]):
            return None, 'a field does not read alone as it reads in the note: %s' % part[0][:40]
        found[key] = part
    if list(found) != list(old):
        return None, 'the fields do not stand in the order they are read in'
    return found, None


def _list_lines(key, part, old, new):
    """A changed list written with its unchanged entries as they stood; None when the entries cannot be told apart."""
    if part[0].rstrip() != '%s:' % key or len(part) < 2:
        return None
    m = re.match(r'( *)- ', part[1])
    if not m:
        return None
    indent = m.group(1)
    entries = []
    for line in part[1:]:
        if line.startswith(indent + '- '):
            entries.append([line])
        elif entries and (not line.strip() or line.startswith(indent + ' ')):
            entries[-1].append(line)
        else:
            return None
    if len(entries) != len(old):
        return None
    for entry, value in zip(entries, old):
        try:
            if not same(_read('\n'.join(entry) + '\n'), [value]):
                return None
        except yaml.YAMLError:
            return None
    out, at = [part[0]], 0
    for value in new:
        hit = next((i for i in range(at, len(old)) if same(old[i], value)), None)
        if hit is None:
            out += [indent + line for line in _dump([value]).rstrip('\n').split('\n')]
        else:
            out += entries[hit]
            at = hit + 1
    return out


def front_matter(data):
    """The front matter text of a note. Data read from a note keeps its unchanged fields as they stood; the result
    always reads back as exactly what a full dump of the data reads back as, otherwise the full dump is used."""
    full = _dump(dict(data))
    original = getattr(data, 'front_text', None)
    if original is None:
        return full

    def whole(reason):
        fallbacks.append(reason)
        print('note_io: the front matter is written in full, not field by field: %s' % reason, file=sys.stderr)
        return full
    try:
        old = _read(original) or {}
    except yaml.YAMLError:
        return whole('the note\'s front matter cannot be read')
    if not isinstance(old, dict):
        return whole('the note\'s front matter is not a mapping')
    lines = original.strip('\n').split('\n')
    found, reason = _field_lines(lines, old)
    if found is None:
        return whole(reason)
    out = []
    for key, value in data.items():
        if key in old and same(old[key], value):
            out += found[key]
            continue
        part = None
        if key in old and isinstance(value, list) and isinstance(old[key], list) and value and old[key]:
            part = _list_lines(key, found[key], old[key], value)
        out += part or _dump({key: value}).rstrip('\n').split('\n')
    text = '\n'.join(out) + '\n' if out else '{}\n'
    try:
        if not same(_read(text) or {}, _read(full) or {}):
            return whole('the field-by-field text does not read back as the data')
    except yaml.YAMLError:
        return whole('the field-by-field text cannot be read back')
    return text


def load(text):
    if text.startswith('---\n'):
        _,fm,body=text.split('---',2)
        return Front.of(yaml.load(fm, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)), fm),body.strip()
    return {},text

def slug(s):
    import bank_schema  # here, not at the top: bank_schema is read by programs that never read a note
    s=bank_schema.letters(s.lower())
    return re.sub('[^a-z0-9]+','-',unicodedata.normalize('NFKD',s).encode('ascii','ignore').decode()).strip('-')[:90]

def dump(meta,body): return ('---\n'+front_matter(meta)+'---\n'+'\n'.join(line.rstrip() for line in body.rstrip().splitlines())+'\n').encode()

def load_note(path):
    """(front matter, body) of a note on disk; the body as it stands. A note without front matter is an error."""
    text = Path(path).read_text(encoding='utf-8')
    if not text.startswith('---\n'):
        raise ValueError('The note has no frontmatter')
    return split_note(text)

def split_note(text):
    """(front matter, body) of a note's text; the front matter remembers its text, so `note_bytes` can keep the
    unchanged fields as they stood."""
    _, front, body = text.split('---', 2)
    return Front.of(yaml.safe_load(front), front), body

def note_bytes(data, body):
    return ('---\n' + front_matter(data) + '---\n' + body.lstrip('\n').rstrip() + '\n').encode('utf-8')

def actor_event(actor, note_id, date, scope, action=None):
    """One ai_history entry from the actor file of write-log. The default action is extraction."""
    import datetime
    import bank_schema
    fields = ['agent', 'model', 'model_version', 'model_id', 'evidence', 'log']
    if any(not isinstance(actor.get(key), str) or not actor[key].strip() for key in fields):
        raise ValueError('Actor details need agent, model, model_version, model_id, evidence and log; use the unknown marker when needed')
    if not re.fullmatch(r'\[\[[^\[\]\n]+\]\]', actor['log']):
        raise ValueError('The actor\'s log must be a wikilink to a conversation log')
    datetime.date.fromisoformat(date)
    return dict(date=date, action=action or bank_schema.term('extraction'), note_id=note_id, **{k: actor[k] for k in fields}, scope=scope)

class Note:
 """A note whose front matter is changed line by line, so the rest stays byte for byte as it was."""
 def __init__(self,path,date=None):
  self.path=path;self.date=date;text=path.read_text(encoding='utf-8');end=text.find('\n---',3)
  self.lines=text[4:end].split('\n');self.rest=text[end:];self.meta=yaml.safe_load(text[3:end]) or {};self.events=[]
 def find(self,key):
  for i,l in enumerate(self.lines):
   if l==key+':' or l.startswith(key+': '):return i
  return None
 def span(self,key):
  i=self.find(key)
  if i is None:return None,None
  j=i+1
  while j<len(self.lines) and (self.lines[j].startswith('- ') or self.lines[j].startswith('  ')):j+=1
  return i,j
 def items(self,key):
  i,j=self.span(key);return [] if i is None else self.lines[i+1:j]
 def set_items(self,key,items):
  i,j=self.span(key)
  if i is None:
   if items:self.lines+=[key+':']+items
  elif items:self.lines[i:j]=[key+':']+items
  else:del self.lines[i:j]
 def set_scalar(self,key,value):
  i,j=self.span(key);line=None if value is None else f'{key}: {value}'
  if i is None:
   if line:self.lines.append(line)
  elif line:self.lines[i:j]=[line]
  else:del self.lines[i:j]
 def write(self):
  if self.events:
   text=yaml.safe_dump(self.events,allow_unicode=True,default_flow_style=False,width=1000,sort_keys=False).rstrip().split('\n')
   i,j=self.span('ai_history')
   if i is None:self.lines+=['ai_history:']+text
   elif self.lines[i]=='ai_history:':self.lines[j:j]=text
   else:self.lines[i:j]=['ai_history:']+text
  self.set_scalar('updated',f"'{self.date}'")
  self.path.write_text('---\n'+'\n'.join(self.lines)+self.rest,encoding='utf-8')
