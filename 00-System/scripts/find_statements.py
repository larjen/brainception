#!/usr/bin/env python3
"""Broad search for statements that may relate to a given statement (the block find-statements).

`search.py` requires every word to be in the note. Here the search uses concepts instead, where each concept is a
group of alternatives: the core concept, inflections, synonyms, compounds and English terms. The opposite statement
is its own group. A note is a hit when it matches at least as many groups as there are concepts; the opposite
statement counts as a group, so a note with one concept and the opposite is found too.

  python3 00-System/scripts/find_statements.py "price|cost|fee" "quality|value" \
      --opposite "free|cheap|discount" [--exclude "11-Claims/The note itself.md"] [--all-folders]

A word matches as a substring, so »trust« also finds »trusted« and »trustworthy«. Long words also get their inflection
stem when the content language has an inflection pattern in its locale file (`patterns.inflection`), and the subdomains'
search words work as synonyms as in `search.py`.

A stem shorter than five characters is not added by itself: it is usually another word and hits hundreds of
notes. Each one is listed in `stems_left_out` with the word it came from; `--short-stems` adds them all, and a single
one can be written as an alternative. `broad_words` names every search word of three characters or fewer and
every word that hit more than a fifth of the notes searched, with its number of hits: such a word matches inside other
words and decides nothing. Replace it with a longer form, or give it with `--whole-word <word>`, which makes that
word match only as a whole word and not inside others.
A subdomain alone does not match a concept, though; it only gives an extra point. The search covers every domain;
there is deliberately no domain filter. The output is JSON with the scope, each search word's number of hits and a
ready line for the log when nothing was found.
"""
import argparse,json,re,sys
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
NAMES = bank_schema.names()  # folder and value names in the bank's language (bank_schema)
FOLDER_VALUE = NAMES.folder
import search
ROOT=Path(__file__).resolve().parents[2]
# The folders from ingest-source step 5: statements, tensions and the owner's own words.
STATEMENT_FOLDERS=[FOLDER_VALUE('claims'),FOLDER_VALUE('tensions'),FOLDER_VALUE('opinions'),FOLDER_VALUE('first_principles'),FOLDER_VALUE('own_words')]
INFLECTION=NAMES.pattern('inflection')  # the stem and its ending, in the content language; another language's endings give wrong stems
def stem_word(word_):
 """Inflection stem for a long single word, when the content language has a pattern for it; otherwise None."""
 if ' ' in word_ or len(word_)<6:return None
 m=INFLECTION.fullmatch(word_)
 return m['stem'] if m else None
MIN_STEM=5  # a shorter stem is usually another word
SHORT_WORD=3;BROAD_SHARE=0.2  # what broad_words names
def present(w,text_value,whole=()):
 """Is the word in the text: as a substring, or as a whole word when it is given with --whole-word."""
 if w not in whole:return w in text_value
 return re.search(r'(?<!\w)'+re.escape(w)+r'(?!\w)',text_value) is not None
def group(text_value,result_out,short_stems=False):
 """One group: the alternatives separated by |, plus stems, fixed synonyms and subdomains. A stem shorter than
 MIN_STEM is left out and listed, unless short_stems is set."""
 alternatives=[search.norm(x).strip() for x in text_value.split('|') if x.strip()]
 if not alternatives:raise SystemExit(f'Empty concept: {text_value!r}')
 word_,topic_names,source_item,left_out=[],set(),{},[]
 for x in alternatives:
  w,e=search.expand(x,result_out);topic_names|=e
  for i,y in enumerate(w):
   if y not in source_item:word_.append(y);source_item[y]='given' if i==0 else 'synonym'
  s=stem_word(x)
  if not s or s in source_item:continue
  if len(s)<MIN_STEM and not short_stems:left_out.append({'stem':s,'of':x});continue
  word_.append(s);source_item[s]='stem of '+x
 left_out=[u for u in left_out if u['stem'] not in source_item]
 return {'given':alternatives,'words':word_,'origin':source_item,'topics':sorted(topic_names),'stems_left_out':left_out}
def match(g,stem,content_text,tops,whole=()):
 """Points for the group in the note: 5 in the title, 1 in the content, +1 if the note is also in a subdomain whose
 search words matched. A subdomain alone does not match the group: the same topic is no connection."""
 hit=[w for w in g['words'] if present(w,content_text,whole)]
 if not hit:return 0,[]
 topic_names=sorted(set(g['topics'])&set(tops))
 return max(5 if present(w,stem,whole) else 1 for w in hit)+(1 if topic_names else 0),hit+topic_names
