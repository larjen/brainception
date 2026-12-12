#!/usr/bin/env python3
"""Tests for the capture flow: environment check, image text on shrinking, X/JATS extraction,
quote requirement on ingestion and queue integrity. Writes only in temporary folders."""
import io, json, hashlib, os, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import source_formats as kf
import local_env
import bank_schema

N = bank_schema.names()
T = bank_schema.term
SOURCES, CLAIMS = N.folder('sources'), N.folder('claims')
MATERIAL, HISTORIC, READING = N.sub('source_material'), N.sub('historic_notes'), N.file('reading_edition')
CHECKED = N.value('values', 'checked', 'source_check')
UNKNOWN = N.field('marker', 'unknown')

JINA_SIMPLE = '''Title: A (@a) on X

URL Source: https://x.com/a/status/1

Markdown Content:
[![Image 1: Avatar](https://pbs.twimg.com/a.jpg)](https://x.com/a)

First paragraph with [a link](https://example.org) and number 42.

Second paragraph.

![Image 2](https://pbs.twimg.com/media/x.jpg)
'''

JINA_THREAD = '''Markdown Content:
[](https://x.com/)

## Post

[Log in](https://x.com/login)[Sign up](https://x.com/signup)

# A on X: "The post's text repeated"

*   [![Image 2: Avatar](https://p/a.jpg)](https://x.com/a)  [A](https://x.com/a) [@a](https://x.com/a)     The post's own text. [9:15 PM · Feb 3, 2026](https://x.com/a/status/1)·[2.1K Views](https://x.com/a/status/1)  [7](https://x.com/compose/post?in_reply_to=1) 7 31 12

*   [](https://x.com/b/status/2)[![Image 3: @b](https://p/b.jpg)](https://x.com/b)  [B](https://x.com/b) [@b](https://x.com/b) [Feb 3](https://x.com/b/status/2)   A reply from someone else.  [1](https://x.com/compose/post?in_reply_to=2)  2 9

## Log in or sign up for X

See what’s happening and join the conversation

## Relevant people

Profile text
'''

JATS = '''<article><front><article-meta>
<title-group><article-title>Title of the study</article-title></title-group>
<abstract><p>Abstract with <italic>italics</italic>.</p></abstract>
<kwd-group><kwd>a</kwd><kwd>b</kwd></kwd-group>
</article-meta></front>
<body><sec><title>Methods</title>
<p>Before the figure (1, 2).<fig id="f1"><label>Fig. 1.</label><caption><p>Figure text.</p></caption><graphic/></fig></p>
<table-wrap><label>Table 1.</label><caption><p>Table text</p></caption>
<table><thead><tr><th/><th colspan="2">Group</th></tr></thead>
<tbody><tr><td>x</td><td>0.1</td><td>a|b</td></tr></tbody></table>
<table-wrap-foot><fn><p>*P &lt; 0.05</p></fn></table-wrap-foot></table-wrap>
</sec></body>
<back><fn-group><fn><label>*</label><p>Footnote.</p></fn></fn-group>
<ref-list><title>References</title><ref><label>1</label><mixed-citation>Author A., Title (2020).</mixed-citation></ref></ref-list></back>
</article>'''


