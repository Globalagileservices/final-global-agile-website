"""GAS preview server: static frontend, owner's DOT lookup, account persistence.

Run python server.py. No third-party packages or live-site writes are required.
"""
import argparse
import hashlib
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict, deque
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT_URL = 'https://script.google.com/macros/s/AKfycbxq81FzoJ_F27hw4codLM8QKp2vTqm3vXKzU1rKEftZ5YHZZruMjuD48D4Df_b44BrCtg/exec'
COOKIE = 'gas_registration'
DOT_RE = re.compile(r'^[0-9]{5,8}$')
EMAIL_RE = re.compile(r'^[^\s@]+@[^\s@]+\.[^\s@]+$')


class ApiError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


def clean(value, limit=500):
    return value.strip()[:limit] if isinstance(value, str) else ''


def lookup_carrier(dot):
    # Same GET-by-DOT Google Apps Script used by the existing website.
    request = urllib.request.Request(SCRIPT_URL + '?dot=' + dot,
                                     headers={'Accept': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            raw = response.read(262145)
        if len(raw) > 262144:
            raise ValueError('Response too large')
        payload = json.loads(raw)
    except (OSError, ValueError, urllib.error.URLError):
        raise ApiError(502, 'The carrier lookup is unavailable. Please try again.') from None
    if not isinstance(payload, dict) or payload.get('success') is not True:
        raise ApiError(404, 'No carrier record was returned for this DOT number.')
    carrier = payload.get('carrier')
    if not isinstance(carrier, dict):
        raise ApiError(502, 'The carrier lookup returned an incomplete record.')
    returned_dot = clean(carrier.get('usdot')) or dot
    name = clean(carrier.get('legalName')) or clean(carrier.get('dba'))
    if returned_dot != dot or not name:
        raise ApiError(502, 'The carrier lookup could not confirm this DOT record.')
    address = ', '.join(filter(None, [clean(carrier.get('address')),
                                    clean(carrier.get('city')),
                                    ' '.join(filter(None, [clean(carrier.get('state')),
                                                           clean(carrier.get('zip'))]))]))
    # Deliberate public-field allowlist: never expose source phone, email,
    # owner details, insurance, or the full Google Script payload.
    return {'dotNumber': dot, 'businessName': name,
            'mcNumber': clean(carrier.get('mcNumber')), 'address': address}


class Application:
    def __init__(self, database, lookup=lookup_carrier):
        self.database, self.lookup = Path(database), lookup
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.limits = defaultdict(deque)
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS accounts (
                    id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE,
                    business_name TEXT NOT NULL, dot_number TEXT NOT NULL,
                    mc_number TEXT NOT NULL, address TEXT NOT NULL,
                    email_verified INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS verifications (
                    token_hash TEXT PRIMARY KEY, record TEXT NOT NULL,
                    expires_at INTEGER NOT NULL, account_id TEXT
                );
            ''')

    def connect(self):
        return sqlite3.connect(self.database, timeout=10)

    def throttle(self, address, operation):
        now = time.monotonic()
        with self.lock:
            # Bound storage even when clients rotate addresses.
            for key in list(self.limits):
                while self.limits[key] and self.limits[key][0] < now - 900:
                    self.limits[key].popleft()
                if not self.limits[key]:
                    del self.limits[key]
            bucket = self.limits[(address, operation)]
            if len(bucket) >= 10:
                raise ApiError(429, 'Too many attempts. Please try again in 15 minutes.')
            bucket.append(now)

    def verify(self, data):
        dot = clean(data.get('dotNumber'), 30)
        if not DOT_RE.fullmatch(dot):
            raise ApiError(400, 'Enter a DOT number containing 5 to 8 digits.')
        # A typed company name is only a hint. Source legal name is authoritative.
        record = self.lookup(dot)
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        with self.connect() as db:
            db.execute('DELETE FROM verifications WHERE expires_at < ?', (int(time.time()),))
            db.execute('INSERT INTO verifications VALUES (?, ?, ?, NULL)',
                       (token_hash, json.dumps(record), int(time.time()) + 900))
        return record, token

    def create_account(self, data, token):
        email = clean(data.get('email'), 320).lower()
        if len(email) > 254 or not EMAIL_RE.fullmatch(email):
            raise ApiError(400, 'Enter a valid email address.')
        if not token or len(token) > 128:
            raise ApiError(403, 'Start carrier verification before creating an account.')
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT record, account_id FROM verifications WHERE token_hash = ? AND expires_at > ?',
                             (token_hash, int(time.time()))).fetchone()
            if row is None:
                raise ApiError(403, 'Your verification expired. Please verify your DOT again.')
            record = json.loads(row[0])
            if row[1]:
                saved = db.execute('SELECT email FROM accounts WHERE id = ?', (row[1],)).fetchone()
                if not saved or saved[0] != email:
                    raise ApiError(409, 'This verification has already been used.')
                return {'created': True, 'emailVerified': False, **record}
            account_id = secrets.token_urlsafe(24)
            try:
                db.execute('INSERT INTO accounts VALUES (?, ?, ?, ?, ?, ?, 0, ?)',
                           (account_id, email, record['businessName'], record['dotNumber'],
                            record['mcNumber'], record['address'], int(time.time())))
            except sqlite3.IntegrityError:
                # Never authenticate an existing email merely from public DOT data.
                raise ApiError(409, 'An account already uses this email. Use a different email or contact support.') from None
            db.execute('UPDATE verifications SET account_id = ? WHERE token_hash = ?',
                       (account_id, token_hash))
        return {'created': True, 'emailVerified': False, **record}


def handler_for(app):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            # Avoid logging submitted data, verification cookies, or source payloads.
            pass

        def send_json(self, status, payload, extra_headers=None):
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            for name, value in (extra_headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urllib.parse.urlsplit(self.path).path
            # Explicit static allowlist prevents database/source file downloads.
            files = {'/': 'index.html', '/index.html': 'index.html',
                     '/verification/': 'verification/index.html',
                     '/verification/index.html': 'verification/index.html',
                     '/assets/verification.css': 'assets/verification.css',
                     '/assets/verification.js': 'assets/verification.js'}
            if path == '/verification':
                self.send_response(308)
                self.send_header('Location', '/verification/')
                self.end_headers()
                return
            name = files.get(path)
            if name is None:
                self.send_json(404, {'error': 'Page not found.'})
                return
            try:
                body = (ROOT / name).read_bytes()
            except OSError:
                self.send_json(404, {'error': 'Page not found.'})
                return
            self.send_response(200)
            types = {'.html': 'text/html', '.css': 'text/css', '.js': 'text/javascript'}
            self.send_header('Content-Type', types[Path(name).suffix] + '; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-cache')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            try:
                self.handle_post()
            except ApiError as error:
                self.send_json(error.status, {'error': error.message})
            except Exception:
                self.send_json(500, {'error': 'We could not save your request. Please try again.'})

        def handle_post(self):
            if self.path not in ('/api/carrier/verify', '/api/carrier/accounts'):
                raise ApiError(404, 'Endpoint not found.')
            # Compare against configured origin, or the exact local server address.
            host = self.headers.get('Host', '')
            origin = self.headers.get('Origin')
            expected = os.environ.get('GAS_PUBLIC_ORIGIN', 'http://' + host).rstrip('/')
            if origin != expected or self.headers.get('Sec-Fetch-Site') == 'cross-site':
                raise ApiError(403, 'Open this form from the website and try again.')
            if self.headers.get_content_type() != 'application/json':
                raise ApiError(415, 'JSON is required.')
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 4096:
                    raise ValueError()
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict):
                    raise ValueError()
            except (ValueError, UnicodeError):
                raise ApiError(400, 'Invalid form data.') from None
            app.throttle(self.client_address[0], self.path)
            if self.path == '/api/carrier/verify':
                record, token = app.verify(data)
                cookie = f'{COOKIE}={token}; Path=/api/carrier/; HttpOnly; SameSite=Strict; Max-Age=900'
                if expected.startswith('https://'):
                    cookie += '; Secure'
                self.send_json(200, {'carrier': record}, {'Set-Cookie': cookie})
            else:
                jar = cookies.SimpleCookie()
                try:
                    jar.load(self.headers.get('Cookie', ''))
                except cookies.CookieError:
                    raise ApiError(403, 'Please verify your DOT again.') from None
                token = jar[COOKIE].value if COOKIE in jar else ''
                result = app.create_account(data, token)
                self.send_json(201, result)
    return Handler


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Run the GAS frontend and registration backend')
    parser.add_argument('--port', type=int, default=8080)
    parser.add_argument('--bind', default='127.0.0.1')
    args = parser.parse_args()
    database = os.environ.get('GAS_DATABASE_PATH', str(ROOT / '.gas-data' / 'gas.sqlite3'))
    app = Application(database)
    server = ThreadingHTTPServer((args.bind, args.port), handler_for(app))
    print(f'Global Agile Services: http://{args.bind}:{args.port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
