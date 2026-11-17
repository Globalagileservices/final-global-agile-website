"""GAS preview server: static frontend, owner's DOT lookup, account persistence.

Run python server.py. No third-party packages or live-site writes are required.
"""
import argparse
import hashlib
import hmac
import ipaddress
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
from auth_support import (EmailUnavailable, check_password, code_digest,
                          hash_password, send_verification_code, send_text_email)
from admin_backend import AdminBackend, AdminError
from configure_email import GMAIL_SENDER

def acceptance_client_ip(peer, headers):
    """Ignore forwarded addresses unless the immediate proxy is explicitly trusted."""
    try:
        remote = ipaddress.ip_address(peer)
        networks = [ipaddress.ip_network(value.strip()) for value in os.environ.get('GAS_TRUSTED_PROXY_CIDRS', '').split(',') if value.strip()]
        if not any(remote in network for network in networks):
            return str(remote)
        header = os.environ.get('GAS_CLIENT_IP_HEADER', 'X-Forwarded-For')
        if header.lower() not in ('x-forwarded-for', 'cf-connecting-ip'):
            return str(remote)
        raw = headers.get(header, '')
        if not raw or len(raw) > 2048:
            return str(remote)
        chain = [ipaddress.ip_address(value.strip()) for value in raw.split(',')]
        if header.lower() == 'cf-connecting-ip':
            return str(chain[0]) if len(chain) == 1 else str(remote)
        chain.append(remote)
        while len(chain) > 1 and any(chain[-1] in network for network in networks):
            chain.pop()
        return str(chain[-1])
    except ValueError:
        return peer


ROOT = Path(__file__).resolve().parent
SCRIPT_URL = 'https://script.google.com/macros/s/AKfycbxq81FzoJ_F27hw4codLM8QKp2vTqm3vXKzU1rKEftZ5YHZZruMjuD48D4Df_b44BrCtg/exec'
COOKIE = 'gas_registration'
SESSION_COOKIE = 'gas_session'
DOT_RE = re.compile(r'^[0-9]{5,8}$')
EMAIL_RE = re.compile(r'^[^\s@]+@[^\s@]+\.[^\s@]+$')


class ApiError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


def clean(value, limit=500):
    return value.strip()[:limit] if isinstance(value, str) else ''


def lookup_carrier(dot, admin=False):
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
    record = {'dotNumber': dot, 'businessName': name,
              'mcNumber': clean(carrier.get('mcNumber')), 'address': address}
    if admin:
        record.update({key: clean(carrier.get(key)) for key in ('phone','email','dotStatus','authorityStatus')})
    return record