class X(unittest.TestCase):
    def test_simple_post(self):
        secs, notes = kf.x_sections(dict(post_id='1', url='https://x.com/a/status/1', jina=JINA_SIMPLE, truncated=True))
        self.assertEqual(secs, [(N.text('source_formats_heading_text'), ['First paragraph with a link and number 42.', 'Second paragraph.'])])
        self.assertIn(N.text('source_formats_images_omitted', count=1), notes)
        # Jina's text is saved only after a cross-check against oEmbed, so a truncated oEmbed answer is not a caveat.
        self.assertNotIn(N.text('source_formats_truncated'), notes)
        _, notes2 = kf.x_sections(dict(post_id='1', url='https://x.com/a/status/1', jina='', truncated=True,
                                       oembed=dict(html='<p>Short excerpt…</p>')))
        self.assertIn(N.text('source_formats_truncated'), notes2)

    def test_thread_keeps_only_author(self):
        secs, notes = kf.x_sections(dict(post_id='1', url='https://x.com/a/status/1', jina=JINA_THREAD))
        self.assertEqual(secs[0][1], ["The post's own text."])
        self.assertTrue(any(N.text('source_formats_replies', count=1) in n for n in notes))

    def test_conversation_with_title_and_avatar_links(self):
        # the title as ## repeats the post, and the sender is only in the avatar link; the text on the next line.
        jina = ('Title: A (@a) on X\n\nMarkdown Content:\n## Post\n\n## A on X: "First sentence here. Second sentence."\n\n## Conversation\n\n'
                '*   [![Image 1: Avatar](https://pbs.twimg.com/a.jpg)](https://x.com/a) \nFirst sentence here. Second sentence.\n\n'
                '[![Image 2: @b](https://pbs.twimg.com/b.jpg)](https://x.com/b) Quoted post from b\n'
                '*   [![Image 3: @c](https://pbs.twimg.com/c.jpg)](https://x.com/c) A reply from c\n')
        secs, notes = kf.x_sections(dict(post_id='1', url='https://x.com/a/status/1', jina=jina, truncated=True))
        self.assertEqual(secs[0][1], ['First sentence here. Second sentence.'])
        # the quoted post (without bullet) is told apart from the replies.
        parts = N.text('source_formats_join_and').join([N.text('source_formats_quoted_posts', count=1, handles='@b'),
                                                        N.text('source_formats_replies', count=1)])
        self.assertEqual(notes, [N.text('source_formats_thread_omitted', parts=parts)])

    def test_title_only_post_keeps_text(self):
        # Jina renders the post only in the title line; the text must not disappear as a repetition.
        jina = ('Title: A (@a) on X\n\nMarkdown Content:\n## Post\n\n## Post\n\n'
                '## A on X: "First sentence here. 1. A point. Second sentence."\n\n## Conversation\n\n')
        secs, notes = kf.x_sections(dict(post_id='1', url='https://x.com/a/status/1', jina=jina, truncated=True))
        self.assertEqual(secs[0][1], ['First sentence here. 1. A point. Second sentence.'])
        self.assertIn(N.text('source_formats_from_title_line'), notes)

    def test_oembed_fallback_without_signature(self):
        html = '<blockquote><p lang="en">Line &amp; more<br><br>Next</p>&mdash; A (@a) <a href="x">June 1, 2026</a></blockquote>'
        secs, notes = kf.x_sections(dict(post_id='1', url='https://x.com/a/status/1', jina='', oembed=dict(html=html)))
        self.assertEqual(secs[0][1], ['Line & more', 'Next'])
        self.assertIn(N.text('source_formats_from_oembed'), notes)

    def test_webpage_is_not_x(self):
        self.assertFalse(kf.is_x(dict(url='https://example.org/a', jina='x')))


