---
id: system-ontology
type: system
origin: agent
method: generated
created: '2026-12-13'
updated: '2026-12-13'
---
# Ontology

The basic principle: **one note is one object, folders give the main branch or type, links give relations.**

Folder names and field values below are the names in this bank's schema locale; see "Bank settings and schema language". Changes to the sections are recorded, with the owner's words and the change log, in [[System decisions]].

## The object tree

The bank is a collection of objects with ontological connections. The objects are organised finely in a tree. Every object has exactly one object type, and when in doubt it is unresolved until assessed. The object type says what the object is, not whether it is true.
Why: a fixed type per object lets the agent find, compare and check notes without guessing what they are.

### The four layers

The ontology describes the world and the objects in it well enough that meaning can be drawn from what is said. As an overview, the types are divided into four layers and a group of concepts for ordering. The layers are a description, not new types: no note gets a layer field, and no type is changed by them.

| Layer | Types |
| --- | --- |
| Who and what | `person`, `organization`, `product` |
| What is said | `source`, `claim`, `first_principle`, `opinion`, `recommendation` |
| What has been lived | `position`, `deliverable`, `project`, `result`, `competence`, `education`, `certification`, `record`, `own_words`, `conversation` (journal) |
| The meaning | argument relations, bridges, `tension` |
| Concepts for ordering | `topic`, `career_term` |

Tensions belong to *the meaning*: they are not objects in the world but the bank's assessment that statements collide. Career terms (`career_term`) are concepts for ordering like topics, but live in `40-Career/Terms/`, not among the topics, with one subfolder per kind (`Roles`, `Seniority-levels`, `Employment-bases`, `Industries`, `Deliverable-types`, `Impact-areas`, `Competence-areas`, `Degrees`), so the folder shows that the eight kinds are different things; the competence areas point to subdomains with `topics`.
Why: one folder with eight kinds of terms would be too broad to give an overview.

A result belongs to *what has been lived*, even though it says something about the world: it is written by the agent from the owner's account of the effect of their own work, and approved by the owner. The field `evidence` says how the effect is known (`measured`, `estimated`, `witnessed`, `stated`) and replaces `confidence`, which exists only on statements from sources.

## How the ontology grows

1. **Few main branches, fine-grained object types.** The main branches are stable. `type` is the overall form, and `kind` is the object type.
2. **A new `type` only for new fields, statuses or relations.** Otherwise a new object type is a `kind`.
3. **An object type requires notes or a concrete need.** Empty object types are not created in advance. If the owner's own statements do not fit the classification, the classification is extended.
4. **The agent proposes, the owner approves.** A change is recorded here, with a line in the change log in [[System decisions]] and a new template.
5. **Keys in English, names in the schema locale.** Type keys, schema keys and every data key (in front matter, page data, registers and script results) are stable machine words in English, the same in every bank. Folder names, kinds and status values are the names in the bank's schema locale; titles and note text follow the content language.
6. **Domains grow the same way.** A new domain is proposed by the agent and approved by the owner in `00-Settings/Domains.md`.
7. **Validated.** A script checks front matter against the type registry.

## Basic types

### Actors

| Object type | `type` | `kind` | Folder |
| --- | --- | --- | --- |
| Person | `person` | none, `owner` for the owner | `13-People` |
| Company | `organization` | `company` | `14-Organizations` |
| Media | `organization` | `media` | `14-Organizations` |
| State/public institution | `organization` | `public` | `14-Organizations` |
| Research and education | `organization` | `research` | `14-Organizations` |
| Association/party | `organization` | `association` | `14-Organizations` |
| Unknown kind | `organization` | `unknown` | `14-Organizations` |

Author, sender, quoted person and mentioned person are different roles that can point to the same person note. The main activity decides the organisation's object type. A consulting firm is a company, its research institute is research, and its magazine is a medium. Each of them is its own object.

Organisations get `kind` by main activity: `company` by default, `research` for universities and schools, `association` for associations and clubs, `public` for authorities and `unknown` when in doubt. The agent proposes the kind. An organisation can point to its industry with `in_industry`; whether it was employer, customer, place of study or issuer follows from the edge that points to it, not from the organisation itself.

`identity: incomplete` marks a person or organisation whose name does not identify them unambiguously.

### Sources

`source` with `kind`: `article`, `newspaper-clipping`, `book`, `thesis`, `study`, `report`, `guide`, `video`, `podcast`, `linkedin-post`, `x-post` and the career sources `certificate`, `letter`, `agreement`, `screenshot`, `document`. Folder: `10-Sources`.

**Basic rule on senders:** every source has at least one sender in `authors` or `publisher`. If it is missing, the owner approves a sender or rejects the source, and no claims, first principles, opinions or advice are extracted from a source without a sender.
Why: a statement nobody can be held to cannot be weighed, so it should not enter the bank.

The format decides, not the content. A study mentioned in a newspaper article is an article. `newspaper-clipping` is an article from a newspaper's printed page or e-paper, saved as a page or spread; a newspaper article from a website is `article`. `published` is `YYYY-MM-DD`, `YYYY-MM` or `YYYY` according to what the source states, otherwise `unknown`. The publisher of a journal article is the journal; the publishing house is mentioned as text. An organisation listed as author becomes `publisher` with the role explained, never a personal author. A `source` always has a link to the original (`url`) or a full reference and publication date (`published`) when known.

**Career sources.** The attachments from the owner's working life are sources, because the source is the proof and the original: a course or exam certificate (`certificate`), a letter of recommendation or a reference (`letter`), a contract or role description (`agreement`), a screenshot of e.g. a LinkedIn recommendation (`screenshot`) and other documents such as a presentation, a company register extract or an invoice (`document`). A test report is still a `report`. Rules:

- **No extraction.** Career sources are kept out of `extract-statements`, `source-coverage`, `source-check` and the nightly maintenance. This also applies to a source with kind `report` or `linkedin-post` when it is only evidence for a career note.
- **Not marked by themselves:** a career source gets `confidential: true` only when one of the reasons under the field `confidential` applies, like every other note. A recommendation or a reference names its author (`person`); a contract or a role description is given in confidence (`given-in-confidence`); a certificate or a diploma is the owner's own and is not marked.
- **One place:** `10-Sources` with a source folder like all other sources. The source overview shows them separately.

### Statements

| What the statement does | Object type | `type` | `kind` | Folder |
| --- | --- | --- | --- | --- |
| Describes | Claim | `claim` | `assertion` | `11-Claims` |
| Describes | Finding | `claim` | `finding` | `11-Claims` |
| Describes | Prediction | `claim` | `prediction` | `11-Claims` |
| Explains | First principle | `first_principle` | none | `16-First-principles` |
| Evaluates | Opinion | `opinion` | `opinion` | `15-Opinions` |
| Evaluates | Advice | `opinion` | `advice` | `15-Opinions` |

Classify by content, not by words such as "I think". Ask the questions in order; the first yes decides:

1. Does it say what one should do, or what is good, bad, right or wrong? If it can be written as "if you want X, do Y", where Y is a specific action: advice. Otherwise: opinion.
2. Can it only be settled by something that has not happened yet: prediction. A concrete calculation of the future counts, also when it rests on data.
3. Can it stand without names, dates and numbers, and does it explain why something happens across cases: first principle. Axioms and first principles are first principles.
4. Does it come from a specific, identifiable study with method or data: finding.
5. The rest is a claim: a concrete statement about how something is or was. A claim may be uncertain or wrong.

"X requires Y" is a first principle when the text explains what happens without Y. Otherwise it is advice or an opinion. A definition is a first principle if it explains why something happens, otherwise a claim.

**The owner's statements follow the same rules as everyone else's.** They have the owner's person note in `by` and `endorsement` for the owner's endorsement. The endorsement shows that the owner stands behind the statement but does not decide the object type.
Why: the owner is a person in the bank; a separate set of types for the owner would split what belongs together.

An opinion has at least one sender in `by`. A note can have several senders when they really say the same thing, e.g. co-authors. If there is a real difference in standpoint, scope or reasoning, the note is split.

### Tensions

`tension` in `12-Tensions`. `kind`: `dilemma` (both sides can be right but cannot be fully met at the same time), `disagreement` (at least one side is an opinion or advice) and `contradiction` (two descriptive statements cannot both be true). Without a real conflict the tension is rejected. `rejected` is a status, not an object type.

### Things and topics

| Object type | `type` | Folder |
| --- | --- | --- |
| Product | `product` | `17-Products` |
| Topic | `topic`, `kind`: `domain`, `subdomain`, `topic`, `subtopic` | `20-Topics` |

A product is a named thing one can use, buy, install or own. LinkedIn and X are companies, unless the note is about the platform itself.

Each domain has one `topic` note with `kind: domain`, which works as an overview page (MOC). The topics follow [[Theme structure]], and the bank's own domains and subdomains are listed in [[Domains]]: domains (themes, and the owner's own working life with the key `career`, which has no subdomains) and subdomains (`kind: subdomain`) with `parent` to the domain and `keywords` in the content language and English. Subject notes have 1–3 subdomains in `topics`, the most important first, and `domains` follows from them. New subdomains are proposed by the agent and approved by the owner.

### Your own

| Object type | `type` | `kind` | Status | Folder |
| --- | --- | --- | --- | --- |
| Own words | `own_words` | none | – | `30-Own-words` |
| Reflection | `own_words` | `reflection` | – | `30-Own-words` |
| Conversation | `conversation` | none | – | `34-Conversations`; about a project: the project folder |
| Sparring | `conversation` | `dialogue` | – | the project folder `36-Projects/<Title>/`; without a project `34-Conversations` |
| Journal | `conversation` | `journal` | – | `34-Conversations/Journal` |
| Piece | `piece` | `medium`, `linkedin` | `idea`, `draft`, `ready`, `published` | drafts (`idea`, `draft`) in the project folder; finished (`ready`, `published`) in `33-Writing` |
| Idea | `idea` | none | `seed`, `developing`, `abandoned`, `used` | `32-Ideas` |
| Project | `project` | `text`, `dialogue`, `bank`, `experiment` | `active`, `paused`, `completed`, `abandoned` | `36-Projects/<Title>/`, one folder per project |
| Profile | `profile` | for example preferences or routines | – | `35-Profile` |

Own words are verbatim and must not be rewritten. A reflection is the owner's exploring thought or doubt without an endorsed standpoint and does not automatically become an opinion.

A project has the fields `goal` (what is done), `next_step` (the next concrete action) and `paused_at` (where the work stopped when it is paused), so the agent can resume it without guessing. The agent keeps status and next step up to date from the conversations; the owner should not have to maintain projects.

### Projects and system work

All work with a goal, a next step and an end is a project: a piece of writing, a sparring topic or a dilemma, an improvement of the bank, a bounded trial. The test question is *Can it be finished?* If it can, it is a project in `36-Projects/<Title>/`; if it cannot, because it applies as long as the bank exists, it is a system note: the rules and the type registry in `.system/`, which holds the program, and the bank's own pages, status pages and registers in `00-Settings/`. Plans for the bank's development are therefore projects, not system pages.
Why: work that can end gets one folder, so drafts and logs do not spread, and finished work can be archived in one move.

