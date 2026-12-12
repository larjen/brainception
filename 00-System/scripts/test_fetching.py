#!/usr/bin/env python3
"""Fetching from the source queue before the source note: --from-file inserts an already fetched file without network."""
import json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
import fetch_x_post as hx
import fetch_transcript as ht
import bank_schema

N = bank_schema.names()
T = bank_schema.term
SOURCES = N.folder('sources')
QUEUE = N.folder('inbox') + '/' + N.sub('queue')
LINK_ID, FILE_ID = T('queue-link-') + '0123456789ab', T('queue-file-') + '0123456789ab'

NOTE = ("---\nid: source-x\ntype: source\nkind: " + N.field('kind', 'x-post', 'source')
        + "\nupdated: '2026-11-01'\nurl: {url}\nmaterials: []\n---\n# Post\n\n## Navigation\n")


class FetchedSources(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup); self.root = Path(td.name).resolve()
        (self.root / SOURCES / 'Post').mkdir(parents=True)

    def run_value(self, module_name, url, saved):
        note = self.root / SOURCES / 'Post' / 'Post.md'; note.write_text(NOTE.format(url=url), encoding='utf-8')
        file_path = self.root / 'fetched.json'; file_path.write_text(json.dumps(saved), encoding='utf-8')
        with mock.patch.object(module_name, 'R', self.root), mock.patch.object(module_name, 'fetch_one', side_effect=AssertionError('no network')), \
             mock.patch.object(sys, 'argv', ['x', str(note), '--from-file', str(file_path), '--apply']), mock.patch('builtins.print'):
            module_name.main()
        return note.read_text(encoding='utf-8')

    def test_x_from_fetched_file(self):
        html = '<blockquote><p>The whole post.</p>&mdash; A (@a) <a href="x">June 1, 2026</a></blockquote>'
        text_value = self.run_value(hx, 'https://x.com/a/status/123', dict(post_id='123', fetched='2026-11-10', truncated=False, oembed=dict(html=html, author_name='A')))
        self.assertIn('kind: ' + T('full-source-text'), text_value); self.assertIn('fetched: \'2026-11-10\'', text_value)

    def test_transcription_from_fetched_file(self):
        saved = dict(video_id='abcdefghijk', fetched='2026-11-10', language='English', language_code='en', is_generated=True,
                    snippets=[dict(text='hello', start=0.0, duration=1.0)])
        text_value = self.run_value(ht, 'https://www.youtube.com/watch?v=abcdefghijk', saved)
        self.assertIn('kind: ' + T('transcript'), text_value); self.assertIn("language: en", text_value)


JINA = 'Title: %s\n\nURL Source: https://example.org/a\n\n%sMarkdown Content:\n%s\n'


class ErrorPage(unittest.TestCase):
    """an error page is not a source text."""

    def test_error_pages_are_recognised(self):
        import fetch_webpage as hw
        long_text = 'An ordinary sentence about change. ' * 20
        self.assertIsNone(hw.rejection(JINA % ('An article', '', long_text)))
        self.assertIn('HTTP 403', hw.rejection(JINA % ('An article', 'Warning: Target URL returned error 403: Forbidden\n\n', long_text)))
        self.assertIn('HTTP 503', hw.rejection(JINA % ('An article', 'Warning: Target URL returned error 503: Service Unavailable\n\n', long_text)))
        self.assertIn('error page', hw.rejection(JINA % ('Access Denied', '', long_text)))
        self.assertIn('error page', hw.rejection(JINA % ('Just a moment...', '', long_text)))
        self.assertIn('characters', hw.rejection(JINA % ('An article', '', 'You do not have permission.')))
        self.assertIsNone(hw.rejection(JINA % ('Access denied: a book about access', '', long_text)))

    def test_error_page_is_not_saved(self):
        import fetch_webpage as hw
        td = tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup); root = Path(td.name).resolve()
        (root / SOURCES / 'Page').mkdir(parents=True)
        note = root / SOURCES / 'Page' / 'Page.md'; note.write_text(NOTE.format(url='https://example.org/a'), encoding='utf-8'); before = note.read_text(encoding='utf-8')
        raw = JINA % ('Access Denied', 'Warning: Target URL returned error 403: Forbidden\n\n', 'Access Denied\n\nYou don\'t have permission to access this page.')
        out = []
        with mock.patch.object(hw, 'R', root), mock.patch.object(hw, 'fetch_one', return_value=raw), \
             mock.patch.object(sys, 'argv', ['x', str(note), '--apply']), mock.patch('builtins.print', side_effect=out.append):
            hw.main()
        result = json.loads(out[-1])
        self.assertEqual(result['fetched'], []); self.assertIn('HTTP 403', result['errors'][0]['errors'])
        self.assertEqual(note.read_text(encoding='utf-8'), before)
        self.assertEqual([p.name for p in (root / SOURCES / 'Page').iterdir()], ['Page.md'])