class Jats(unittest.TestCase):
    def test_order_tables_and_notes(self):
        secs, notes = kf.jats_sections(JATS)
        heads = [h for h, _ in secs]
        title, abstract = N.text('source_formats_heading_title'), N.text('source_formats_heading_abstract')
        self.assertEqual(heads[:3], [title, abstract, 'Methods'])
        body = dict(secs)
        self.assertEqual(body[abstract], ['Abstract with italics.', N.text('source_formats_keywords', words='a, b')])
        self.assertEqual(body['Methods'][:3], ['Before the figure (1, 2).', 'Fig. 1.', 'Figure text.'])
        table = next(p for p in body['Methods'] if p.startswith('|'))
        self.assertEqual(table, '|  | Group |  |\n| --- | --- | --- |\n| x | 0.1 | a\\|b |\n')
        self.assertIn('*P < 0.05', body['Methods'])
        self.assertIn('* Footnote.', body[N.text('source_formats_heading_back')])
        self.assertIn('1 Author A., Title (2020).', body['References'])
        self.assertIn(N.text('source_formats_graphics_missing'), notes)

    def test_author_notes_and_dateline_are_kept(self):
        # author notes and the Received/Accepted date line are in front-matter and must not be lost.
        xml = ('<article><front><article-meta>'
               '<title-group><article-title>Title</article-title></title-group>'
               '<author-notes><fn id="cor1"><label>1</label><p>Correspondence: a@example.org</p></fn>'
               '<fn id="fn1"><p>Edited by X; received March 2, 2021; accepted August 9, 2021.</p></fn></author-notes>'
               '<abstract><p>Summary.</p></abstract>'
               '</article-meta></front><body><sec><title>Methods</title><p>Text.</p></sec></body></article>')
        secs, _ = kf.jats_sections(xml)
        body = dict(secs)
        notes_head = N.text('source_formats_heading_author_notes')
        self.assertIn(notes_head, body)
        self.assertIn('1 Correspondence: a@example.org', body[notes_head])
        self.assertTrue(any('received March 2, 2021; accepted August 9, 2021' in p for p in body[notes_head]))
        self.assertEqual([h for h, _ in secs], [N.text('source_formats_heading_title'), N.text('source_formats_heading_abstract'), notes_head, 'Methods'])

    def test_version_and_refresh_guard(self):
        import prepare_sources as ps
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            x = root / 'a.xml'; x.write_text(JATS, encoding='utf-8')
            self.assertEqual(ps.extractor_version(x), '3')
            folder = root / SOURCES / 'K — 1'; folder.mkdir(parents=True)
            reading = folder / (READING + '.md'); reading.write_text('---\nid: r\n---\nText ^p0001-b0001\n', encoding='utf-8')
            (root / CLAIMS).mkdir()
            (root / CLAIMS / 'P.md').write_text(f'[[{SOURCES}/K — 1/{READING}#^p0001-b0001|x]]', encoding='utf-8')
            (folder / HISTORIC).mkdir()
            (folder / HISTORIC / 'H.md').write_text(f'[[{SOURCES}/K — 1/{READING}#^p0001-b0001]]', encoding='utf-8')
            self.assertEqual(ps.active_block_links(root, reading), [CLAIMS + '/P.md'])

    def test_refresh_updates_provenance_and_history(self):
        # a refresh must correct provenance (tool/date) and may write an ai_history entry.
        import yaml
        import prepare_sources as ps
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / SOURCES / 'K — 1'; (folder / MATERIAL).mkdir(parents=True)
            xml_rel = f'{SOURCES}/K — 1/{MATERIAL}/a.xml'
            reading_rel = f'{SOURCES}/K — 1/{READING}.md'
            (root / xml_rel).write_text(JATS, encoding='utf-8')
            xsha = hashlib.sha256((root / xml_rel).read_bytes()).hexdigest()
            source = dict(type='source', id='s1', domains=['test'], materials=[
                dict(kind=T('original-file'), path=xml_rel, sha256=xsha),
                dict(kind=T('full-source-text'), path=reading_rel, sha256='0' * 64, bytes=10,
                     provenance=dict(derived_from=xml_rel, tool='prepare_sources 2', date='2026-01-01'))])
            (folder / 'K.md').write_text('---\n' + yaml.safe_dump(source, allow_unicode=True, sort_keys=False) + '---\n', encoding='utf-8')
            reading = dict(id='r1', type='source_text', format=T('source-extract-v1'), material_path=xml_rel, created='2026-01-01')
            (root / reading_rel).write_text('---\n' + yaml.safe_dump(reading, allow_unicode=True, sort_keys=False) + '---\nOld text\n', encoding='utf-8')
            actor = dict(agent='Claude', model='Opus', model_version=UNKNOWN, model_id='claude-opus',
                         evidence='Trial.', log='[[Logs/Trial]]')
            ps.SEEN.clear()
            rows = ps.extract(root, f'{SOURCES}/K — 1/K', '2026-11-12', True, {}, refresh=True, actor=actor)
            self.assertTrue(any(r['status'] == T('renewed') for r in rows), rows)
            meta = yaml.safe_load((folder / 'K.md').read_text(encoding='utf-8').split('---', 2)[1])
            mat = next(m for m in meta['materials'] if m['path'] == reading_rel)
            self.assertEqual(mat['provenance']['tool'], 'prepare_sources 3')
            self.assertEqual(mat['provenance']['date'], '2026-11-12')
            self.assertNotEqual(mat['sha256'], '0' * 64)
            ev = meta.get('ai_history', [])
            self.assertEqual(len(ev), 1)
            self.assertEqual(ev[0]['scope'], ['materials/' + reading_rel])
            self.assertEqual(ev[0]['log'], '[[Logs/Trial]]')
            # The entry must also pass the validator; otherwise provenance cannot be written in practice.
            import validate
            self.assertEqual(validate.validate_ai_history(meta), [])

    def test_refresh_keeps_reading_history_and_adds_entry(self):
        # --refresh rebuilds the reading edition from scratch, but its earlier ai_history is kept, and the refresh gets an entry.
        import yaml
        import prepare_sources as ps
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / SOURCES / 'K — 1'; (folder / MATERIAL).mkdir(parents=True)
            xml_rel = f'{SOURCES}/K — 1/{MATERIAL}/a.xml'
            reading_rel = f'{SOURCES}/K — 1/{READING}.md'
            (root / xml_rel).write_text(JATS, encoding='utf-8')
            xsha = hashlib.sha256((root / xml_rel).read_bytes()).hexdigest()
            source = dict(type='source', id='s1', domains=['test'], materials=[
                dict(kind=T('original-file'), path=xml_rel, sha256=xsha),
                dict(kind=T('full-source-text'), path=reading_rel, sha256='0' * 64, bytes=10)])
            (folder / 'K.md').write_text('---\n' + yaml.safe_dump(source, allow_unicode=True, sort_keys=False) + '---\n', encoding='utf-8')
            old = dict(date='2026-01-01', action=T('extraction'), note_id='r1', agent='Codex', model=UNKNOWN,
                       model_version=UNKNOWN, model_id=UNKNOWN, evidence='Old.', log='[[Logs/Old]]', scope=['First extraction.'])
            reading = dict(id='r1', type='source_text', format=T('source-extract-v1'), material_path=xml_rel,
                           created='2026-01-01', ai_history=[old])
            (root / reading_rel).write_text('---\n' + yaml.safe_dump(reading, allow_unicode=True, sort_keys=False) + '---\nOld text\n', encoding='utf-8')
            actor = dict(agent='Claude', model='Opus', model_version=UNKNOWN, model_id='claude-opus',
                         evidence='Trial.', log='[[Logs/Trial]]')
            ps.SEEN.clear()
            rows = ps.extract(root, f'{SOURCES}/K — 1/K', '2026-11-14', True, {}, refresh=True, actor=actor)
            self.assertTrue(any(r['status'] == T('renewed') for r in rows), rows)
            rmeta = yaml.safe_load((root / reading_rel).read_text(encoding='utf-8').split('---', 2)[1])
            self.assertEqual(rmeta['ai_history'][0], old)
            self.assertEqual(len(rmeta['ai_history']), 2)
            self.assertEqual(rmeta['ai_history'][1]['log'], '[[Logs/Trial]]')
            self.assertEqual(rmeta['ai_history'][1]['note_id'], 'r1')
            # The source note's hash matches the written bytes with the new entry.
            meta = yaml.safe_load((folder / 'K.md').read_text(encoding='utf-8').split('---', 2)[1])
            mat = next(m for m in meta['materials'] if m['path'] == reading_rel)
            self.assertEqual(mat['sha256'], hashlib.sha256((root / reading_rel).read_bytes()).hexdigest())


    def test_material_selects_xml_next_to_pdf(self):
        # --material selects an XML next to a PDF, which the usual selection skips.
        import yaml
        import prepare_sources as ps
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / SOURCES / 'K — 1'; (folder / MATERIAL).mkdir(parents=True)
            xml_rel = f'{SOURCES}/K — 1/{MATERIAL}/a.xml'
            pdf_rel = f'{SOURCES}/K — 1/{MATERIAL}/a.pdf'
            reading_rel = f'{SOURCES}/K — 1/{READING}.md'
            (root / xml_rel).write_text(JATS, encoding='utf-8')
            (root / pdf_rel).write_bytes(b'%PDF-1.4 test')
            sha = lambda r: hashlib.sha256((root / r).read_bytes()).hexdigest()
            source = dict(type='source', id='s1', domains=['test'], materials=[
                dict(kind=T('original-file'), path=pdf_rel, sha256=sha(pdf_rel)),
                dict(kind=T('full-source-text'), path=xml_rel, sha256=sha(xml_rel)),
                dict(kind=T('full-source-text'), path=reading_rel, sha256='0' * 64, bytes=10,
                     provenance=dict(derived_from=xml_rel, tool='prepare_sources 2', date='2026-01-01'))])
            (folder / 'K.md').write_text('---\n' + yaml.safe_dump(source, allow_unicode=True, sort_keys=False) + '---\n', encoding='utf-8')
            reading = dict(id='r1', type='source_text', format=T('source-extract-v1'), material_path=xml_rel, created='2026-01-01')
            (root / reading_rel).write_text('---\n' + yaml.safe_dump(reading, allow_unicode=True, sort_keys=False) + '---\nOld text\n', encoding='utf-8')
            ps.SEEN.clear()
            rows = ps.extract(root, f'{SOURCES}/K — 1/K', '2026-11-14', True, {}, refresh=True)
            self.assertEqual([r['status'] for r in rows], [T('awaiting-docling')])  # without --material only the PDF
            ps.SEEN.clear()
            rows = ps.extract(root, f'{SOURCES}/K — 1/K', '2026-11-14', True, {}, refresh=True, material=xml_rel)
            self.assertEqual([(r['path'], r['status']) for r in rows], [(reading_rel, T('renewed'))])
            with self.assertRaises(ValueError):
                ps.extract(root, f'{SOURCES}/K — 1/K', '2026-11-14', False, {}, material=f'{SOURCES}/K — 1/{MATERIAL}/x.xml')