| `kind` | What | Outcome when the project is closed |
| --- | --- | --- |
| `text` | An article or a post | A piece in `33-Writing/` |
| `dialogue` | A topic or dilemma the owner thinks through with the bank, including interview rounds | Opinions, own words and a log |
| `bank` | An improvement of the bank: rules, skills and scripts | Changes in `.system/`, `.claude/skills/` and `.system/scripts/` |
| `experiment` | A bounded trial | A report or a decision |

Ingesting a queue is not a project: it has no goal beyond the sources being in, and the bank has the queue `01-Inbox/Queue/` for that. A project can point to queue entries it is waiting for. If the files must first be fetched from elsewhere and ingested in batches with their own log, the work is a project that points to the queue.

**The project folder is the exception to the rule that the folder gives the type**, in the same way as the source folders: `36-Projects/<Title>/` holds the project note `<Title>.md` (`project`), drafts (`piece` with status `idea` or `draft`) and conversation logs (`conversation`, sparring with `kind: dialogue`), all with `part_of` to the project. Inside the folder, `type` gives the type; the validator allows only those three types there and requires exactly one project note with the folder's name. The exception is narrow, so the project folders do not become a new inbox. The folder is a workshop: when the project is closed, the outcome is already in the bank as a piece, opinions or changed rules, and the folder is archived in `99-Archive/Projects/<Title>/` and then deleted at the monthly clean-up. The form, the two homes of logs and the closing are in [[Project folders]]; the workflow is in [[Workflows]] under "Projects".

### Has done

The career branch describes the owner's working life: the positions the owner has held, and what the owner has built, achieved, been able to do and learned. They all live in `40-Career/` with one subfolder per type. The branch is written with the role "the owner", so it can be shared.

| Object type | `type` | `kind` | Folder |
| --- | --- | --- | --- |
| Position | `position` | – | `40-Career/Positions` |
| Deliverable | `deliverable` | – | `40-Career/Deliverables` |
| Result | `result` | – | `40-Career/Results` |
| Competence | `competence` | – | `40-Career/Competences` |
| Education | `education` | – | `40-Career/Education` |
| Certification | `certification` | – | `40-Career/Certifications` |
| Recommendation | `recommendation` | – | `40-Career/Recommendations` |
| Record | `record` | `terms`, `test` | `40-Career/Records` |
| Career term | `career_term` | `role`, `seniority`, `employment-basis`, `industry`, `deliverable-type`, `impact-area`, `competence-area`, `degree` | `40-Career/Terms/<kind>`: `Roles`, `Seniority-levels`, `Employment-bases`, `Industries`, `Deliverable-types`, `Impact-areas`, `Competence-areas`, `Degrees` |

Test questions; the first yes decides:

| Object type | Test question | Not this |
| --- | --- | --- |
| Position | Is it one period of work, at one organisation or on one's own initiative? | A function that recurs across several jobs (a role) |
| Deliverable | Is it a thing the owner built or delivered, which exists when the work is done? | What the thing changed (a result), an ongoing task (the position's body text) or a thing others made that the owner uses (a product). A handbook the owner wrote is a deliverable; a handbook others wrote and the owner uses is a product. |
| Result | Can one point to what is different afterwards? | A thing that was built (a deliverable), or an ongoing task (the position's body text) |
| Competence | Is it an ability or a tool that work or studies can demonstrate? | A broad competence area (a career term) or a course (an education or certification) |
| Education | Is it a course of study with a start and an end, at an institution? | A certificate issued on one day (a certification) |
| Certification | Is it a course or certificate issued on one date? | A longer course of study (an education) or the certificate itself (a source) |
| Recommendation | Is it another person's verbatim assessment of the owner's work in a position? | The owner's own assessment (a result or a reflection) or the letter itself (a source) |
| Record | Is it a fact about the owner's working life, kept for documentation, such as a contract, salary, role description or test result? | A reflection or an opinion, or the contract itself (a source with kind `agreement`) |
| Career term | Is it a fixed term that several notes can point to in order to be grouped? | A specific position or deliverable |

Fields beyond the shared ones:

| `type` | Fields |
| --- | --- |
| `position` | `date_start`, `date_end`, `active_periods`, `time_share` |
| `deliverable` | `date_start`, `date_end`, `active_periods`. No status: a deliverable exists or does not. |
| `result` | `metric`, `value`, `unit`, `baseline`, `evidence` (`measured`, `estimated`, `witnessed`, `stated`), `date_start`, `date_end` |
| `competence` | – |
| `education` | `date_start`, `date_end` |
| `certification` | `at_date`, `valid_until` |
| `recommendation` | `quote` (verbatim, must never be changed), `author_role`, `at_date` |
| `record` | `at_date`, `date_start`, `date_end` |
| `career_term` | `rank` (only `seniority`), `topics` (only `competence-area`, 1–3 subdomains) |

Neither position nor deliverable has a status; an empty `date_end` means ongoing. Positions and deliverables get 1–3 subdomains in `topics`; competences get no topics and reach them through the competence area (`in_competence_area`). Career terms and competences get the content-language word in `aliases` where it exists.

All career notes have `career` as the first domain: the domain `career` is the owner's own working life and not a theme, and it is shared only with the career sources and the owner's reflections on their working life; the topics' domains come after. The theme of working life, job seeking, LinkedIn, learning, career change and working conditions belongs in another domain; the validator rejects `career` on statements, theme sources and subdomains. The breadcrumb is therefore fixed, `Start › Career ›` [[Career overview]], and the topics are in the note's section `Topics`. [[Career overview]] is a generated overview and lives in `02-Overviews/` with the other overviews, so the graph hides it with the folder; `40-Career/` holds only the career types. In the graph, the career branch and the career sources have their own colour ([[Source folders]]).
Why: the owner's own working life is not a theme among others, and mixing it with articles about working life would blur both.

The names: the position is called `position`, because that is the word for a job position, and the id prefix `position-` only means positions; a standpoint is an `opinion`. The competence is called `competence` and not `skill`, so it is not confused with the bank's skills in `.claude/skills/`. A deliverable is not a project: a project is the owner's ongoing undertaking with a goal and a next step, a deliverable is a thing that exists when the work is done. A deliverable is not a product either: a product is a thing others made that the owner uses; what the owner built is a deliverable.

Career notes the agent writes from the owner's material have `origin: agent`, `method: generated` and `approval_reference` to the owner's decision. The text keeps its original language, with `locale` when that differs from the content language; nothing is translated.

### Text notes

`source_text` in the source's `Reading-edition.md` is a traceable derivation of the original: a machine extraction or, for PDF, a text-faithful reconstruction with preserved raw layers and page check. It is technical material outside the object tree like `system`: neither a new source nor an opinion. No paraphrase or linguistic improvement. `coverage` is `full`, `partial` or `excerpt`; for a PDF it is decided by the current hash-bound check of all pages. The original in the source's `Source-material/` always decides. The reading edition must be readable by people without visible technical section ids or check and history blocks. Traceability is kept separately; publishing, citation matching and the validator support the separation together. Technical properties are kept in front matter and external registers; the text export is without metadata. Current reading requirements and the present technical contract: [[PDF source text]].

A rule the owner follows is advice or an opinion with the owner as sender.

### System

`system` (rules and navigation), `template` (templates, exempt from validation), `inbox` (unprocessed material).

## Fields on statements

| Field | `claim` | `first_principle` | `opinion` |
| --- | --- | --- | --- |
| `status`: `unresolved`, `assessed` | required | required | required |
| `by` | optional | optional | required |
| `sources` | required | required | required |
| `source_check` | required | required | required |
| `check_depth` | required for sources | required for sources | required for sources |
| `confidence` | required | required | does not exist |

The owner's own statements rest on `approval_reference` and possibly `quotes` and need no `sources`, so a conversation log is not passed off as an external source.

`endorsement` is the owner's endorsement: `provisional`, `confirmed` or `changed`. The field is used only on statements with the owner as sender and requires `approval_reference` and the section `## Counterpoint`. `approval_reference` is a text with a wikilink to the conversation and a place in it.

## Relations

Every relation is recorded on the note on the left. The opposite direction comes from Obsidian's backlinks; double lists are not maintained. Connections are defined between main branches, so they do not grow with the number of object types. The registry is decided by the owner; `.system/types.json` is the machine-readable version, and the skill `link-notes` is the only workflow for choosing and writing a connection.

### 1. Arguments – between statements

Choose the first relation whose test question can be answered yes.

| Relation | Field | From → to | Test question |
| --- | --- | --- | --- |
| contradicts | `contradicts` | `claim`, `first_principle` → `claim`, `first_principle` | Can A and B not both be true? |
| challenges | `challenges` | statement → `opinion` | Does A speak against what B thinks or recommends, without making it logically impossible? |
| supports | `supports` | `claim`, `first_principle` → `claim`, `first_principle` | Does A make it more likely that B is true? |
| based on | `based_on` | statement → statement | Does A's argument rest on B as a premise? |
| explains | `explains` | statement → statement | Is A the mechanism behind what B describes? |
| example of | `example_of` | statement → statement | Is A a concrete case of B? |
| refines | `refines` | statement → statement | Does A make clear when, where or for whom B applies? |
| leads to | `leads_to` | statement → statement | Does the source or sender say that A causes B? |
| answers | `answers` | statement → `tension` | Does A take a stand on the tension B? |
| supersedes | `supersedes` | statement with `endorsement` → statement of the same type | Does A replace an earlier version of B? |
| related | `related` | all → all | Last resort: they belong together, but no other relation fits |

A finding cannot contradict an "ought". It can challenge it, so the connection to an opinion is `challenges`, not `contradicts`. A difference in values is not an empirical contradiction. Similarity between notes and a shared topic is not a connection; a real dilemma or a possible contradiction becomes a tension with `between`.

### 2. Bridges – between the owner's life and statements

| Relation | Field | From → to | Test question |
| --- | --- | --- | --- |
| experience behind | `experience_for` | `project`, `piece`, journal entry (`conversation`), `own_words` → statement | Is A an experience or a piece of work that B builds on or is shaped by? |
| practised in | `practiced_in` | `opinion`, `first_principle` → `project` | Is A put into action in B? |
| at odds with | `at_odds_with` | `project`, journal entry, `own_words` → statement | Does the owner do something in A that goes against B? |

The bridges are the owner's life and always require the owner's yes (see below). The career branch's fixed connections are in the structure family (below). **No bridge goes to or from the career types** (`position`, `deliverable`, `result`, `competence`, `education`, `certification`, `recommendation`, `record`, `career_term`); the validator rejects them. `project` keeps its bridges, and that is why deliverables are not projects.

### 3. Structure – fixed connections without assessment

| Field | From → to |
| --- | --- |
| `topics` | all subject notes → `topic` |
| `parent` | `topic` → `topic` |
| `sources` | `claim`, `first_principle`, `opinion`, `tension`, `own_words`, the career types and `career_term` (kind `degree`: the proof of the degree) → `source` |
| `by` | `claim`, `first_principle`, `opinion`, `own_words` → `person`, `organization` |
| `authors` | `source` → `person` |
| `publisher` | `source` → `organization` |
| `maker` | `product` → `organization` |
| `between` | `tension` → `claim`, `first_principle`, `opinion` |
| `develops` | `idea`, `piece` → `tension`, `idea`, `claim`, `first_principle`, `opinion` |
| `quotes` | `piece`, `claim`, `first_principle`, `opinion` → `own_words` |
| `part_of` | `idea`, `piece`, `conversation` → `project` |
| `mentions` | all → `person`, `organization`, `product`, `position`, `deliverable`, `result`, `competence`, `education`, `certification`, `recommendation`, `record`, `career_term` |
| `affiliated_with` | `person` → `organization` |

The career branch's connections are also structure: fixed connections without assessment that do not require a reasoning line.

| Field | From → to | Meaning |
| --- | --- | --- |
| `held_by` | `position`, `deliverable`, `education`, `certification` → `person` (the owner) | The owner edge: the owner held the position, built the deliverable, took the education, got the certification |
| `at_organization` | `position` → `organization` | The position was at the organisation |
| `delivered_in` | `deliverable` → `position` | The deliverable was built in the position |
| `delivered_for` | `deliverable` → `organization` | The deliverable was built for the customer |
| `achieved_in` | `result` → `position` | The result was achieved in the position |
| `outcome_of` | `result` → `deliverable` | The result came from the deliverable |
| `demonstrated_in` | `competence` → `result`, `deliverable` | The competence was shown in the work |
| `acquired_in` | `competence` → `education`, `certification` | The competence was learned, not necessarily practised |
| `studied_at` | `education` → `organization` | The education was taken at the institution |
| `issued_by` | `certification` → `organization` | The certification was issued by the organisation |
| `about_position` | `recommendation` → `position` | The recommendation is about the position |
| `holds_role` | `position` → `career_term` (`role`) | The position's function |
| `at_seniority` | `position` → `career_term` (`seniority`) | The position's level |
| `employment_basis` | `position` → `career_term` (`employment-basis`) | How the position was agreed |
| `in_industry` | `organization` → `career_term` (`industry`) | The organisation's industry |
| `of_deliverable_type` | `deliverable` → `career_term` (`deliverable-type`) | What kind of thing the deliverable is |
| `in_impact_area` | `result` → `career_term` (`impact-area`) | Where the result made a difference |
| `in_competence_area` | `competence` → `career_term` (`competence-area`) | The competence's area |
| `awarded_degree` | `education` → `career_term` (`degree`) | The degree the education gave |

Shared fields are also used in the career branch: `by` can also go from `recommendation` (the recommender) and `own_words` to `person`; `sources` can go from `position`, `deliverable`, `result`, `education`, `certification`, `recommendation`, `record` and `organization` to `source` (the attachment as proof); `authors` goes from `source` to `person`, e.g. the author of a letter of recommendation.

**The owner is reached through the position.** There is one owner edge, `held_by`. A result reaches the owner through `achieved_in` → position → `held_by`; a record and a recommendation through the position or `by`. There is no other owner edge, and connections do not grow with the number of object types.

**Edge descriptions.** Boilerplate descriptions per edge are left out. A description that says more than the boilerplate is written as a line under the note's `## Connections`: `- <relation> <wikilink to the target>: <the description>`. This always applies to `demonstrated_in`, `acquired_in` and `outcome_of`, and otherwise when the description says what a role involved.

### A reason for every connection

Every argument and bridge connection gets one line under the note's `## Connections`: `- <relation> <wikilink to the target>: <why, preferably with the place in the source>`. The validator requires the line for some relations (`explains`, `example_of`, `refines`, `leads_to` and the bridges); for the others, missing lines are shown as `relation_gaps`.
Why: a connection without a reason cannot be checked or challenged later.

### The owner's notes: the agent proposes

An argument or bridge connection where one end is the owner's own or endorsed note (`origin: own` or `endorsement`) is not written directly. The agent writes it as a proposal in the section `## Proposed connections` on the agent's note – or, when there is no agent's note, in the log – with relation, target and reason. It only counts once the owner has said yes; then it is moved to metadata and `## Connections`. The owner's notes are still only changed under `## Counterpoint`.
Why: what the owner's view is connected to says something about the owner, so the owner decides it.

### New relations

If no relation fits, `related` is used with a reason. If the agent thinks the connection is a type the registry lacks, it writes »missing: <proposed name>« in the reason and adds the example to [[Relation proposals]]. When the same missing type has been seen at least three times independently, the agent puts a proposal to the owner with name, meaning, test question, allowed types and examples. Only the owner extends the registry. After a yes, the relation is added here and in `types.json`, and the marked `related` edges get the new type.

Relations are written as YAML lists of quoted wikilinks:

```yaml
topics:
  - "[[<Subdomain>]]"
sources:
  - "[[<Source title>]]"
```

A relation is only a link, never an object with its own fields. A description that explains *why* two notes belong together goes in the body text under `## Connections`.

## Shared metadata

```yaml
id: claim-trust-is-built-through-action   # stable, never changes
type: claim
kind: assertion
domains: [<domain>]
origin: agent                            # own | agent | unknown
method: extracted                         # extracted | generated | unknown
source_check: unchecked
confidence: unassessed
created: YYYY-MM-DD
updated: YYYY-MM-DD
```

| Field | Required | Meaning |
| --- | --- | --- |
| `id` | yes | Stable id: `<type>-<short-name>`. Never changes on moving, renaming or change of type, so the prefix may differ from the type. |
| `type` | yes | Basic type from the registry. |
| `kind` | when the type has kinds | Subtype. |
| `domains` | subject notes | One or more domains from the domain list. People, organisations and products have no domains, because they do not belong to a theme. |
| `origin` | yes | The owner (`own`), AI (`agent`) or `unknown`. Approval does not change authorship. |
| `status` | when the type has a status | Values from the type's status list. |
| `created`, `updated` | yes | `YYYY-MM-DD`. |
| `method` | AI content | `extracted`, `generated` or `unknown`; independent of which agent did the work. |
| `confidential` | no | `true` or absent. The whole bank is confidential: nothing leaves it without the owner. `confidential: true` says more: also in a piece the owner publishes, the note may only be used as the lesson in the owner's own words, with no name, no quote and nothing that identifies the person or the case. No type gets the mark by itself. The obvious cases are marked when the note is created (a label on the file, an agreement of confidentiality, a private person named); the rest is judged when a piece is written. A reading edition carries its source's mark and reasons. Why: the mark says what may happen to the material on its way out, not where it came from. |
| `confidential_reasons` | with `confidential: true` | One or more of: `person` (names a person who has not consented; that person's consent lifts it, and a recommendation its author has published is still marked), `given-in-confidence` (a label on the file, an agreement of confidentiality, or said to stay in the room), `third-party` (about a customer or a partner of a company, or someone else's concept), `harm` (could hurt a company or someone in it: figures, strategy, a failure, a dismissal), `private` (only about the owner, such as a test result; the owner lifts it). A company the owner has worked for may be named with the fact stated when none of the reasons applies. Age frees nothing. Only the owner removes a mark or a reason. Why: the reason says who can lift the mark, so a note with two kinds of material keeps the mark when one of them is cleared. |
| `confidential_review` | a `piece` that is `ready` or `published` and draws on a marked note | The owner's yes after having seen the list from `confidential_check.py`: a text with a wikilink to the conversation, like `approval_reference`. The validator requires it. |
| `aliases` | no | Alternative names, including earlier names, so old links can be found again. Career terms and competences get the content-language word where it exists (e.g. a Danish word for Teacher or Accounting in a Danish bank), so look-ups in the content language hit; names of tools, products and standards get no alias. The title is kept. |
| `locale` | no | The note's language as a short language code (`da`, `en` …). One language per note; without the field the note is in the content language. Text from a source keeps its original language, and nothing is translated. |

An empty list means no recorded relations, not documented absence; `unknown` must never be changed to a guess; tags are used only for workflow (`work/to-clarify`, `work/source-missing`, `work/follow-up`), not as topic classification.

## The owner edge and the owner as a role

The career branch describes the owner's working life, not a specific person's, so it can be shared:

1. **The owner edge `held_by` points to the owner's person note**, the note that `owner` in `00-Settings/bank.json` points to. Programs and skills find the owner through `owner`, never through a name or a fixed id. The validator requires `held_by` to point to the owner's note.
2. **Everything shareable is written with "the owner":** types, fields, test questions, templates, skills and scripts (Agent instructions point 13). Views are called "My positions", "My competences" and "My results" in the content language.
3. **The terms are content.** The type `career_term` is shareable, but the owner's roles, levels and industries are not exported.
4. **The programs do not know the owner.** Owner and language are read from `bank.json`, schema and domain from `types.json`, and local paths from `.local/`. The extraction program that derives the career history knows only `owner`.
5. **The content keeps the names.** Quotes, recommendations and interviews stand verbatim.

## Bank settings and schema language

Each bank has its own settings in `00-Settings/bank.json`: `owner` (the owner's person note), `content_language` (the language for content and conversation), `schema_locale` (the language for folder names, field values and template headings) and optionally `remote` (the bank's Git repo). The file belongs to the bank and is never exported. The shared schema is in `types.json`.

Folder names, field values and template headings have fixed English keys with names per language in `.system/schema/<language>.json` (today `da` and `en`). Programs and skills look the names up by key through `.system/scripts/bank_schema.py`, e.g. `folder('sources')`, `value('endorsement', 'provisional')` and `heading('counterpoint')`, instead of writing a name in one language. Without `schema_locale`, the schema follows the content language when there is a locale file for it, and otherwise English. The value lists in `types.json` (statuses, kinds, optional kinds, endorsement, depths and `values` with `origin`, `method`, `source_check` and `confidence`) are fixed English keys, e.g. `provisional` and `confirmed-by-agent`, and the notes carry the name from the bank's locale file. Programs read the allowed values through `bank_schema.types()`, never directly from `types.json`, and the agent looks them up with `python3 .system/scripts/bank_schema.py --types` instead of writing a key in a note. The validator requires all locale files to have the same keys, and the locale file to give a name to every key in `types.json`. The marker for unknown has the key `unknown` (`values.marker`).

Display words on generated pages (navigation and overviews), e.g. »confirmed by agent«, »Assertion« and the relation words under `## Connections`, are under `labels` in the locale files and follow the bank's content language (`content_language`), not the schema language. The programs fetch them with `labels(<group>)`. The sentences on the generated pages are under `texts` in the locale files.

Data keys are written in English in the scripts, and a key is never looked up by language. Technical values, command choices and file paths, e.g. a page review's status, a material's kind or the folder for local environments, are under `terms` in the locale files. Scripts look them up with `term(<English word>)`, so an existing bank keeps its words and a new bank gets its own language. An export or a setup translates them in system text, and in scripts' docstrings and comments, never in the code. Words that are the same in every bank, e.g. a name that must not change, are written in double backticks or in a code block marked `fixed` and are never translated. Set phrases that agents write or look for in notes, e.g. »To the owner«, are under `headings` and `phrases` in the locale files and are translated in code spans, code blocks and »…«. `test_system_text.py` checks it.

Why: the system must be shareable with others who write in other languages. The keys keep programs and skills the same across banks, while each bank keeps folders and values in its own language.

## The owner's statements over time

When the owner approves a changed statement, a new note is created with `supersedes` to the earlier one. The old wording is kept and gets `endorsement: changed`; the new one gets a date and a short reason under `## What changed`. Backlinks show the way from the old to the new. By default the agent uses the current approved statement and includes the history when explaining the development. `provisional` means a provisional statement the owner has endorsed, not a proposal from the agent. Other people's statements document what they said at a given time; their present agreement may be unknown.

## Source check on statements

- `source_check`: `unchecked | checked | deviation | unavailable` describes the check of the rendering against the original.
- `confidence`: `unassessed | low | moderate | high` describes the strength of the evidence, not whether the rendering is correct. An opinion or advice has no `confidence`; an empirical premise is assessed on its own note, connected with `based_on`.
- Under `## Source check`, the date, source, page/section/timecode and a short reason for both assessments are recorded. The section is in the note's evidence file (`evidence_file:`, in the hidden `.evidence/`), not in the body text and not in the history file; the body text shows the result in the type line. Several sources are assessed one by one; the field `source_check` sums up the check of the evidence the note actually rests on.

A deviation must not be hidden by raising `confidence`. Faulty AI renderings are corrected with traceability to the earlier wording; the owner's own words are never changed.

## Reading depth and check depth

It must be visible how well the bank knows what it renders. Four fields each answer their own question and are not mixed:

| Question | Field | Where |
| --- | --- | --- |
| How much of the source has actually been read? | `read_depth` | `source` |
| How thoroughly has the statement been checked against the source? | `check_depth` | `claim`, `first_principle`, `opinion` from sources |
| Does the rendering hold? | `source_check` | statements |
| How strong is the evidence? | `confidence` | `claim`, `first_principle` |

Why: a statement checked against one passage of an unread source can look as solid as one checked in full; the fields keep that difference visible.

### Reading depth on sources – `read_depth`

| Value | Means |
| --- | --- |
| `full` | All available text has been read, including appendices. |
| `main-text` | All body text has been read; appendices, references or long tables have not. |
| `partial` | Only parts have been read; which ones is in `read_scope`. |
| `summary` | Only a summary, abstract, source description or AI summary has been read. |
| `unknown` | Not documented. A missing field means the same. |

`read_scope` says what has been read (e.g. "pp. 1–12 and 18–21" or "the whole transcript"), and `read_date` when (`YYYY-MM-DD`). The agent that read it is in `ai_history`. `full`, `main-text` and `partial` require `read_scope` or a description of the reading under `## Assessment and caveats` or `## Source check`.

Reading depth is something other than the reading edition's `coverage` and page check. The page check says that the text is correctly extracted; the reading depth says that an agent or the owner has actually read it. A source can have a fully page-checked reading edition and still only have been read in excerpts. New sources get `read_depth: unknown` until they are read.

### Check depth on statements – `check_depth`

| Value | Means |
| --- | --- |
| `context` | The statement has been checked against the place in the original, and the source has been read at least as `main-text`. |
| `passage` | The statement has been checked against the place in the original, but the rest of the source has not been read. |
| `summary` | The statement has only been compared with a summary or a source description. |
| `none` | Not checked. A missing field means the same. |

Rules:

- `context` requires that at least one of the statement's sources has `read_depth: full` or `main-text`. The check depth can never be higher than the source's reading depth allows.
- `context` and `passage` require a bound citation (`text_citations`), a place in the source (page, section, timecode or block id) or a verbatim quote of at least five words that can be found in the source's text, under `## Source check` in the note or its evidence file, and `source_check: checked` or `deviation`. The verbatim quote counts because it can be found again without a page number; the validator sees that the quote is there, while `check-statement` verifies that it can be found.
- Statements with several sources get the highest check depth documented for one of them; the source check shows which source it applies to.
- A check may well be `passage` when that is honest. Upgrading happens when the source has actually been read.

### Who gets the fields

| Type | Field | Rule |
| --- | --- | --- |
| `source` | `read_depth`, `read_scope`, `read_date` | Required |
| `claim`, `first_principle`, `opinion` from sources | `check_depth` | Required |
| `tension` | none | Shown derived: the lowest check depth among the sides in `between`. |
| The owner's own notes (`origin: own`, `endorsement`, `own_words`) | none | They rest on the owner's own words, not on reading. `Counterpoint` shows the check depth of the statements that support or challenge them. |
| Other types | none | The concept makes no sense. |

`depth_strict` is set in `.system/types.json`, so a missing field is an error. Invalid values and breaches of the rules above are always errors.

### `status` on sources

`status: processed` means that the source note has been processed (created, classified and connected), not that the source has been read in full or source-checked. How much has been read is stated only in `read_depth`.

## Material for a source

A `source` has `materials`, a list with `kind`, `path`, `sha256` and documented `provenance`. `kind` is `original-file | full-source-text | transcript | excerpt | ai-summary | reference`. Several kinds can exist at the same time. `reference` can have `url` instead of a file path. An unknown classification is kept separately as `unknown` until it can be settled; it is never promoted to full text. A saved earlier source note documents that note, not the original source's content. For video, known `url`, `original_title`, `channel`, `published` and information on timecodes are recorded. Missing information is `unknown`.

`url_basis` states where the URL was read, e.g. `pdf-footer`. A video source can have `timestamps: unknown | preserved`, which says whether the saved transcript keeps the time codes; `fetch_transcript.py` sets an existing field to `preserved` when it saves the subtitles. A PDF wrapping of an image is an `original-file` with `provenance.derived_from` and `processing.method: jpeg-in-pdf-wrapper-without-recoding`, where `original_sha256` is the image's. `provenance.received_again` is a list of later receipts with `original_name`, `received`, `received_from`, `queue_id`, `note` and possibly `message`; the earlier origin is not changed. A receipt is either the same bytes or, for a PDF, another copy that was compared with the saved one and not stored: it then also has `received_sha256`, `received_bytes`, `text_identical`, and possibly `differences` and `owner_decision` with the owner's words verbatim. The basic values are `pdf-footer`, `pdf-header`, `pdf-text`, `pdf-doi`, `pdf-metadata`, `pdf-link` and `pdf-host-page`; they are in `.system/scripts/source_paths.py` and explained in `create-source-note`. A material can have `processing` with `method`, `date`, `text_check`, `original_path`, `original_sha256` and `original_bytes`. Then the file is a shrunk copy of the original file with the same text and page count; `sha256` and `bytes` describe the current file.

## Machine registry

The machine registry is in `.system/types.json` and is validated with `.system/scripts/validate.py`. The value lists there are fixed English keys; the notes carry the names from the bank's locale file, which are the ones used in this note (see "Bank settings and schema language"). Claims: `unresolved | assessed`. Sources: `unprocessed | processed | unavailable`; processed means the note has been processed, not source-checked and not necessarily read in full (see `read_depth`). `materials` classifies the source material. `author_reference` and `publisher_reference` keep bibliographic names when there is no person or organisation note.

## Model traceability for AI work

The language model and version for the extraction of opinions and claims and their connections are stored in the bank. New subject-matter AI actions are recorded in `ai_history` on every affected note. It is a history of actions, not one model for the whole note. Extraction, source check, counterpoint, triage and relations are recorded separately, also when the same model performs them. The same action in one workflow can gather several concrete changes in `scope`.
Why: when a model later turns out to err in a particular way, the bank must be able to find what that model did.

Every entry has these fields:

| Field | Meaning |
| --- | --- |
| `date` | The date of the action, `YYYY-MM-DD`. |
| `action` | `extraction`, `source-check`, `relations`, `counterpoint`, `triage`, `merge` or `migration` (mechanical derivation of fields from existing text without a new subject-matter assessment). |
| `note_id` | The stable id of the note the action was performed on. Kept on later merging. |
| `agent` | Program/agent, e.g. Claude or Codex; this is not the model version. |
| `model` | Documented model name or family; otherwise `unknown`. |
| `model_version` | Documented version/snapshot; otherwise `unknown`. |
| `model_id` | Exact model id from the specific run, if available; otherwise `unknown`. |
| `evidence` | Where the identity is documented in the specific run, and which parts are not stated. |
| `scope` | Non-empty list of the concrete statements or sections that were processed. For relations: field name, the target note's stable id, added/removed/changed and a short reason. |
| `log` | Wikilink to the conversation log with the action's reasoning and scope. |

Use only identity from the actual run: an explicit session statement, run metadata or a documented model statement from the owner for that very run. An agent name, a default setting, a date, the model's guess about itself or a model mentioned in the source is not documentation of a version. If only the family is stated, the family is recorded with unknown version and id. Write the reason in `evidence`; do not invent precision, and do not stop otherwise authorised work only because of an unknown model version.

When the model changes or a subagent is used, the model that actually performed each action is recorded. The gathering agent must not take the credit for the subagent's extraction. A later check never overwrites the extraction's model information. Keep earlier entries and add new ones. When duplicates are merged, both histories are kept with their original `note_id`.

A missing `ai_history` or an empty list means **not documented**, never "no AI used". Notes are not filled afterwards with today's model. Earlier actions are registered afterwards only with documentation and with an explanation in `evidence` of the late registration. A new check of a note documents only the new check. The rule does not change `origin: own`, the owner's words or approval requirements.

Template (the values are filled in for the specific action):

```yaml
ai_history:
- date: YYYY-MM-DD
  action: extraction
  note_id: claim-fill-in-stable-id
  agent: unknown
  model: unknown
  model_version: unknown
  model_id: unknown
  evidence: Describe the session statement or why the identity is unknown.
  scope:
  - Describe the extracted statement and the place in the original.
  log: '[[<log>]]'  # the action's log
```

`validate.py` checks the format of the history when it exists. It cannot prove the model identity or discover all unrecorded actions. Skills and the agent instructions require registration for new work; nothing is filled in afterwards without documentation.

## Personal journal

A journal with decision follow-up uses the optional `kind: journal` under the type `conversation`. Ordinary conversation logs need no `kind`.

Journal entries live in `34-Conversations/Journal/` and follow the journal template. They have `origin: agent` and `method: generated` for the frame; the owner's words are kept verbatim and marked separately. That does not change the ownership of the owner's quotes. `created` is the date of registration; the date of the event and the date of the decision are stated separately in the text. Later follow-up is added with a date, without rewriting original expectations or quotes.

Decisions have stable headings and follow-up sections in the entry. [[Journal]] gathers links and open follow-ups; the human-readable status words there are not a new entity status. `part_of` connects a journal entry to a project, `related` to other notes. The journal entry is itself a valid `conversation` log for `ai_history`. A feeling or provisional thought does not automatically become an opinion.

## Placement of sources

See [[Source folders]]: active sources, their reading editions and materials are gathered in a source folder each.
