"""Media integration checks without opening network sockets."""
import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import ROOT, handler_for


class HeroMediaTests(unittest.TestCase):
    def test_corrected_truck_image_is_served_to_the_hero(self):
        path = '/assets/hero-truck-transparent.png'
        headers, body = self.request(path)
        self.assertEqual(headers['status'], 200)
        self.assertEqual(headers['Content-Type'], 'image/png')
        self.assertEqual(headers['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(int(headers['Content-Length']), len(body))
        self.assertEqual(body, (ROOT / path.lstrip('/')).read_bytes())
        self.assertTrue(body.startswith(b'\x89PNG\r\n\x1a\n'))
        self.assertEqual(body[25], 6, 'Truck PNG must include its alpha channel')
        html = self.request('/')[1].decode()
        self.assertIn('href="' + path + '"', html)
        # Adding one image must not make other project files downloadable.
        for blocked in ['/server.py', '/assets/../../server.py',
                        '/assets/missing.png', '/.gas-data/gas.sqlite3']:
            self.assertEqual(self.request(blocked)[0]['status'], 404)

    def test_sequence_script_and_original_footage_are_available(self):
        headers, body = self.request('/assets/hero-sequence.js')
        self.assertEqual(headers['status'], 200)
        self.assertEqual(headers['Content-Type'], 'text/javascript; charset=utf-8')
        self.assertIn(b'function poseAt', body)
        html = self.request('/')[1].decode()
        self.assertIn('<video id="handling"', html)
        self.assertNotIn('foreignObject', html)
        self.assertIn('src="/assets/hero-truck-blue-orange.mp4"', html)
        self.assertIn('src="/assets/hero-sequence.js"', html)
        self.assertIn('id="footage-clip"', html)
        self.assertIn('id="truck-pose"', html)

    def request(self, path, byte_range=None):
        handler = handler_for(None).__new__(handler_for(None))
        handler.path = path
        handler.headers = {'Range': byte_range} if byte_range else {}
        handler.wfile = io.BytesIO()
        headers = {}
        handler.send_response = lambda status: headers.update(status=status)
        handler.send_header = lambda key, value: headers.update({key: value})
        handler.end_headers = lambda: None
        handler.do_GET()
        return headers, handler.wfile.getvalue()

    def test_video_has_correct_type_and_accepts_seek_ranges(self):
        path = '/assets/hero-truck-blue-orange.mp4'
        original = (ROOT / path.lstrip('/')).read_bytes()
        headers, body = self.request(path)
        self.assertEqual(headers['status'], 200)
        self.assertEqual(headers['Content-Type'], 'video/mp4')
        self.assertEqual(body, original)
        for request, start, end in [('bytes=0-99', 0, 99),
                                    ('bytes=-50', len(original)-50, len(original)-1),
                                    ('bytes=500-', 500, len(original)-1)]:
            headers, body = self.request(path, request)
            self.assertEqual(headers['status'], 206)
            self.assertEqual(headers['Content-Range'], f'bytes {start}-{end}/{len(original)}')
            self.assertEqual(body, original[start:end+1])

    def test_invalid_seek_ranges_are_rejected(self):
        for value in ['bytes=999999999-', 'bytes=10-2', 'bytes=-0', 'bytes=0-1,3-4']:
            headers, body = self.request('/assets/hero-truck-blue-orange.mp4', value)
            self.assertEqual(headers['status'], 416)
            self.assertEqual(body, b'')

    def test_poster_and_existing_page_still_load(self):
        for path, content_type in [('/assets/hero-truck-blue-orange-poster.jpg', 'image/jpeg'),
                                   ('/', 'text/html; charset=utf-8')]:
            headers, body = self.request(path)
            self.assertEqual(headers['status'], 200)
            self.assertEqual(headers['Content-Type'], content_type)
            self.assertTrue(body)
        self.assertEqual(self.request('/assets/../../server.py')[0]['status'], 404)


if __name__ == '__main__':
    unittest.main()