class Environment(unittest.TestCase):
    def test_versions(self):
        self.assertTrue(local_env.satisfies('6.21.4', '>=5,<7'))
        self.assertFalse(local_env.satisfies('13.0.0', '>=10,<13'))
        self.assertTrue(local_env.satisfies('2.145.0', '==2.145.0'))

    def test_report_shape(self):
        r = local_env.check('validate')
        self.assertEqual(set(r['package_list']), {'pypdf', 'cryptography'})
        self.assertEqual(r['ok'], not r['problems'])

    def test_newer_python_warns(self):
        # The PDF roles have a minimum, not a lock: a newer Python gives a warning, an older one a problem.
        from unittest import mock
        with mock.patch.object(local_env.sys, 'version_info', (3, 14, 0)):
            r = local_env.check('docling')
        self.assertFalse(any('Python' in p for p in r['problems']))
        self.assertTrue(any('newer than the tested' in w for w in r['warnings']))
        with mock.patch.object(local_env.sys, 'version_info', (3, 11, 9)):
            r = local_env.check('docling')
        self.assertTrue(any('Python 3.11.9 does not fit' in p for p in r['problems']))

    def test_find_python_prefers_tested(self):
        from unittest import mock
        found = {'python3.13': ('3.13.1', '/x/3.13'), 'python3.12': ('3.12.4', '/x/3.12'), 'python3': ('3.9.6', '/x/3.9')}
        with mock.patch.object(local_env.shutil, 'which', side_effect=lambda c: c if c in found else None), \
             mock.patch.object(local_env, 'uv_command', return_value=None), \
             mock.patch.object(local_env, 'probe', side_effect=lambda cmd: dict(zip(('version', 'path'), found[cmd[0]]))), \
             mock.patch.object(local_env, 'settings', return_value=local_env.DEFAULT):
            r = local_env.find_python('docling')
        self.assertEqual((r['python'], r['is_tested']), ('/x/3.12', True))
        self.assertEqual(len(r['candidates']), 2)  # 3.9 is below the minimum
        with mock.patch.object(local_env.shutil, 'which', return_value=None), \
             mock.patch.object(local_env, 'uv_command', return_value='/bin/uv'), \
             mock.patch.object(local_env.subprocess, 'run', return_value=mock.Mock(returncode=1, stdout='')), \
             mock.patch.object(local_env, 'settings', return_value=local_env.DEFAULT):
            r = local_env.find_python('docling')
        self.assertFalse(r['ok'])
        self.assertIn('/bin/uv python install 3.12', r['guidance'])

    def test_missing_models(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = Path(tmp) / 'c.json'; c.write_text(json.dumps(dict(docling_models=tmp + '/missing', ocr='rapidocr')), encoding='utf-8')
            self.assertTrue(any('docling_models' in p for p in local_env.pdf_config_problems(c)))
            (Path(tmp) / 'models').mkdir()
            c.write_text(json.dumps(dict(docling_models=tmp + '/models', ocr='rapidocr')), encoding='utf-8')
            self.assertTrue(any('--fetch-models' in p for p in local_env.pdf_config_problems(c)))  # an empty folder is no models


class ShrinkImageText(unittest.TestCase):
    def setUp(self):
        try:
            import shrink_pdf
        except SystemExit:
            self.skipTest('requires the PDF environment (python3 00-System/scripts/local_env.py --role pdf)')
        self.s = shrink_pdf

    def pdf_with_photo(self):
        import pikepdf, random, zlib
        random.seed(3)
        raw = bytes(random.randint(0, 255) for _ in range(600 * 400 * 3))
        pdf = pikepdf.new()
        xo = pikepdf.Stream(pdf, zlib.compress(raw))
        xo.Type, xo.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
        xo.Width, xo.Height, xo.ColorSpace, xo.BitsPerComponent, xo.Filter = 600, 400, pikepdf.Name.DeviceRGB, 8, pikepdf.Name.FlateDecode
        pdf.add_blank_page()
        page = pdf.add_blank_page()
        page.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=xo))
        page.Contents = pdf.make_stream(b'q 300 0 0 200 10 10 cm /Im0 Do Q')
        b = io.BytesIO(); pdf.save(b); return b.getvalue()

    def test_pages_and_report(self):
        data = self.pdf_with_photo()
        new, count, pages = self.s.shrink_details(data)
        self.assertEqual((count, pages), (1, [2]))
        self.assertIn('not checked', self.s.image_text_problem(None, data, new, pages))
        with tempfile.TemporaryDirectory() as tmp:
            r = Path(tmp) / 'r.json'
            rep = dict(format=T('shrink-image-text-v1'), original_sha256=self.s.sha(data), candidate_sha256=self.s.sha(new),
                       pages=[dict(page=2, status=T('equal'))])
            r.write_text(json.dumps(rep), encoding='utf-8')
            self.assertIsNone(self.s.image_text_problem(r, data, new, pages))
            rep['pages'][0]['status'] = T('differs'); r.write_text(json.dumps(rep), encoding='utf-8')
            self.assertIn('differs', self.s.image_text_problem(r, data, new, pages))
            rep['pages'][0]['status'] = T('equal'); rep['candidate_sha256'] = '0' * 64; r.write_text(json.dumps(rep), encoding='utf-8')
            self.assertIn('another original', self.s.image_text_problem(r, data, new, pages))
        self.assertIsNone(self.s.image_text_problem(None, data, new, []))


