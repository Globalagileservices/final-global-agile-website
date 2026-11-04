import http.client
import json
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from auth_support import check_password, EmailUnavailable

import server


class RegistrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.calls = []
        self.sent = []
        self.password = "Testing!Password!123"
        self.record = {'businessName': 'Example Carrier LLC', 'dotNumber': '1234567',
                       'mcNumber': 'MC123456', 'address': '10 Main St, Austin, TX 78701'}

        def lookup(dot):
            self.calls.append(dot)
            return dict(self.record, dotNumber=dot)

        self.app = server.Application(Path(self.temp.name) / 'test.sqlite3', lookup, lambda email, code: self.sent.append((email, code)))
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
        response_headers = dict(response.getheaders())
        response_headers['_cookies'] = [value for name, value in response.getheaders() if name.lower() == 'set-cookie']
        result = response.status, body, response_headers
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
                                      {'email': 'owner@example.com', 'password': self.password, 'businessName': 'FORGED',
                                       'dotNumber': '9999999'}, cookie)
        self.assertEqual(status, 202)
        self.assertTrue(json.loads(body)['pending'])
        with self.app.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM accounts').fetchone()[0], 0)
            encoded, digest = db.execute('SELECT password_hash, code_hash FROM pending_signups').fetchone()
        self.assertNotIn(self.password, encoded)
        self.assertNotEqual(digest, self.sent[-1][1])
        self.assertTrue(check_password(self.password, encoded))
        self.assertFalse(check_password('wrong-password', encoded))
        status, body, headers = self.request('/api/carrier/confirm-email', {'code': self.sent[-1][1]}, cookie)
        self.assertEqual(status, 201)
        self.assertTrue(json.loads(body)['emailVerified'])
        with self.app.connect() as db:
            row = db.execute('SELECT business_name, dot_number, email, email_verified FROM accounts').fetchone()
        self.assertEqual(row, ('Example Carrier LLC', '1234567', 'owner@example.com', 1))
        self.assertEqual(self.calls, ['1234567'])

    def test_cannot_create_account_without_verification(self):
        self.assertEqual(self.request('/api/carrier/accounts', {'email': 'owner@example.com', 'password': self.password})[0], 403)

    def test_invalid_dot_does_not_call_script(self):
        self.assertEqual(self.request('/api/carrier/verify', {'dotNumber': 'bad'})[0], 400)
        self.assertEqual(self.calls, [])

    def test_expired_and_tampered_cookies_rejected(self):
        _, cookie = self.verify()
        self.assertEqual(self.request('/api/carrier/accounts', {'email': 'owner@example.com', 'password': self.password}, cookie+'bad')[0], 403)
        with self.app.connect() as db:
            db.execute('UPDATE verifications SET expires_at = ?', (int(time.time())-1,))
        self.assertEqual(self.request('/api/carrier/accounts', {'email': 'owner@example.com', 'password': self.password}, cookie)[0], 403)

    def test_duplicate_request_idempotent_but_existing_email_not_claimed(self):
        _, cookie = self.verify()
        payload = {'email': 'owner@example.com', 'password': self.password}
        self.assertEqual(self.request('/api/carrier/accounts', payload, cookie)[0], 202)
        self.assertEqual(self.request('/api/carrier/accounts', payload, cookie)[0], 202)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.request('/api/carrier/confirm-email', {'code': self.sent[-1][1]}, cookie)[0], 201)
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

    def start_pending(self):
        _, cookie = self.verify()
        status, body, _ = self.request('/api/carrier/accounts', {'email': 'owner@example.com', 'password': self.password}, cookie)
        self.assertEqual(status, 202)
        self.assertNotIn(self.sent[-1][1], body.decode())
        return cookie

    def test_missing_or_weak_password_rejected(self):
        _, cookie = self.verify()
        for payload in [{'email': 'owner@example.com'}, {'email': 'owner@example.com', 'password': 'short'}]:
            self.assertEqual(self.request('/api/carrier/accounts', payload, cookie)[0], 400)
        self.assertEqual(self.sent, [])

    def test_session_requires_confirmed_code_and_replay_is_rejected(self):
        cookie = self.start_pending()
        self.assertEqual(self.request('/api/carrier/me', cookie=cookie)[0], 401)
        status, body, headers = self.request('/api/carrier/confirm-email', {'code': self.sent[-1][1]}, cookie)
        self.assertEqual(status, 201)
        session_cookie = next(value for value in headers['_cookies'] if value.startswith('gas_session='))
        self.assertIn('HttpOnly', session_cookie)
        self.assertIn('SameSite=Strict', session_cookie)
        self.assertEqual(self.request('/api/carrier/me', cookie=session_cookie.split(';')[0])[0], 200)
        self.assertNotIn(self.password, body.decode())
        self.assertEqual(self.request('/api/carrier/confirm-email', {'code': self.sent[-1][1]}, cookie)[0], 403)

    def test_wrong_codes_lock_after_five_attempts(self):
        cookie = self.start_pending()
        correct = self.sent[-1][1]
        wrong = '000000' if correct != '000000' else '999999'
        for _ in range(5):
            self.assertEqual(self.request('/api/carrier/confirm-email', {'code': wrong}, cookie)[0], 400)
        self.assertEqual(self.request('/api/carrier/confirm-email', {'code': correct}, cookie)[0], 429)
        with self.app.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM accounts').fetchone()[0], 0)

    def test_expired_code_and_resend_invalidates_old_code(self):
        cookie = self.start_pending()
        old = self.sent[-1][1]
        self.assertEqual(self.request('/api/carrier/resend-code', {}, cookie)[0], 429)
        with self.app.connect() as db:
            db.execute('UPDATE pending_signups SET expires_at=?, last_sent=?', (int(time.time())-1, int(time.time())-61))
            db.execute('UPDATE email_sends SET sent_at=?', (int(time.time())-61,))
        self.assertEqual(self.request('/api/carrier/confirm-email', {'code': old}, cookie)[0], 410)
        new_code = '111111' if old != '111111' else '222222'
        with patch('server.secrets.randbelow', return_value=int(new_code)):
            self.assertEqual(self.request('/api/carrier/resend-code', {}, cookie)[0], 202)
        self.assertEqual(self.request('/api/carrier/confirm-email', {'code': old}, cookie)[0], 400)
        self.assertEqual(self.request('/api/carrier/confirm-email', {'code': new_code}, cookie)[0], 201)

    def test_delivery_failure_does_not_claim_code_sent_or_create_account(self):
        _, cookie = self.verify()
        def fail(email, code):
            raise EmailUnavailable('Email is not configured')
        self.app.send_code = fail
        self.assertEqual(self.request('/api/carrier/accounts', {'email': 'owner@example.com', 'password': self.password}, cookie)[0], 503)
        with self.app.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM accounts').fetchone()[0], 0)
            self.assertEqual(db.execute('SELECT count(*) FROM pending_signups').fetchone()[0], 0)

    def test_no_sender_configuration_fails_closed(self):
        from auth_support import send_verification_code
        with patch.dict('os.environ', {}, clear=True), patch('auth_support.Path.read_text', side_effect=FileNotFoundError):
            with self.assertRaises(EmailUnavailable):
                send_verification_code('owner@example.com', '123456')

    def test_verified_session_and_legacy_database_migration(self):
        record, token = self.app.verify({'dotNumber': '1234567'})
        with self.app.connect() as db:
            db.execute('INSERT INTO accounts (id,email,business_name,dot_number,mc_number,address,email_verified,created_at) VALUES (?,?,?,?,?,?,0,?)',
                       ('legacy', 'owner@example.com', 'Legacy', '1234567', '', '', int(time.time())))
        self.app.create_account({'email': 'owner@example.com', 'password': self.password}, token)
        result, session = self.app.confirm_email({'code': self.sent[-1][1]}, token)
        self.assertTrue(result['emailVerified'])
        self.assertTrue(self.app.current_account(session)['emailVerified'])
        with self.app.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM accounts').fetchone()[0], 1)
            self.assertTrue(check_password(self.password, db.execute('SELECT password_hash FROM accounts').fetchone()[0]))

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
