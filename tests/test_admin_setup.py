import tempfile
import unittest
from pathlib import Path
from server import Application, ApiError
from auth_support import EmailUnavailable
from manage_admin import create_admin_account, promote_existing


class AdminSetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.sent = []
        def forbidden_lookup(dot):
            raise AssertionError('Admin setup must not require a carrier DOT lookup')
        self.app = Application(Path(self.temp.name)/'db.sqlite3', forbidden_lookup,
                               lambda email, code: self.sent.append((email, code)))
        self.email = 'admin@example.com'
        self.password = 'Secure-admin-password-123'

    def tearDown(self):
        self.temp.cleanup()

    def test_new_admin_without_carrier_registration(self):
        def read_code():
            with self.app.connect() as db:
                self.assertEqual(db.execute('SELECT count(*) FROM accounts').fetchone()[0], 0)
            return self.sent[-1][1]
        create_admin_account(self.app, self.email, self.password, read_code)
        user, token = self.app.sign_in({'email': self.email, 'password': self.password})
        self.assertEqual(user['role'], 'admin')
        self.assertEqual(user['redirect'], '/admin/')
        self.assertEqual(user['dotNumber'], '')
        with self.app.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM pending_signups').fetchone()[0], 0)

    def test_bad_codes_do_not_create_admin(self):
        def read_wrong():
            return '000000' if self.sent[-1][1] != '000000' else '999999'
        with self.assertRaises(ApiError):
            create_admin_account(self.app, self.email, self.password, read_wrong)
        with self.app.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM accounts').fetchone()[0], 0)

    def test_failed_delivery_does_not_create_admin(self):
        def fail(email, code):
            raise EmailUnavailable('No sender')
        self.app.send_code = fail
        with self.assertRaises(ApiError):
            create_admin_account(self.app, self.email, self.password, lambda: '000000')
        with self.app.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM accounts').fetchone()[0], 0)
            self.assertEqual(db.execute('SELECT count(*) FROM verifications').fetchone()[0], 0)

    def test_existing_verified_promotion_and_session_revocation(self):
        create_admin_account(self.app, self.email, self.password, lambda: self.sent[-1][1])
        _, token = self.app.sign_in({'email': self.email, 'password': self.password})
        self.assertTrue(promote_existing(self.app, self.email))
        with self.assertRaises(ApiError):
            self.app.current_account(token)
        self.assertFalse(promote_existing(self.app, 'missing@example.com'))

    def test_weak_password_rejected_without_email(self):
        with self.assertRaises(ApiError):
            create_admin_account(self.app, self.email, 'short', lambda: '000000')
        self.assertEqual(self.sent, [])


if __name__ == '__main__':
    unittest.main()