class OcrCompare(unittest.TestCase):
    def test_compare_is_strict(self):
        import shrink_image_text as sb
        self.assertEqual(sb.compare('A  b\nc', 'A b c')['status'], T('equal'))
        self.assertEqual(sb.compare('WAREHOUSE', 'WAEEHOUSE')['status'], T('differs'))


class TextLookup(unittest.TestCase):
    def test_unique_quote_gives_section(self):
        import citation_refs as ch
        with tempfile.TemporaryDirectory() as tmp:
            r = Path(tmp) / (READING + '.md')
            r.write_text('---\nid: source-text-x\nmaterial_sha256: abc\n---\n# K – text\n\nIntro.\n\n## 00:01:00\n\nFirst \\# line with words. ^p0001-b0001\n\nSecond line. ^p0001-b0002\n\n## 00:02:00\n\nThird line. ^p0002-b0001\n', encoding='utf-8')
            hit = ch.text_lookup(r, 'Second line.')
            self.assertEqual((hit['section'], hit['paragraph'], hit['kind']), ('00:01:00', 2, 'text_finding'))
            self.assertEqual(ch.text_lookup(r, '# line with')['paragraph'], 1)
            with self.assertRaises(ValueError):
                ch.text_lookup(r, 'line')

    def test_markdown_source_gives_its_own_heading(self):
        # the source's own heading is escaped in the reading edition; the quote sits under it, not just under »Text«.
        import citation_refs as ch
        with tempfile.TemporaryDirectory() as tmp:
            r = Path(tmp) / (READING + '.md')
            r.write_text('---\nid: source-text-y\n---\n# K\n\n## Text\n\n\\# Title ^p0001-b0001\n\nIntroduction. ^p0001-b0002\n\n\\## Findings ^p0001-b0003\n\nThe group remembered more. ^p0001-b0004\n', encoding='utf-8')
            hit = ch.text_lookup(r, 'The group remembered more.')
            self.assertEqual((hit['section'], hit['paragraph']), ('Text › Findings', 4))
            self.assertEqual(ch.text_lookup(r, 'Introduction.')['section'], 'Text › Title')