class QueuedWebLink(unittest.TestCase):
    """a queued link is fetched before its source note exists, and added afterwards without a new fetch."""

    def test_queue_then_from_file(self):
        import fetch_webpage as hw
        td = tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup); root = Path(td.name).resolve()
        (root / QUEUE).mkdir(parents=True)
        (root / QUEUE / (LINK_ID + '.json')).write_text(json.dumps(dict(id=LINK_ID, kind='link', url='https://example.org/a', received='2026-11-01', message='')), encoding='utf-8')
        (root / QUEUE / (FILE_ID + '.json')).write_text(json.dumps(dict(id=FILE_ID, kind=T('file'), file='x.pdf')), encoding='utf-8')
        raw = JINA % ('An article about change', '', 'An ordinary sentence about change. ' * 20)
        calls = []
        def fetch(url):
            calls.append(url); return raw
        with mock.patch.object(hw, 'R', root), mock.patch.object(hw, 'fetch_one', side_effect=fetch):
            r = hw.fetch_from_queue(LINK_ID, '2026-11-02')
            self.assertEqual((r['title'], r['url']), ('An article about change', 'https://example.org/a'))
            self.assertTrue(r['file'].startswith(bank_schema.own_term('.local') + '/')); self.assertIn('change', r['text'])
            with self.assertRaises(SystemExit):
                hw.fetch_from_queue(FILE_ID, '2026-11-02')
            with mock.patch.object(hw, 'fetch_one', return_value=JINA % ('Access Denied', '', 'x')), self.assertRaises(SystemExit):
                hw.fetch_from_queue(LINK_ID, '2026-11-02')
            (root / SOURCES / 'Page').mkdir(parents=True)
            note = root / SOURCES / 'Page' / 'Page.md'; note.write_text(NOTE.format(url='https://example.org/a'), encoding='utf-8')
            out = []
            with mock.patch.object(sys, 'argv', ['x', str(note), '--from-file', str(root / r['file']), '--apply']), mock.patch('builtins.print', side_effect=out.append):
                hw.main()
            result = json.loads(out[-1])
            self.assertEqual(result['errors'], []); self.assertEqual(len(result['fetched']), 1)
            self.assertEqual(calls, ['https://example.org/a'])  # fetched once only
            self.assertIn("fetched: '2026-11-02'", note.read_text(encoding='utf-8').replace('"', "'"))
            other = root / SOURCES / 'Page' / 'Other.md'; other.write_text(NOTE.format(url='https://example.org/b'), encoding='utf-8')
            with mock.patch.object(sys, 'argv', ['x', str(other), '--from-file', str(root / r['file']), '--apply']), mock.patch('builtins.print', side_effect=out.append):
                hw.main()
            self.assertIn('another address', json.loads(out[-1])['errors'][0]['errors'])


