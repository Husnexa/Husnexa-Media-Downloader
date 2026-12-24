import json
import unittest
from urllib.parse import quote

import yt_dlp

import downloader
import husnexa_extractors as hx


class SnapchatLinks(unittest.TestCase):
    def test_link_kinds(self):
        self.assertTrue(hx.is_snapchat_profile('https://www.snapchat.com/@mrbeast'))
        self.assertTrue(hx.is_snapchat_profile('https://www.snapchat.com/add/someone'))
        self.assertFalse(hx.is_snapchat_profile('https://www.snapchat.com/@a/spotlight/W7_x'))
        self.assertTrue(downloader.is_playlist_url('https://www.snapchat.com/@mrbeast'))
        self.assertEqual(hx.pick_ie_key('https://www.snapchat.com/t/abc'), 'Snapchat')
        self.assertEqual(hx.pick_ie_key('https://cf-st.sc-cdn.net/d/abc.27.IRZXSOY'), 'Snapchat')
        self.assertIsNone(hx.pick_ie_key('https://www.youtube.com/watch?v=x'))

    def test_watermarked_rendition_is_swapped(self):
        shared = 'https://bolt-gcdn.sc-cdn.net/y/QkiriG8D2AFACkzg56EVn.27.IRZXSOY?mo=abc&uc=46'
        self.assertEqual(hx.clean_rendition_url(shared),
                         'https://bolt-gcdn.sc-cdn.net/y/QkiriG8D2AFACkzg56EVn.1034.IRZXSOY')
        self.assertIsNone(hx.clean_rendition_url('https://cf-st.sc-cdn.net/d/abc.1034.IRZXSOY?mo=x'))
        self.assertIsNone(hx.clean_rendition_url('https://cf-st.sc-cdn.net/d/abc.1322.IRZXSOY?mo=x'))


class SnapchatProfile(unittest.TestCase):
    """Profiles on Snapchat's current pages, whose data comes in pieces of JSON rows."""

    CDN = 'https://cf-st.sc-cdn.net/d/'
    URL = 'https://www.snapchat.com/@someone'

    def _page(self, rows, videos=()):
        text = '\n'.join(f'{key}:{json.dumps(value)}' for key, value in rows.items()) + '\n'
        half = len(text) // 2
        pushes = ''.join(f'<script>self.__next_f.push([1,{json.dumps(part)}])</script>'
                         for part in (text[:half], text[half:]))
        listed = [{'@type': 'ProfilePage', 'mainEntity': {'name': 'Some One'}}]
        listed += [{'@type': 'VideoObject', 'contentUrl': url} for url in videos]
        return ''.join(f'<script type="application/ld+json">{json.dumps(x)}</script>' for x in listed) + pushes

    def _list(self, page):
        ie = hx.HusnexaSnapchatIE(yt_dlp.YoutubeDL({'quiet': True}))
        return ie._profile_page(page, self.URL)['entries']

    def test_story_highlights_and_spotlight(self):
        def snaps(*names):
            return {'kind': 'story', 'title': 'Trip "1"', 'sequence': {'items': [
                {'kind': 'image' if n.startswith('photo') else 'video', 'src': f'{self.CDN}{n}.1322.IRZXSOY?mo=a'}
                for n in names]}}
        spot = {'kind': 'spotlight', 'video': {'videoUrl': self.CDN + 'spotlight00.27.IRZXSOY?mo=a'}}
        again = {'kind': 'spotlight', 'video': {'videoUrl': self.CDN + 'highlight01.27.IRZXSOY?mo=a'}}
        entries = self._list(self._page({
            '1a': [['$', 'x', None, {'entry': {'playback': snaps('livestory01', 'photostory1')}}]],
            '2b': {'items': [
                {'tile': {'href': '/@Someone/spotlight/y'}, 'postedAtMs': '1753625462762', 'playback': spot},
                {'tile': {'contentType': 'story'}, 'playback': snaps('highlight01', 'highlight02')},
                {'tile': {'contentType': 'spotlight'}, 'playback': again},
                {'tile': {'contentType': 'story'}},
                {'tile': {'href': '/@else/spotlight/x'}, 'playback': {'video': {'videoUrl': self.CDN + 'otherperson.27.IRZXSOY'}}},
                {'tile': {'contentType': 'live_story'}, 'playback': '$1a:0:props:entry:playback'}]},
        }))
        self.assertEqual([e['title'] for e in entries], [
            'Some One · Story 1', 'Some One · Spotlight 2', 'Some One · Trip "1" 3', 'Some One · Trip "1" 4'])
        self.assertEqual(entries[1]['timestamp'], 1753625462)

    def test_falls_back_to_the_listed_videos(self):
        entries = self._list(self._page({'1': {}}, [self.CDN + 'listedvideo.27.IRZXSOY?mo=a']))
        self.assertEqual(len(entries), 1)

    def test_refused_link_is_not_called_a_network_problem(self):
        self.assertEqual(downloader.friendly_error(Exception('ERROR: [Snapchat] ' + hx.REFUSED)), hx.REFUSED)

    def test_no_videos_says_so(self):
        with self.assertRaisesRegex(Exception, 'no public videos'):
            self._list(self._page({'1': {}}))

    def test_profile_video_keeps_its_name(self):
        url = self.CDN + 'highlight01.1322.IRZXSOY?mo=a#' + quote('Some One · Story 1')
        info = hx.HusnexaSnapchatIE(yt_dlp.YoutubeDL({'quiet': True}))._real_extract(url)
        self.assertEqual(info['title'], 'Some One · Story 1')
        self.assertNotIn('#', info['formats'][0]['url'])