class CitationGaps(unittest.TestCase):
    def test_only_new_controlled_claims_from_controlled_pdf(self):
        import validate, testbank
        td = tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup)
        root = Path(td.name); testbank.copy_types(root)  # the bank's start date for bound citations
        src, rd = root / 'S.md', root / 'R.md'
        notes = {src: (dict(type='source', id='s1'), ''), rd: (dict(type='source_text', format=T('source-extract-v3'), source_ids=['s1']), '')}
        def claim(name, **kw):
            d = dict(type='claim', created='2026-11-06', source_check=CHECKED, sources=['[[S]]']); d.update(kw)
            notes[root / name] = (d, '')
        claim('A.md')
        claim('B.md', text_citations=[{}])
        claim('C.md', created='2026-11-01')
        claim('D.md', origin=N.value('values', 'own', 'origin'))
        claim('E.md', source_check=N.value('values', 'deviation', 'source_check'))
        gaps = validate.find_citation_gaps(root, notes, lambda ref, p: root / (ref + '.md'), {T('source-extract-v3')})
        self.assertEqual([g.split(':')[0] for g in gaps], ['A.md'])
        # an unbound quote with page and reason is still a gap, but it is named as one.
        notes[root / 'F.md'] = (dict(type='claim', created='2026-11-06', source_check=CHECKED, sources=['[[S]]']),
                                '\n## ' + N.heading('source_check') + '\n\n»q« (PDF page 6) '
                                + N.text('statement_unbound', reason_text='the fact box is cut off.') + '\n')
        gaps = validate.find_citation_gaps(root, notes, lambda ref, p: root / (ref + '.md'), {T('source-extract-v3')})
        self.assertEqual([g.split(':')[0] for g in gaps], ['A.md', 'F.md'])
        self.assertIn('without text_citations', gaps[0]); self.assertIn('with an unbound quote', gaps[1])