class AuthorLine(unittest.TestCase):
    """the tool says when the fetched text has no author line."""

    def test_byline_is_shown_or_reported_missing(self):
        import fetch_webpage as hw
        long_text = 'An ordinary sentence about change. ' * 20
        self.assertEqual(hw.author_line(JINA % ('An article', '', '# An article\n\nBy Anna Hartley and Ben Li\n\n' + long_text)), 'By Anna Hartley and Ben Li')
        # A byline in another language and in bold is found; the pattern is not English-only.
        self.assertEqual(hw.author_line(JINA % ('An article', '', '**Von Anna Hartley**, Redakteurin\n\n' + long_text)), '**Von Anna Hartley**, Redakteurin')
        self.assertIsNone(hw.author_line(JINA % ('An article', '', 'By and large it happens. By the way, no name.\n\n' + long_text)))
        shown = hw.authors_shown(JINA % ('An article', '', long_text))
        self.assertIsNone(shown['author_line']); self.assertIn('never from memory', shown['author_note'])
        self.assertNotIn('author_note', hw.authors_shown(JINA % ('An article', '', 'By Anna Hartley\n\n' + long_text)))

    def test_queue_result_carries_the_hint(self):
        import fetch_webpage as hw
        td = tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup); root = Path(td.name).resolve()
        (root / QUEUE).mkdir(parents=True)
        (root / QUEUE / (LINK_ID + '.json')).write_text(json.dumps(dict(id=LINK_ID, kind='link', url='https://example.org/a', received='2026-11-01', message='')), encoding='utf-8')
        raw = JINA % ('An article', '', 'An ordinary sentence about change. ' * 20)
        with mock.patch.object(hw, 'R', root), mock.patch.object(hw, 'fetch_one', return_value=raw):
            r = hw.fetch_from_queue(LINK_ID, '2026-11-02')
        self.assertIsNone(r['author_line']); self.assertIn('author_note', r)


