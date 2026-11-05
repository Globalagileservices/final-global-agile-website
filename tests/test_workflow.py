"""Approved workflow integration and protected hero boundary checks."""
import hashlib
import re
import unittest
from html.parser import HTMLParser

import test_hero_media as media
from server import ROOT


class PageStructure(HTMLParser):
    def __init__(self):
        super().__init__()
        self.elements = []

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))


class WorkflowIntegrationTests(unittest.TestCase):
    request = media.HeroMediaTests.request

    def test_duplicate_grid_is_replaced_after_hero_and_before_pricing(self):
        html = (ROOT / 'index.html').read_text()
        page = PageStructure()
        page.feed(html)
        classes = [attrs.get('class', '').split() for _, attrs in page.elements]
        self.assertEqual(sum('card' in tokens for tokens in classes), 9)
        self.assertEqual(sum('gas-document' in tokens for tokens in classes), 8)
        self.assertFalse(any('service-tile' in tokens or 'service-grid' in tokens for tokens in classes))
        self.assertEqual(sum(attrs.get('id') == 'services' for _, attrs in page.elements), 1)
        self.assertLess(html.index('</main>'), html.index('id="services"'))
        self.assertLess(html.index('id="services"'), html.index('id="fees"'))
        self.assertEqual(sum(tag == 'footer' for tag, _ in page.elements), 1)
        self.assertNotIn('Next step', html)
        self.assertNotIn('gas-previous', html)
        self.assertNotIn('gas-scroll-hint', html)

    def test_working_hero_and_its_media_are_unchanged(self):
        html = (ROOT / 'index.html').read_text()
        hero = html[html.index('<main class="track"'):html.index('</main>') + len('</main>')]
        # Known-good checkpoint 7e536ea, confirmed by the owner on Android.
        self.assertEqual(hashlib.sha256(hero.encode()).hexdigest(), 'c0f5595a68f675f95d0b75f24dea793b30544dcc07e14211123f9d0a7ca3945f')
        protected = {
            # Mobile road anchoring approved separately; source poses/media stay protected.
            'assets/hero-sequence.js': '6eca813065b09ec61d7f8e40ebdbf65446e0ce2d',
            'assets/hero-truck-blue-orange.mp4': 'ef8ea4c8a92a45a7c8015932145a70eed08acd18',
            'assets/hero-truck-blue-orange-poster.jpg': '54887c1f74de3a3b6cfe054abf0836bdc47b438e',
            'assets/hero-truck-transparent.png': '9534fd7cd01e6f22ff77068aaf1a52c53d18cb9d',
        }
        for path, expected in protected.items():
            data = (ROOT / path).read_bytes()
            actual = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
            self.assertEqual(actual, expected, path)

    def test_workflow_assets_are_served_with_the_correct_types(self):
        for path, mime in [('/assets/workflow.css', 'text/css; charset=utf-8'), ('/assets/workflow.js', 'text/javascript; charset=utf-8')]:
            headers, body = self.request(path + '?v=workflow')
            self.assertEqual(headers['status'], 200)
            self.assertEqual(headers['Content-Type'], mime)
            self.assertEqual(body, (ROOT / path.lstrip('/')).read_bytes())
            self.assertEqual(headers['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(self.request('/assets/../server.py')[0]['status'], 404)

    def test_styles_are_scoped_and_native_scroll_has_no_global_reset(self):
        css = (ROOT / 'assets/workflow.css').read_text()
        css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
        for selector in re.findall(r'([^{}]+)\{', css):
            if selector.strip().startswith('@media'):
                continue
            for part in selector.split(','):
                self.assertTrue(part.strip().startswith('#gas-workflow-preview'), part)
        self.assertIn('color:#080808', css)
        self.assertNotIn('@font-face', css)
        script = (ROOT / 'assets/workflow.js').read_text()
        self.assertNotIn('scrollTo(', script)
        self.assertNotIn('scrollRestoration', script)
        self.assertNotIn('preventDefault', script)
        self.assertNotIn("addEventListener('wheel'", script)
        self.assertNotIn("addEventListener('touchmove'", script)


if __name__ == '__main__':
    unittest.main()