def find(concept_list,opposite_concept=None,folder_list=None,exclude=(),at_least_groups=None,limit=40,root=ROOT,rebuild=False,short_stems=False,whole_words=()):
 if not concept_list:raise SystemExit('Give at least one concept.')
 con=search.index(root,rebuild);result_out=search.subdomains(con)
 group_list=[group(b,result_out,short_stems) for b in concept_list]
 if opposite_concept:mg=group(opposite_concept,result_out,short_stems);mg['opposite']=True;group_list.append(mg)
 whole={search.norm(w).strip() for w in whole_words};unknown=sorted(whole-{w for g in group_list for w in g['words']})
 if unknown:raise SystemExit('--whole-word names a word that is not among the search words: '+', '.join(unknown))
 folder_list=folder_list or STATEMENT_FOLDERS;needed=at_least_groups or len(concept_list)
 exclude={str(Path(u)) for u in exclude};tally={w:0 for g in group_list for w in g['words']};out=[];searched=0
 for note_path_value,stem,kind_name,kind,tops,read_depth_level,content_text,owner in con.execute('select path,stem,type,kind,topics,depth,subject_text,owner from notes'):
  owner_ref=bool(owner)
  if note_path_value.split('/')[0] not in folder_list or note_path_value in exclude:continue
  tops=json.loads(tops);stem=search.norm(stem);searched+=1
  for w in tally:
   if present(w,content_text,whole):tally[w]+=1
  hit_value=[];score=0;matched_terms=[]
  for i,g in enumerate(group_list):
   s,h=match(g,stem,content_text,tops,whole)
   if s:hit_value.append(i);score+=s;matched_terms+=h
  if len(hit_value)<needed:continue
  r={'path':note_path_value,'type':kind_name,'kind':kind,'score':score,'groups':[' | '.join(group_list[i]['given']) for i in hit_value],
     'opposite':any(group_list[i].get('opposite') for i in hit_value),'owned_by_owner':owner_ref,'terms':sorted(set(matched_terms)),**json.loads(read_depth_level or '{}')}
  out.append(r)
 out.sort(key=lambda x:(-len(x['groups']),-x['score'],x['path']))
 keyword_list=sorted(w for w in tally)
 scope_text=NAMES.text('find_statements_scope',folders=', '.join(folder_list),concepts='; '.join(' | '.join(g['given']) for g in group_list if not g.get('opposite')))+(NAMES.text('find_statements_scope_opposite',opposite=' | '.join(group_list[-1]['given'])) if opposite_concept else '')
 origin={w:o for g in group_list for w,o in g['origin'].items()}
 broad=[{'word':w,'hits':tally[w],'origin':origin[w],'reason':'three characters or fewer' if len(w)<=SHORT_WORD else 'hits more than a fifth of the notes searched'}
        for w in keyword_list if w not in whole and tally[w] and (len(w)<=SHORT_WORD or tally[w]>BROAD_SHARE*searched)]
 left_out=[u for g in group_list for u in g['stems_left_out']]
 return {'scope':scope_text,'requirement':f'at least {needed} of {len(group_list)} groups','groups':group_list,'keyword_hits':{w:tally[w] for w in keyword_list},
         'searched':searched,'whole_words':sorted(whole),
         'stems_left_out':left_out,'stems_left_out_note':'Stems shorter than five characters were not searched for; --short-stems adds them, or write one as an alternative.' if left_out else None,
         'broad_words':broad,'broad_words_note':'These words match inside other words or almost everywhere; use a longer form or --whole-word <word>.' if broad else None,
         'count':len(out),'results':out[:limit],'shown':min(len(out),limit),
         'no_hits':None if out else NAMES.text('find_statements_no_hits',scope=scope_text)}
if __name__=='__main__':
 ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
 ap.add_argument('concept',nargs='+',help='a concept as alternatives separated by |, e.g. "price|cost|fee"')
 ap.add_argument('--opposite',help='the opposite statement as alternatives separated by |')
 ap.add_argument('--exclude',action='append',default=[],help='path to a note to leave out (e.g. the statement itself)')
 ap.add_argument('--all-folders',action='store_true',help='also search sources, people, topics, conversations and projects')
 ap.add_argument('--min-groups',type=int,help='minimum number of matched groups (default: the number of concepts)')
 ap.add_argument('--short-stems',action='store_true',help='also search for inflection stems shorter than five characters (listed in stems_left_out)')
 ap.add_argument('--whole-word',action='append',default=[],metavar='WORD',help='match this search word only as a whole word, not inside other words; can be repeated')
 ap.add_argument('--limit',type=int,default=40);ap.add_argument('--reindex',action='store_true')
 a=ap.parse_args()
 res=find(a.concept,a.opposite,search.NOTE_FOLDERS if a.all_folders else None,a.exclude,a.min_groups,a.limit,rebuild=a.reindex,short_stems=a.short_stems,whole_words=a.whole_word)
 json.dump(res,sys.stdout,ensure_ascii=False,indent=2);print()