class QueuedPdfLink(unittest.TestCase):
    """a queued link to a PDF becomes a file entry with the link's trace, and the link entry is removed."""
    LINK = LINK_ID

    def setUp(self):
        import test_ingest_tools
        self.t, self.root = test_ingest_tools.bank(); self.addCleanup(self.t.cleanup); self.root = self.root.resolve()
        self.queue = self.root / QUEUE
        self.queue.mkdir(parents=True, exist_ok=True)
        (self.queue / (self.LINK + '.json')).write_text(json.dumps(dict(id=self.LINK, kind='link', url='https://example.org/files/Report%202019.pdf',
            received='2026-11-01', message='read this')), encoding='utf-8')

    def owner_name(self):
        """The title of the test bank's owner note, as the source note names who sent the file."""
        mark = 'kind: ' + N.field('kind', 'owner', 'person')
        return next(p.stem for p in (self.root / N.folder('people')).glob('*.md') if mark in p.read_text(encoding='utf-8'))

    def fetch(self, data, final='https://cdn.example.org/Report%202019.pdf', kind='application/pdf'):
        import fetch_webpage as hw
        with mock.patch.object(hw, 'R', self.root), mock.patch.object(hw, 'fetch_bytes', return_value=(data, final, kind)), \
             mock.patch.object(hw, 'fetch_one', side_effect=AssertionError('the reader is not used for a PDF')):
            return hw.fetch_pdf_from_queue(self.LINK, '2026-11-02')

    def test_pdf_is_queued_unchanged_and_the_link_removed(self):
        import create_source_note, test_ingest_tools
        data = b'%PDF-1.7 a report ' + b'x' * 300
        r = self.fetch(data)
        self.assertFalse((self.queue / (self.LINK + '.json')).exists())
        entry = json.loads((self.queue / (r['id'] + '.json')).read_text(encoding='utf-8'))
        self.assertEqual((self.root / entry['file']).read_bytes(), data)
        self.assertEqual(entry['link'], dict(id=self.LINK, url='https://example.org/files/Report%202019.pdf', received='2026-11-01', message='read this'))
        self.assertEqual(entry['fetched']['date'], '2026-11-02'); self.assertEqual(entry['fetched']['final_url'], 'https://cdn.example.org/Report%202019.pdf')
        self.assertEqual(entry['original_name'], 'Report 2019.pdf'); self.assertEqual(r['replaces'], self.LINK)
        spec = dict(test_ingest_tools.SPEC, queue=r['id'], kind=N.field('kind', 'report', 'source'), url='https://example.org/files/Report%202019.pdf',
                    url_basis=T('owner-link') + ' (%s)' % self.LINK, fname='example-report-2019.pdf')
        problems, plan = create_source_note.plan_item(self.root, spec, test_ingest_tools.ACTOR, '2026-11-02')
        self.assertEqual(problems, []); create_source_note.write_plan(plan)
        note = plan['note'].read_text(encoding='utf-8')
        for s in ('link_queue_id: ' + self.LINK, "link_received: '2026-11-01'", 'source: web', "fetched: '2026-11-02'", 'message: read this',
                  'url: https://example.org/files/Report%202019.pdf', 'final_url: https://cdn.example.org/Report%202019.pdf'):
            self.assertIn(s, note)
        self.assertNotIn('received_from', note)  # a tool fetched the file; the owner sent the link
        self.assertEqual(plan['dst'].read_bytes(), data)

    def test_not_a_pdf_or_too_large_leaves_the_link(self):
        import fetch_webpage as hw, queue_source
        before = sorted(p.name for p in self.queue.iterdir())
        with self.assertRaises(SystemExit) as e:
            self.fetch(b'<!doctype html><html>log in</html>', kind='text/html')
        self.assertIn('did not answer with a PDF', str(e.exception))
        with mock.patch.object(queue_source, 'LIMIT_BYTES', 10), self.assertRaises(SystemExit) as e:
            self.fetch(b'%PDF-1.7 ' + b'x' * 50)
        self.assertIn('over the limit', str(e.exception))
        self.assertEqual(sorted(p.name for p in self.queue.iterdir()), before)
        with mock.patch.object(hw, 'R', self.root), mock.patch.object(hw, 'fetch_one', side_effect=AssertionError('no network')), self.assertRaises(SystemExit) as e:
            hw.fetch_from_queue(self.LINK, '2026-11-02')  # the reader would turn the PDF into markdown
        self.assertIn('--pdf', str(e.exception))

    def test_a_file_the_owner_sent_takes_the_place_of_the_link(self):
        import create_source_note, queue_source, test_ingest_tools
        sent = self.root / 'printout.pdf'; sent.write_bytes(b'%PDF-1.4 printout of the page')
        r = queue_source.file_for_link(self.root, self.LINK, sent, '2026-11-03')
        self.assertFalse((self.queue / (self.LINK + '.json')).exists())
        entry = json.loads((self.queue / (r['id'] + '.json')).read_text(encoding='utf-8'))
        self.assertEqual(entry['link']['id'], self.LINK); self.assertNotIn('fetched', entry)
        with self.assertRaises(SystemExit):
            queue_source.file_for_link(self.root, T('queue-file-') + 'abc', sent, '2026-11-03')  # not a link
        spec = dict(test_ingest_tools.SPEC, queue=r['id'], fname='example-printout.pdf')
        problems, plan = create_source_note.plan_item(self.root, spec, test_ingest_tools.ACTOR, '2026-11-03')
        self.assertEqual(problems, []); create_source_note.write_plan(plan)
        note = plan['note'].read_text(encoding='utf-8')
        self.assertIn('link_queue_id: ' + self.LINK, note); self.assertIn('received_from: ' + self.owner_name(), note); self.assertNotIn('source: web', note)


