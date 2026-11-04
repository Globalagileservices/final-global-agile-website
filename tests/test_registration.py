import http.client
import json
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import server


class RegistrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.calls = []
        self.record = {'businessName': 'Example Carrier LLC', 'dotNumber': '1234567',
                       'mcNumber': 'MC123456', 'address': '10 Main St, Austin, TX 78701'}

        def lookup(dot):
            self.calls.append(dot)
            return dict(self.record, dotNumber=dot)

        self.app = server.Application(Path(self.temp.name) / 'test.sqlite3', lookup)
        self.http = ThreadingHTTPServer(('127.0.0.1', 0), server.handler_for(self.app))
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.host = '127.0.0.1:' + str(self.http.server_port)

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        self.temp.cleanup()

    def request(self, path, payload=None, cookie=None, origin=None):
        client = http.client.HTTPConnection(self.host)
        headers = {'Origin': origin or 'http://' + self.host, 'Content-Type': 'application/json'}
        if cookie:
            headers['Cookie'] = cookie
        client.request('POST' if payload is not None else 'GET', path,
                       body=json.dumps(payload) if payload is not None else None, headers=headers)
        response = client.getresponse()
        body = response.read()
        result = response.status, body, dict(response.getheaders())
        client.close()
        return result

    def verify(self):
        status, body, headers = self.request('/api/carrier/verify',
                                             {'dotNumber': '1234567', 'companyName': 'Typed name'})
        self.assertEqual(status, 200)
        return json.loads(body), headers['Set-Cookie'].split(';')[0]

    def test_success_saved_and_autofill_is_not_client_controlled(self):
        result, cookie = self.verify()
        self.assertEqual(result['carrier'], self.record)
        status, body, _ = self.request('/api/carrier/accounts',
                                      {'email': 'owner@example.com', 'businessName': 'FORGED',
                                       'dotNumber': '9999999'}, cookie)
        self.assertEqual(status, 201)
        self.assertFalse(json.loads(body)['emailVerified'])
        with self.app.connect() as db:
            row = db.execute('SELECT business_name, dot_number, email, email_verified FROM accounts').fetchone()
        self.assertEqual(row, ('Example Carrier LLC', '1234567', 'owner@example.com', 0))
        self.assertEqual(self.calls, ['1234567'])

    def test_cannot_create_account_without_verification(self):
        self.assertEqual(self.request('/api/carrier/accounts', {'email': 'owner@example.com'})[0], 403)

    def test_invalid_dot_does_not_call_script(self):
        self.assertEqual(self.request('/api/carrier/verify', {'dotNumber': 'bad'})[0], 400)
        self.assertEqual(self.calls, [])

    def test_expired_and_tampered_cookies_rejected(self):
        _, cookie = self.verify()
        self.assertEqual(self.request('/api/carrier/accounts', {'email': 'owner@example.com'}, cookie+'bad')[0], 403)
        with self.app.connect() as db:
            db.execute('UPDATE verifications SET expires_at = ?', (int(time.time())-1,))
        self.assertEqual(self.request('/api/carrier/accounts', {'email': 'owner@example.com'}, cookie)[0], 403)

    def test_duplicate_request_idempotent_but_existing_email_not_claimed(self):
        _, cookie = self.verify()
        payload = {'email': 'owner@example.com'}
        self.assertEqual(self.request('/api/carrier/accounts', payload, cookie)[0], 201)
        self.assertEqual(self.request('/api/carrier/accounts', payload, cookie)[0], 201)
        _, other_cookie = self.verify()
        self.assertEqual(self.request('/api/carrier/accounts', payload, other_cookie)[0], 409)
        with self.app.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM accounts').fetchone()[0], 1)

    def test_cross_origin_and_source_downloads_rejected(self):
        self.assertEqual(self.request('/api/carrier/verify', {'dotNumber': '1234567'}, origin='https://other.example')[0], 403)
        for path in ['/server.py', '/.gas-data/gas.sqlite3', '/../server.py']:
            self.assertEqual(self.request(path)[0], 404)
        self.assertEqual(self.request('/verification/')[0], 200)

    def test_upstream_failure_does_not_create_verification(self):
        def fail(dot):
            raise server.ApiError(502, 'Lookup unavailable')
        self.app.lookup = fail
        self.assertEqual(self.request('/api/carrier/verify', {'dotNumber': '1234567'})[0], 502)
        with self.app.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM verifications').fetchone()[0], 0)

    def test_public_field_allowlist_and_dot_only_script_request(self):
        payload = {'success': True, 'carrier': {'usdot': '1234567', 'legalName': 'Example Carrier LLC',
                   'mcNumber': 'MC123456', 'address': '10 Main St', 'city': 'Austin', 'state': 'TX',
                   'zip': '78701', 'email': 'private@example.com', 'phone': 'private', 'ownerName': 'private'}}
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, size): return json.dumps(payload).encode()
        with patch('server.urllib.request.urlopen', return_value=Response()) as request:
            result = server.lookup_carrier('1234567')
        self.assertEqual(result, self.record)
        self.assertEqual(request.call_args.args[0].full_url, server.SCRIPT_URL+'?dot=1234567')

    def test_missing_name_or_mismatched_dot_fails_closed(self):
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, size): return b'{"success": true, "carrier": {"usdot": "9999999", "legalName": "Other"}}'
        with patch('server.urllib.request.urlopen', return_value=Response()):
            with self.assertRaises(server.ApiError):
                server.lookup_carrier('1234567')


if __name__ == '__main__':
    unittest.main()
