"""Shared, deterministic text check. No network and no writing on import."""
from bank_schema import term  # values and keys in the bank's language
from collections import Counter
from difflib import SequenceMatcher
import hashlib
import re
import unicodedata

NORMALIZER_VERSION = '1'
LIGATURES = {'\ufb00':'ff','\ufb01':'fi','\ufb02':'fl','\ufb03':'ffi','\ufb04':'ffl','\ufb05':'st','\ufb06':'st'}
GLYPHS = {'/f_i':'fi','/f_l':'fl','/f_f':'ff','/endash.case':'–','/emdash.case':'—'}
WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*", re.UNICODE)

def digest(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode('utf-8')).hexdigest()

def words(text):
    return WORD.findall(unicodedata.normalize('NFC', text))

def normalize(text, document='', ocr='', join_hyphens=False):
    """Every change is tracked; only documented compound words are joined."""
    changes=[]
    original=text
    def replace(pattern, replacement, rule):
        nonlocal text
        def sub(m):
            after=replacement(m) if callable(replacement) else replacement
            changes.append({'rule':rule,'before':m.group(0),'after':after,'offset':m.start()})
            return after
        text=re.sub(pattern,sub,text)
    # NFC only changes the encoding of the same characters, not the choice of words.
    nfc=unicodedata.normalize('NFC', text)
    if nfc != text:
        changes.append({'rule':'unicode-nfc','before_sha256':digest(text),'after_sha256':digest(nfc)})
        text=nfc
    for before,after in {**LIGATURES,**GLYPHS}.items():
        replace(re.escape(before),after,term('ligature') if before in LIGATURES else term('glyph'))
    # Evidence is formed from whole words, not by removing hyphens beforehand.
    evidence={w.casefold() for w in words(document+'\n'+ocr)}
    unresolved=[]
    if join_hyphens:
        pattern=r'([^\W\d_]+)[\-\u00ad][ \t]*\n[ \t]*([^\W\d_]+)'
        def join(m):
            candidate=m.group(1)+m.group(2)
            if candidate.casefold() in evidence:
                return candidate
            unresolved.append({'kind':'unverified-hyphen','text':m.group(0),'offset':m.start()})
            return m.group(0)
        # Unchanged candidates must not be registered as normalisations.
        def sub(m):
            after=join(m)
            if after!=m.group(0):
                changes.append({'rule':'documented-hyphen','before':m.group(0),'after':after,'offset':m.start()})
            return after
        text=re.sub(pattern,sub,text)
    if '\ufffd' in text:
        unresolved.append({'kind':'replacement-character','count':text.count('\ufffd')})
    remaining=re.findall(r'/[a-zA-Z]+(?:\.[a-zA-Z]+)?',text)
    if remaining:
        unresolved.append({'kind':'possible-glyph-or-path','values':sorted(set(remaining))})
    return text,{'version':NORMALIZER_VERSION,'input_sha256':digest(original),'output_sha256':digest(text),'changes':changes,'unresolved':unresolved}

def compare_text(expected, observed):
    """A difference is a finding, not proof that OCR or the PDF text is correct."""
    a=expected.split();b=observed.split()
    aa=Counter(a);bb=Counter(b)
    return {'expected_words':len(a),'observed_words':len(b),
            'missing_words':list((aa-bb).elements()),'extra_words':list((bb-aa).elements()),
            'sequence_similarity':SequenceMatcher(None,a,b,autojunk=False).ratio(),
            'identical':a==b}

def page_coverage(native, ocr, review=None, source_sha256=None, page=None):
    """Only an approved, hash-bound page check may give full coverage."""
    result={'page':page,'native_sha256':digest(native),'ocr_sha256':digest(ocr) if ocr is not None else None,
            'comparison':compare_text(native,ocr) if ocr is not None else None,
            'status':term('unresolved'),'issues':[]}
    valid=(review and review.get('source_sha256')==source_sha256 and review.get('page')==page
           and review.get('native_sha256')==digest(native)
           and review.get('ocr_sha256')==result['ocr_sha256']
           and review.get('reviewer') and review.get('date')
           and review.get('status') in (term('checked'),term('no-text'))
           and (review.get('status')!=term('no-text') or not (native.strip() or (ocr or '').strip())))
    if valid:
        result['status']=review['status'];result['review']=review
    else:
        result['issues'].append(term('PAGE_NOT_REVIEWED') if not review else term('INVALID_OR_OUTDATED_PAGE_CHECK'))
    if ocr is not None and not result['comparison']['identical'] and not valid:
        result['issues'].append(term('OCR_AND_PDF_DIFFER'))
    return result

def coverage(pages, excerpt=False):
    if excerpt:return term('excerpt')
    return term('full') if pages and all(p['status'] in (term('checked'),term('no-text')) for p in pages) else term('partial')

def quote_match(quote, text):
    """Find verbatim quotes with explicit omissions, without paraphrase/fuzzy matching."""
    def norm(s):
        return ' '.join(unicodedata.normalize('NFC',s).split())
    body=norm(text)
    parts=[norm(p) for p in re.split(r'\[\s*(?:\.\.\.|…)\s*\]|…',quote)]
    parts=[p for p in parts if p]
    if not parts:return {'match':False,'reason':term('empty-quote')}
    cursor=0;locations=[]
    for part in parts:
        pos=body.find(part,cursor)
        if pos<0:return {'match':False,'reason':term('not-found-again'),'missing':part}
        locations.append([pos,pos+len(part)]);cursor=pos+len(part)
    return {'match':True,'reason':term('verbatim-with-omission') if len(parts)>1 else term('verbatim'),'locations':locations}
