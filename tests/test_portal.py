import json
import time
import unittest
import test_registration as registration


class PortalTests(unittest.TestCase):
    setUp = registration.RegistrationTests.setUp
    tearDown = registration.RegistrationTests.tearDown
    request = registration.RegistrationTests.request

    def create_verified(self):
        _, proof = self.app.verify({'dotNumber': '1234567'})
        self.app.create_account({'email': 'owner@example.com', 'password': self.password}, proof)
        self.app.confirm_email({'code': self.sent[-1][1]}, proof)

    def login(self, **extra):
        return self.request('/api/auth/login', {'email': 'owner@example.com', 'password': self.password, **extra})

    def cookie(self, headers):
        return next(value for value in headers['_cookies'] if value.startswith('gas_session=')).split(';')[0]

    def test_carrier_login_and_admin_page_is_not_accessible(self):
        self.create_verified()
        status, body, headers = self.login(role='admin')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['redirect'], '/carrier/')
        cookie = self.cookie(headers)
        self.assertEqual(self.request('/carrier/', cookie=cookie)[0], 200)
        status, _, headers = self.request('/admin/', cookie=cookie)
        self.assertEqual(status, 303)
        self.assertEqual(headers['Location'], '/carrier/')

    def test_admin_email_role_opens_admin_portal(self):
        self.create_verified()
        with self.app.connect() as db:
            db.execute("UPDATE accounts SET role='admin' WHERE email=?", ('owner@example.com',))
        status, body, headers = self.login()
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['redirect'], '/admin/')
        cookie = self.cookie(headers)
        self.assertEqual(self.request('/admin/', cookie=cookie)[0], 200)
        self.assertEqual(json.loads(self.request('/api/auth/me', cookie=cookie)[1])['role'], 'admin')

    def test_password_and_email_verification_are_required(self):
        self.create_verified()
        self.assertEqual(self.login(password='wrong')[0], 401)
        self.assertEqual(self.login(email='unknown@example.com')[0], 401)
        with self.app.connect() as db:
            db.execute('UPDATE accounts SET email_verified=0')
        self.assertEqual(self.login()[0], 401)

    def test_signout_revokes_session(self):
        self.create_verified()
        cookie = self.cookie(self.login()[2])
        self.assertEqual(self.request('/api/auth/logout', {}, cookie)[0], 200)
        self.assertEqual(self.request('/api/auth/me', cookie=cookie)[0], 401)
        self.assertEqual(self.request('/admin/', cookie=cookie)[2]['Location'], '/sign-in/')

    def test_anonymous_portals_and_expired_session(self):
        self.assertEqual(self.request('/admin/')[2]['Location'], '/sign-in/')
        self.assertEqual(self.request('/carrier/')[2]['Location'], '/sign-in/')
        self.create_verified()
        cookie = self.cookie(self.login()[2])
        with self.app.connect() as db:
            db.execute('UPDATE sessions SET expires_at=?', (int(time.time())-1,))
        self.assertEqual(self.request('/api/auth/me', cookie=cookie)[0], 401)
        for private in ['/manage_admin.py', '/auth_support.py']:
            self.assertEqual(self.request(private)[0], 404)

    def test_login_rejects_cross_site_requests(self):
        self.create_verified()
        self.assertEqual(self.request('/api/auth/login', {'email': 'owner@example.com', 'password': self.password}, origin='https://other.example')[0], 403)


if __name__ == '__main__':
    unittest.main()