class Application(AdminBackend):
    def __init__(self, database, lookup=lookup_carrier, send_code=send_verification_code, admin_lookup=None, send_notice=send_text_email):
        self.database, self.lookup = Path(database), lookup
        self.send_code = send_code
        self.admin_lookup = admin_lookup or (lambda dot: lookup_carrier(dot, admin=True))
        self.send_notice = send_notice
        self.notification_email = os.environ.get('GAS_NOTIFICATION_EMAIL', 'boltandbeamconnect@gmail.com')
        self.database.parent.mkdir(parents=True, exist_ok=True)
        key_path = self.database.parent / 'auth.key'
        try:
            fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, 'wb') as key:
                key.write(secrets.token_bytes(32))
        self.secret = key_path.read_bytes()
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
                CREATE TABLE IF NOT EXISTS pending_signups (
                    token_hash TEXT PRIMARY KEY, email TEXT NOT NULL,
                    password_hash TEXT NOT NULL, code_hash TEXT NOT NULL,
                    expires_at INTEGER NOT NULL, attempts INTEGER NOT NULL,
                    last_sent INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS email_sends (email TEXT NOT NULL, sent_at INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY, account_id TEXT NOT NULL,
                    expires_at INTEGER NOT NULL
                );
            ''')
            if 'password_hash' not in {row[1] for row in db.execute('PRAGMA table_info(accounts)')}:
                db.execute('ALTER TABLE accounts ADD COLUMN password_hash TEXT')
            if 'role' not in {row[1] for row in db.execute('PRAGMA table_info(accounts)')}:
                db.execute("ALTER TABLE accounts ADD COLUMN role TEXT NOT NULL DEFAULT 'carrier'")
        self.admin_initialize()

    def connect(self):
        return sqlite3.connect(self.database, timeout=10)

    def throttle(self, address, operation, limit=10):
        now = time.monotonic()
        with self.lock:
            # Bound storage even when clients rotate addresses.
            for key in list(self.limits):
                while self.limits[key] and self.limits[key][0] < now - 900:
                    self.limits[key].popleft()
                if not self.limits[key]:
                    del self.limits[key]
            bucket = self.limits[(address, operation)]
            if len(bucket) >= limit:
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
        token_hash = self.registration_hash(token)
        password = data.get('password')
        if not isinstance(password, str) or not 12 <= len(password) <= 128:
            raise ApiError(400, 'Choose a password containing 12 to 128 characters.')
        encoded = hash_password(password)
        now = int(time.time())
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT record, account_id FROM verifications WHERE token_hash = ? AND expires_at > ?',
                             (token_hash, now)).fetchone()
            if row is None:
                raise ApiError(403, 'Your verification expired. Please verify your DOT again.')
            if row[1]:
                raise ApiError(409, 'This registration is already complete.')
            existing = db.execute('SELECT email_verified, password_hash FROM accounts WHERE email = ?', (email,)).fetchone()
            if existing and (existing[0] or existing[1]):
                raise ApiError(409, 'An account already uses this email. Please sign in or contact support.')
            pending = db.execute('SELECT email, password_hash, expires_at FROM pending_signups WHERE token_hash = ?', (token_hash,)).fetchone()
            if pending and pending[0] == email and pending[2] > now and check_password(password, pending[1]):
                return {'pending': True, 'email': email, 'expiresIn': pending[2]-now, 'resendAfter': 60}
            self.issue_code(db, token_hash, email, encoded, now)
        return {'pending': True, 'email': email, 'expiresIn': 600, 'resendAfter': 60}

    def registration_hash(self, token):
        if not token or len(token) > 128:
            raise ApiError(403, 'Start carrier verification before creating an account.')
        return hashlib.sha256(token.encode()).hexdigest()

    def issue_code(self, db, token_hash, email, password_hash, now, attempts=0):
        last = db.execute('SELECT max(sent_at), count(*) FROM email_sends WHERE email = ? AND sent_at > ?', (email, now-3600)).fetchone()
        if last[1] >= 5 or (last[0] and now-last[0] < 60):
            raise ApiError(429, 'Please wait before requesting another verification code.')
        code = f'{secrets.randbelow(1000000):06d}'
        try:
            self.send_code(email, code)
        except EmailUnavailable as error:
            raise ApiError(503, str(error)) from None
        digest = code_digest(self.secret, token_hash, email, code)
        db.execute('INSERT OR REPLACE INTO pending_signups VALUES (?, ?, ?, ?, ?, ?, ?)',
                   (token_hash, email, password_hash, digest, now+600, attempts, now))
        db.execute('UPDATE verifications SET expires_at = ? WHERE token_hash = ?', (now+3600, token_hash))
        db.execute('DELETE FROM email_sends WHERE sent_at < ?', (now-3600,))
        db.execute('INSERT INTO email_sends VALUES (?, ?)', (email, now))

    def resend_code(self, token):
        token_hash = self.registration_hash(token)
        now = int(time.time())
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            pending = db.execute('SELECT email, password_hash, attempts, last_sent FROM pending_signups WHERE token_hash = ?', (token_hash,)).fetchone()
            verification = db.execute('SELECT account_id FROM verifications WHERE token_hash = ? AND expires_at > ?', (token_hash, now)).fetchone()
            if not pending or verification is None or verification[0]:
                raise ApiError(403, 'Please start registration again.')
            if pending[2] >= 5:
                raise ApiError(429, 'Too many incorrect codes. Please start registration again.')
            if now-pending[3] < 60:
                raise ApiError(429, 'Wait 60 seconds before resending the code.')
            self.issue_code(db, token_hash, pending[0], pending[1], now, pending[2])
        return {'pending': True, 'expiresIn': 600, 'resendAfter': 60}

    def confirm_email(self, data, token):
        token_hash = self.registration_hash(token)
        code = data.get('code')
        if not isinstance(code, str) or not re.fullmatch(r'[0-9]{6}', code):
            raise ApiError(400, 'Enter the 6-digit code from your email.')
        now = int(time.time())
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            pending = db.execute('SELECT email, password_hash, code_hash, expires_at, attempts FROM pending_signups WHERE token_hash = ?', (token_hash,)).fetchone()
            verification = db.execute('SELECT record, account_id FROM verifications WHERE token_hash = ? AND expires_at > ?', (token_hash, now)).fetchone()
            if not pending or not verification or verification[1]:
                raise ApiError(403, 'Please start registration again.')
            if pending[3] <= now:
                raise ApiError(410, 'This code has expired. Request a new code.')
            if pending[4] >= 5:
                raise ApiError(429, 'Too many incorrect codes. Please start registration again.')
            if not hmac.compare_digest(pending[2], code_digest(self.secret, token_hash, pending[0], code)):
                db.execute('UPDATE pending_signups SET attempts = attempts+1 WHERE token_hash = ?', (token_hash,))
                db.commit()  # Preserve failed attempts even though the response is an error.
                raise ApiError(400, 'That code is incorrect. Please try again.')
            record = json.loads(verification[0])
            existing = db.execute('SELECT id, email_verified, password_hash FROM accounts WHERE email = ?', (pending[0],)).fetchone()
            if existing and (existing[1] or existing[2]):
                raise ApiError(409, 'An account already uses this email. Please sign in or contact support.')
            account_id = existing[0] if existing else secrets.token_urlsafe(24)
            if existing:
                # Migrate a legacy unverified record only AFTER mailbox ownership is proven.
                db.execute('UPDATE accounts SET business_name=?, dot_number=?, mc_number=?, address=?, email_verified=1, password_hash=? WHERE id=?',
                           (record['businessName'], record['dotNumber'], record['mcNumber'], record['address'], pending[1], account_id))
            else:
                db.execute('INSERT INTO accounts (id,email,business_name,dot_number,mc_number,address,email_verified,created_at,password_hash) VALUES (?,?,?,?,?,?,1,?,?)',
                           (account_id, pending[0], record['businessName'], record['dotNumber'], record['mcNumber'], record['address'], now, pending[1]))
            db.execute('UPDATE verifications SET account_id = ? WHERE token_hash = ?', (account_id, token_hash))
            db.execute('DELETE FROM pending_signups WHERE token_hash = ?', (token_hash,))
            session = secrets.token_urlsafe(32)
            db.execute('DELETE FROM sessions WHERE expires_at <= ?', (now,))
            db.execute('INSERT INTO sessions VALUES (?, ?, ?)', (hashlib.sha256(session.encode()).hexdigest(), account_id, now+86400))
        return {'created': True, 'emailVerified': True, **record}, session

    def current_account(self, token):
        if not token or len(token) > 128:
            raise ApiError(401, 'Please verify your email to open your account.')
        with self.connect() as db:
            row = db.execute('SELECT a.business_name,a.dot_number,a.mc_number,a.address,a.role,a.email FROM sessions s JOIN accounts a ON a.id=s.account_id WHERE s.token_hash=? AND s.expires_at>? AND a.email_verified=1 AND a.is_active=1 AND a.banned=0',
                             (hashlib.sha256(token.encode()).hexdigest(), int(time.time()))).fetchone()
        if not row:
            raise ApiError(401, 'Your session has expired.')
        role = 'admin' if row[4] in ('admin','employee','sub_admin') else 'carrier'
        return {'created': True, 'emailVerified': True, 'businessName': row[0], 'dotNumber': row[1], 'mcNumber': row[2], 'address': row[3], 'role': role, 'email': row[5], 'redirect': '/admin/' if role == 'admin' else '/carrier/'}

    def sign_in(self, data):
        email = clean(data.get('email'), 320).lower()
        password = data.get('password')
        if not isinstance(password, str) or not 1 <= len(password) <= 128:
            raise ApiError(401, 'Email or password is incorrect.')
        with self.connect() as db:
            row = db.execute('SELECT id,password_hash,email_verified,is_active,banned FROM accounts WHERE email=?', (email,)).fetchone()
        # Use the same work factor for unknown emails; never trust a browser role.
        encoded = row[1] if row and row[1] else 'pbkdf2_sha256$600000$' + '00'*16 + '$' + '00'*32
        valid = check_password(password, encoded)
        if not row or not valid or row[2] != 1 or row[3] != 1 or row[4] != 0:
            raise ApiError(401, 'Email or password is incorrect.')
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        with self.connect() as db:
            db.execute('DELETE FROM sessions WHERE expires_at<=?', (now,))
            db.execute('INSERT INTO sessions VALUES (?,?,?)', (hashlib.sha256(token.encode()).hexdigest(), row[0], now+86400))
        return self.current_account(token), token

    def sign_out(self, token):
        if token and len(token) <= 128:
            with self.connect() as db:
                db.execute('DELETE FROM sessions WHERE token_hash=?', (hashlib.sha256(token.encode()).hexdigest(),))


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
            headers = extra_headers.items() if isinstance(extra_headers, dict) else (extra_headers or [])
            for name, value in headers:
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urllib.parse.urlsplit(self.path).path
            if path.startswith('/api/admin/') or path == '/api/staff/invitation':
                try:
                    query={key:value[-1] for key,value in urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).items()}
                    result=app.invitation_info(query.get('token','')) if path=='/api/staff/invitation' else app.admin_request('GET',path,query,{},self.read_cookie(SESSION_COOKIE),'')
                    if '_download' in result:
                        document=result['_download'];self.send_response(200)
                        self.send_header('Content-Type',document['mime_type'])
                        self.send_header('Content-Disposition',"attachment; filename*=UTF-8''"+urllib.parse.quote(document['file_name'],safe=''))
                        self.send_header('Content-Length',str(document['size_bytes']))
                        self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(document['content'])
                    elif '_csv' in result:
                        content=result['_csv'].encode();self.send_response(200);self.send_header('Content-Type','text/csv; charset=utf-8');self.send_header('Content-Disposition','attachment; filename="carrier-leads.csv"');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(content)));self.end_headers();self.wfile.write(content)
                    else:self.send_json(200,result)
                except (ApiError,AdminError) as error:self.send_json(error.status,{'error':error.message})
                except (ValueError,TypeError):self.send_json(400,{'error':'Invalid request parameters.'})
                except Exception:self.send_json(500,{'error':'Unable to load this resource. Please try again.'})
                return
            if path in ('/api/carrier/me', '/api/auth/me'):
                try:
                    self.send_json(200, app.current_account(self.read_cookie(SESSION_COOKIE)))
                except ApiError as error:
                    self.send_json(error.status, {'error': error.message})
                return
            if path in ('/admin', '/admin/', '/admin/index.html', '/carrier', '/carrier/', '/carrier/index.html'):
                try:
                    user = app.current_account(self.read_cookie(SESSION_COOKIE))
                except ApiError:
                    self.send_response(303)
                    self.send_header('Location', '/sign-in/')
                    self.send_header('Cache-Control', 'no-store')
                    self.end_headers()
                    return
                expected_role = 'admin' if path.startswith('/admin') else 'carrier'
                if user['role'] != expected_role or not path.endswith('/'):
                    self.send_response(303)
                    self.send_header('Location', user['redirect'])
                    self.send_header('Cache-Control', 'no-store')
                    self.end_headers()
                    return
            # Explicit static allowlist prevents database/source file downloads.
            files = {'/': 'index.html', '/index.html': 'index.html',
                     '/no-refund-policy/': 'no-refund-policy/index.html', '/no-refund-policy/index.html': 'no-refund-policy/index.html',
                     '/faq/': 'faq/index.html', '/faq/index.html': 'faq/index.html',
                     '/about/': 'about/index.html', '/about/index.html': 'about/index.html',
                     '/verification/': 'verification/index.html',
                     '/verification/index.html': 'verification/index.html',
                     '/assets/verification.css': 'assets/verification.css',
                     '/assets/verification.js': 'assets/verification.js',
                     '/sign-in/': 'sign-in/index.html',
                     '/admin/': 'admin/index.html', '/carrier/': 'carrier/index.html',
                     '/assets/portal.css': 'assets/portal.css',
                     '/assets/portal.js': 'assets/portal.js',
                     '/assets/admin-modules.js': 'assets/admin-modules.js',
                     '/assets/admin-modules.css': 'assets/admin-modules.css',
                     '/invite/': 'invite/index.html',
                     '/request-service/': 'request-service/index.html',
                     '/assets/public-forms.js': 'assets/public-forms.js',
                     '/assets/sign-in.js': 'assets/sign-in.js',
                     '/assets/hero-truck-clean.png': 'assets/hero-truck-clean.png',
                     '/assets/hero-truck-transparent.png': 'assets/hero-truck-transparent.png',
                     '/assets/hero-sequence.js': 'assets/hero-sequence.js',
                     '/assets/bubble-wordmark.css': 'assets/bubble-wordmark.css',
                     '/assets/bubble-wordmark.js': 'assets/bubble-wordmark.js',
                     '/assets/lilita-one.ttf': 'assets/lilita-one.ttf',
                     '/assets/Lilita-One-OFL.txt': 'assets/Lilita-One-OFL.txt',
                     '/assets/workflow.css': 'assets/workflow.css',
                     '/assets/carrier-intake.css': 'assets/carrier-intake.css',
                     '/assets/carrier-intake.js': 'assets/carrier-intake.js',
                     '/assets/pay-invoice.js': 'assets/pay-invoice.js',
                     '/assets/pay-invoice.css': 'assets/pay-invoice.css',
                     '/assets/workflow.js': 'assets/workflow.js',
                     '/assets/hero-truck-blue-orange.mp4': 'assets/hero-truck-blue-orange.mp4',
                     '/assets/hero-truck-blue-orange-poster.jpg': 'assets/hero-truck-blue-orange-poster.jpg'}
            if path in ('/sign-in', '/login', '/login/'):
                self.send_response(308)
                self.send_header('Location', '/sign-in/')
                self.end_headers()
                return
            if path in ('/about', '/faq', '/no-refund-policy'):
                self.send_response(308)
                self.send_header('Location', path + '/')
                self.end_headers()
                return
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
            suffix = Path(name).suffix
            total = len(body)
            start, end, partial = 0, total - 1, False
            if suffix == '.mp4' and self.headers.get('Range'):
                match = re.fullmatch(r'bytes=(\d*)-(\d*)', self.headers['Range'])
                if match and (match[1] or match[2]):
                    start = int(match[1]) if match[1] else max(0, total - int(match[2]))
                    end = min(total - 1, int(match[2])) if match[1] and match[2] else total - 1
                    partial = start <= end and start < total
                if not partial:
                    self.send_response(416)
                    self.send_header('Content-Range', f'bytes */{total}')
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                body = body[start:end + 1]
            self.send_response(206 if partial else 200)
            types = {'.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8',
                     '.js': 'text/javascript; charset=utf-8', '.mp4': 'video/mp4', '.jpg': 'image/jpeg',
                     '.png': 'image/png', '.ttf': 'font/ttf', '.txt': 'text/plain; charset=utf-8'}
            self.send_header('Content-Type', types[suffix])
            if suffix == '.mp4':
                self.send_header('Accept-Ranges', 'bytes')
            if partial:
                self.send_header('Content-Range', f'bytes {start}-{end}/{total}')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store' if path.startswith(('/admin/', '/carrier/')) else 'no-cache')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            try:
                self.handle_post()
            except (ApiError,AdminError) as error:
                self.send_json(error.status, {'error': error.message})
            except Exception:
                self.send_json(500, {'error': 'We could not save your request. Please try again.'})

        do_PATCH = do_POST
        do_PUT = do_POST
        do_DELETE = do_POST

        def read_cookie(self, name):
            jar = cookies.SimpleCookie()
            try:
                jar.load(self.headers.get('Cookie', ''))
            except cookies.CookieError:
                raise ApiError(403, 'Please start registration again.') from None
            return jar[name].value if name in jar else ''

        def make_cookie(self, name, value, age, expected, path='/api/carrier/'):
            result = f'{name}={value}; Path={path}; HttpOnly; SameSite=Strict; Max-Age={age}'
            if expected.startswith('https://'):
                result += '; Secure'
            return result

        def handle_post(self):
            if self.path.startswith('/api/admin/'):
                expected=os.environ.get('GAS_PUBLIC_ORIGIN','http://'+self.headers.get('Host','')).rstrip('/')
                if self.headers.get('Origin')!=expected or self.headers.get('Sec-Fetch-Site')=='cross-site':raise AdminError(403,'Open this form from the website.')
                # Authorize before reading a potentially large document upload.
                app.admin_actor(self.read_cookie(SESSION_COOKIE))
                if self.headers.get_content_type()!='application/json':raise AdminError(415,'JSON is required.')
                limit=72*1024*1024 if self.path.endswith('/documents') else 65536
                try:
                    length=int(self.headers.get('Content-Length','0'))
                    if not 0<length<=limit:raise ValueError()
                    data=json.loads(self.rfile.read(length))
                    if not isinstance(data,dict):raise ValueError()
                except (ValueError,UnicodeError):raise AdminError(400,'Invalid or oversized request.') from None
                app.throttle(self.client_address[0],'admin:'+self.path,120)
                result=app.admin_request(self.command,self.path,{},data,self.read_cookie(SESSION_COOKIE),expected)
                self.send_json(200,result);return
            if self.command!='POST':raise ApiError(405,'Method not allowed.')
            if self.path not in ('/api/carrier/verify', '/api/carrier/accounts',
                                 '/api/carrier/confirm-email', '/api/carrier/resend-code',
                                 '/api/auth/login', '/api/auth/logout', '/api/service-inquiries','/api/staff/accept','/api/invoices/lookup','/api/invoices/accept-policy'):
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
                if not 0 < length <= (8192 if self.path=='/api/service-inquiries' else 4096):
                    raise ValueError()
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict):
                    raise ValueError()
            except (ValueError, UnicodeError):
                raise ApiError(400, 'Invalid form data.') from None
            if self.path=='/api/invoices/lookup':
                self.send_json(200,app.lookup_invoice(data,self.client_address[0]));return
            app.throttle(self.client_address[0], self.path)
            if self.path=='/api/invoices/accept-policy':
                self.send_json(201,app.accept_invoice_policy(data,acceptance_client_ip(self.client_address[0],self.headers)));return
            if self.path=='/api/service-inquiries':
                self.send_json(201,app.submit_inquiry(data));return
            if self.path=='/api/staff/accept':
                self.send_json(200,app.accept_invitation(data));return
            if self.path == '/api/auth/login':
                result, token = app.sign_in(data)
                old_session = self.read_cookie(SESSION_COOKIE)
                app.sign_out(old_session)
                self.send_json(200, result, {'Set-Cookie': self.make_cookie(SESSION_COOKIE, token, 86400, expected, '/')})
                return
            if self.path == '/api/auth/logout':
                app.sign_out(self.read_cookie(SESSION_COOKIE))
                self.send_json(200, {'ok': True}, {'Set-Cookie': self.make_cookie(SESSION_COOKIE, '', 0, expected, '/')})
                return
            if self.path == '/api/carrier/verify':
                record, token = app.verify(data)
                cookie = self.make_cookie(COOKIE, token, 900, expected)
                self.send_json(200, {'carrier': record}, {'Set-Cookie': cookie})
            else:
                token = self.read_cookie(COOKIE)
                if self.path == '/api/carrier/confirm-email':
                    result, session = app.confirm_email(data, token)
                    self.send_json(201, result, [
                        ('Set-Cookie', self.make_cookie(SESSION_COOKIE, session, 86400, expected, '/')),
                        ('Set-Cookie', self.make_cookie(COOKIE, '', 0, expected))])
                else:
                    result = app.create_account(data, token) if self.path == '/api/carrier/accounts' else app.resend_code(token)
                    self.send_json(202, result, {'Set-Cookie': self.make_cookie(COOKIE, token, 3600, expected)})
    return Handler


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Run the GAS frontend and registration backend')
    parser.add_argument('--port', type=int, default=8080)
    parser.add_argument('--bind', default='127.0.0.1')
    args = parser.parse_args()
    database = os.environ.get('GAS_DATABASE_PATH', str(ROOT / '.gas-data' / 'gas.sqlite3'))
    app = Application(database)
    server = ThreadingHTTPServer((args.bind, args.port), handler_for(app))
    print(f'RigVerge: http://{args.bind}:{args.port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