class VideoDescription(unittest.TestCase):
    """the video's own description is kept with the fetched subtitles, so names can be checked."""

    def test_description_is_read_from_the_page(self):
        page = 'var x = {"videoDetails":{"shortDescription":"Host: Priya Castell\\nGuest: Owen Marlow \\"on jobs\\"","isCrawlable":true},"uploadDate":"2026-11-30T10:00:00-08:00"}'
        self.assertEqual(ht.page_description(page), 'Host: Priya Castell\nGuest: Owen Marlow "on jobs"')
        self.assertIsNone(ht.page_description('<html>no player response</html>'))

    def test_queue_fetch_saves_it_under_video_info_only(self):
        td = tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup); root = Path(td.name).resolve()
        (root / QUEUE).mkdir(parents=True)
        (root / QUEUE / (LINK_ID + '.json')).write_text(json.dumps(dict(id=LINK_ID, kind='link', url='https://www.youtube.com/watch?v=abcdefghijk')), encoding='utf-8')
        raw = dict(language='English', language_code='en', is_generated=True, snippets=[dict(text='with owen marlo', start=0.0, duration=1.0)])
        info = dict(url='u', fetched='2026-11-02', title='T', channel='C', published_date='2026-11-01', description='Guest: Owen Marlow')
        with mock.patch.object(ht, 'R', root), mock.patch.object(ht, 'FETCHED', root / T('.local/work/fetched')), \
             mock.patch.object(ht, 'fetch_one', return_value=raw), mock.patch.object(ht, 'video_info', return_value=info):
            r = ht.fetch_from_queue(LINK_ID, ['en'], '2026-11-02')
        self.assertEqual(r['video_info']['description'], 'Guest: Owen Marlow')
        saved = json.loads((root / r['file']).read_text(encoding='utf-8'))
        self.assertEqual(saved['video_info']['description'], 'Guest: Owen Marlow')
        self.assertNotIn('description', saved)  # not part of the subtitles that become the material



TRACKS = {'playabilityStatus': {'status': 'OK'}, 'captions': {'playerCaptionsTracklistRenderer': {'captionTracks': [
    {'baseUrl': 'https://www.youtube.com/api/timedtext?v=abc&lang=en&kind=asr&fmt=srv3', 'name': {'runs': [{'text': 'English (auto-generated)'}]},
     'languageCode': 'en', 'kind': 'asr'},
    {'baseUrl': 'https://www.youtube.com/api/timedtext?v=abc&lang=de', 'name': {'runs': [{'text': 'German'}]}, 'languageCode': 'de'},
    {'baseUrl': 'https://www.youtube.com/api/timedtext?v=abc&lang=en', 'name': {'runs': [{'text': 'English'}]}, 'languageCode': 'en'}]}}}
XML = ('<?xml version="1.0" encoding="utf-8" ?><transcript><text start="0.5" dur="1.25">We&amp;#39;re &lt;i&gt;here&lt;/i&gt;</text>'
       '<text start="2">second\nline</text><text start="3" dur="1"></text></transcript>')