class Queue(unittest.TestCase):
    def test_states(self):
        import queue_source as k
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); q = root / k.FOLDER_VALUE; q.mkdir(parents=True)
            f = q / 'a.pdf'; f.write_bytes(b'abc')
            good = dict(kind=T('file'), file=k.FOLDER_VALUE + '/a.pdf', sha256=hashlib.sha256(b'abc').hexdigest(), bytes=3)
            self.assertEqual(k.file_state(root, good)['state'], 'ok')
            self.assertEqual(k.file_state(root, dict(good, sha256='0' * 64))['state'], T('hash-differs'))
            self.assertEqual(k.file_state(root, dict(good, file=k.FOLDER_VALUE + '/b.pdf'))['state'], T('missing-locally'))
            self.assertEqual(k.file_state(root, dict(kind='link', url='https://x'))['state'], 'link')


class LocalFolder(unittest.TestCase):
    def test_walk_never_enters_hidden_folders(self):
        import source_paths as ks
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel in [SOURCES + '/a.md', ks.LOCAL + '/venv/x.md', '.git/y.md', 'b/.hidden.md', 'b/__pycache__/z.md', 'b/c.txt']:
                (root / rel).parent.mkdir(parents=True, exist_ok=True); (root / rel).write_text('x', encoding='utf-8')
            self.assertEqual([p.relative_to(root).as_posix() for p in ks.bank_files(root, '*.md')], [SOURCES + '/a.md'])
            self.assertEqual(len(list(ks.bank_files(root))), 2)

    def test_work_paths(self):
        import source_paths as ks
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as other:
            root = Path(tmp)
            self.assertTrue(ks.work_path_ok(root, root / ks.LOCAL / 'work'))
            self.assertTrue(ks.work_path_ok(root, Path(other) / 'x'))
            self.assertFalse(ks.work_path_ok(root, root / SOURCES / 'x'))
            self.assertFalse(ks.work_path_ok(root, root / ks.LOCAL / '..' / SOURCES))

    def test_init_and_interpreter(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            made = local_env.init(root)
            self.assertEqual(sorted(made['created']), sorted([bank_schema.own_term('environments.json'), 'pdf-config-tesseract.json', 'pdf-config.json']))
            self.assertEqual(local_env.init(root)['created'], [])
            name, venv = local_env.env_for('validate', root)
            self.assertEqual((name, venv), ('pdf', root / local_env.LOCAL / 'venv-pdf'))  # in both PDF packages
            py = local_env.interpreter(venv)
            self.assertEqual(py.parts[-2:], ('Scripts', 'python.exe') if os.name == 'nt' else ('bin', 'python'))
            cfg = json.loads((root / local_env.LOCAL / 'pdf-config.json').read_text(encoding='utf-8'))
            self.assertTrue(Path(cfg['docling_models']).is_absolute())

    def test_older_settings_file_is_read_without_the_retired_subtitle_role(self):
        """Subtitles need no environment any more: a settings file from before that is read without the role and its requirement file."""
        role = bank_schema.own_term('transcript')
        self.assertNotIn(role, local_env.ROLES)
        self.assertNotIn(role, local_env.DEFAULT['roles'])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            local_env.init(root)
            f = root / local_env.LOCAL / bank_schema.own_term('environments.json')
            old = json.loads(f.read_text(encoding='utf-8'))
            old['environments']['pdf']['requirement_files'] = ['requirements-pdf.txt', 'requirements-yt.txt']
            old['roles'][role] = 'pdf'
            f.write_text(json.dumps(old), encoding='utf-8')
            s = local_env.settings(root)
            self.assertNotIn(role, s['roles'])
            self.assertEqual(s['environments']['pdf']['requirement_files'], ['requirements-pdf.txt'])
            self.assertEqual(sorted(r['role'] for r in local_env.status(root)), sorted(local_env.ROLES))
            for spec in s['environments'].values():
                for name in spec['requirement_files']:
                    self.assertTrue((Path(local_env.__file__).parent / name).is_file(), name)


    def test_validation_runs_without_its_environment_and_says_so(self):
        """A bank without PDF support: --run validate uses this Python and writes why, every time; other roles still stop."""
        from unittest import mock
        gone = Path('/nowhere/venv-docling')
        ran = mock.Mock(return_value=mock.Mock(returncode=0))
        err = io.StringIO()
        with mock.patch.object(local_env, 'env_for', return_value=('docling', gone)), mock.patch.object(local_env.subprocess, 'run', ran), \
             mock.patch.object(local_env.sys, 'argv', ['local_env.py', '--run', 'validate', '--', 'x.py', '--changed']), \
             mock.patch.object(local_env.sys, 'stderr', err), self.assertRaises(SystemExit) as c:
            local_env.main()
        self.assertEqual(c.exception.code, 0)
        self.assertEqual(ran.call_args[0][0], [sys.executable, 'x.py', '--changed'])
        self.assertIn('no PDF package is installed', err.getvalue())
        self.assertIn('reports an error instead of passing', err.getvalue())
        self.assertIn('--add pdf-light', err.getvalue())
        for role in ('pdf', 'docling', 'ocr'):
            with mock.patch.object(local_env, 'env_for', return_value=('pdf', gone)), \
                 mock.patch.object(local_env.sys, 'argv', ['local_env.py', '--run', role, '--', 'x.py']), self.assertRaises(SystemExit) as c:
                local_env.main()
            self.assertIn('does not exist', str(c.exception.code))


if __name__ == '__main__':
    unittest.main()