class SubtitlesWithTheStandardLibrary(unittest.TestCase):
    """fetch_transcript.py fetches without any package. No test here uses the network."""

    def answers(self, *texts):
        calls, left = [], list(texts)

        def get(opener, url, body=None):
            calls.append((url, body))
            return left.pop(0)
        return calls, mock.patch.object(ht, 'youtube_get', side_effect=get)

    def test_the_whole_fetch_follows_the_pages_and_keeps_text_and_times(self):
        calls, patch = self.answers('<html>"INNERTUBE_API_KEY": "key_1-A"</html>', json.dumps(TRACKS), XML)
        with patch:
            raw = ht.fetch_one('abc', ['da', 'en'])
        self.assertEqual([c[0] for c in calls], ['https://www.youtube.com/watch?v=abc', 'https://www.youtube.com/youtubei/v1/player?key=key_1-A',
                                                 'https://www.youtube.com/api/timedtext?v=abc&lang=en'])
        self.assertEqual(calls[1][1]['videoId'], 'abc')
        self.assertEqual((raw['language'], raw['language_code'], raw['is_generated']), ('English', 'en', False))
        self.assertEqual(raw['snippets'], [{'text': "We're here", 'start': 0.5, 'duration': 1.25}, {'text': 'second\nline', 'start': 2.0, 'duration': 0.0}])

    def test_the_track_is_manual_in_a_preferred_language_then_automatic_then_the_videos_own(self):
        found = ht.subtitle_tracks(TRACKS)
        self.assertEqual(found[0]['url'], 'https://www.youtube.com/api/timedtext?v=abc&lang=en&kind=asr')  # without &fmt=srv3
        pick = lambda tracks, languages: (lambda t: (t['language_code'], t['is_generated']))(ht.choose_track(tracks, languages))
        self.assertEqual(pick(found, ['da', 'en']), ('en', False))
        self.assertEqual(pick(found, ['de', 'en']), ('de', False))
        self.assertEqual(pick(found[:2], ['en', 'de']), ('de', False))   # manual in a later language before automatic in the first
        self.assertEqual(pick(found[:1], ['en']), ('en', True))
        self.assertEqual(pick(found[:2], ['fr']), ('de', False))         # none preferred: the video's own, manual first
        self.assertEqual(pick(found[:1], ['fr']), ('en', True))

    def test_a_video_without_subtitles_or_one_that_cannot_be_played_says_so(self):
        with self.assertRaises(ht.NoSubtitles):
            ht.subtitle_tracks({'playabilityStatus': {'status': 'OK'}})
        with self.assertRaises(ht.NoSubtitles) as c:
            ht.subtitle_tracks({'playabilityStatus': {'status': 'ERROR', 'reason': 'This video is unavailable'}})
        self.assertIn('This video is unavailable', str(c.exception))
        with self.assertRaises(ht.RequestBlocked):
            ht.subtitle_tracks({'playabilityStatus': {'status': 'LOGIN_REQUIRED', 'reason': ht.BOT_CHECK}})

    def test_a_changed_page_stops_and_says_the_script_must_be_updated(self):
        for texts, missing in ((['<html>nothing here</html>'], 'player key'), (['"INNERTUBE_API_KEY":"k"', 'not json'], 'not JSON'),
                               (['"INNERTUBE_API_KEY":"k"', json.dumps(TRACKS), '<transcript></transcript>'], 'held no subtitles'),
                               (['"INNERTUBE_API_KEY":"k"', json.dumps(TRACKS), 'not xml'], 'could not be read')):
            calls, patch = self.answers(*texts)
            with patch, self.assertRaises(ht.YouTubeChanged) as c:
                ht.fetch_one('abc', ['en'])
            self.assertIn(missing, str(c.exception))
            self.assertIn('must be brought up to date', str(c.exception))
            self.assertIn('Do not fetch the subtitles another way', str(c.exception))
        calls, patch = self.answers('<div class="g-recaptcha"></div>')
        with patch, self.assertRaises(ht.IpBlocked):
            ht.fetch_one('abc', ['en'])
        with self.assertRaises(ht.YouTubeChanged):
            ht.subtitle_tracks({'captions': {'playerCaptionsTracklistRenderer': {'captionTracks': [{'languageCode': 'en'}]}}})

    def test_a_subtitle_file_that_defines_entities_is_refused(self):
        bomb = '<?xml version="1.0"?><!DOCTYPE t [<!ENTITY a "aaaa">]><transcript><text start="0">&a;</text></transcript>'
        with self.assertRaises(ht.YouTubeChanged) as c:
            ht.read_subtitles(bomb)
        self.assertIn('defines entities', str(c.exception))

    def test_a_consent_page_is_answered_once_with_its_own_value(self):
        consent = '<form action="https://consent.youtube.com/s"><input name="v" value="cb.2026"></form>'
        opener, jar = ht.youtube_session()
        calls, patch = self.answers(consent, '<html>the page</html>')
        with patch:
            self.assertEqual(ht.video_page(opener, jar, 'abc'), '<html>the page</html>')
        self.assertEqual([(c.name, c.value, c.domain) for c in jar], [('CONSENT', 'YES+cb.2026', '.youtube.com')])
        calls, patch = self.answers(consent, consent)
        with patch, self.assertRaises(ht.YouTubeChanged):
            ht.video_page(*ht.youtube_session(), 'abc')

    def test_too_many_requests_is_a_block_and_the_script_needs_no_package(self):
        import urllib.error
        opener = mock.Mock()
        opener.open.side_effect = urllib.error.HTTPError('u', 429, 'Too Many Requests', {}, None)
        with self.assertRaises(ht.IpBlocked):
            ht.youtube_get(opener, 'https://www.youtube.com/watch?v=abc')
        source = Path(ht.__file__).read_text(encoding='utf-8')
        self.assertNotIn('youtube_transcript_api', source)
        self.assertNotIn('import requests', source)


if __name__ == '__main__':
    unittest.main()
