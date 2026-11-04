"""Owner-operated local admin setup. Never exposed through a public API."""
import getpass
import hashlib
import json
import os
import secrets
import time
from configure_email import GMAIL_SENDER
from server import Application, ApiError, EMAIL_RE, ROOT


def promote_existing(app, email):
    with app.connect() as db:
        row = db.execute('SELECT id,email_verified,password_hash FROM accounts WHERE email=?', (email,)).fetchone()
        if not row or row[1] != 1 or not row[2]:
            return False
        db.execute("UPDATE accounts SET role='admin' WHERE id=?", (row[0],))
        db.execute('DELETE FROM sessions WHERE account_id=?', (row[0],))
    return True


def create_admin_account(app, email, password, read_code):
    """Email-code verification uses the existing secure registration helpers.

    Admins do not need a carrier DOT. This owner-only CLI creates a staff
    identity with empty carrier fields; it never queries or fabricates a DOT.
    """
    if len(email) > 254 or not EMAIL_RE.fullmatch(email):
        raise ApiError(400, 'Enter a valid admin email address.')
    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        raise ApiError(400, 'Choose a password containing 12 to 128 characters.')
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    record = {'businessName': 'Global Agile Services', 'dotNumber': '', 'mcNumber': '', 'address': ''}
    with app.connect() as db:
        db.execute('INSERT INTO verifications VALUES (?,?,?,NULL)',
                   (token_hash, json.dumps(record), int(time.time()) + 900))
    try:
        app.create_account({'email': email, 'password': password}, token)
        for _ in range(5):
            code = read_code().strip()
            try:
                app.confirm_email({'code': code}, token)
            except ApiError as error:
                if error.status == 400:
                    print('Code is incorrect. Check the latest email and try again.')
                    continue
                raise
            if not promote_existing(app, email):
                raise ApiError(500, 'Email verified, but admin setup could not finish. Run this command again.')
            return
        raise ApiError(429, 'Too many incorrect codes. Run setup again later.')
    finally:
        # No pending staff registration should be left behind on cancellation,
        # delivery failure, expiry or successful activation.
        with app.connect() as db:
            db.execute('DELETE FROM pending_signups WHERE token_hash=?', (token_hash,))
            db.execute('DELETE FROM verifications WHERE token_hash=?', (token_hash,))


def main():
    print('Global Agile Services / Admin account setup')
    email = (input('Admin email [' + GMAIL_SENDER + ']: ').strip() or GMAIL_SENDER).lower()
    if len(email) > 254 or not EMAIL_RE.fullmatch(email):
        raise SystemExit('Enter a valid email address.')
    app = Application(os.environ.get('GAS_DATABASE_PATH', str(ROOT / '.gas-data' / 'gas.sqlite3')))
    if promote_existing(app, email):
        print('Existing verified account is now admin. Sign in again with its current password.')
        return
    print('No verified account found. Create a dedicated admin account; no carrier DOT is required.')
    password = getpass.getpass('New ADMIN LOGIN password, 12-128 characters (hidden): ')
    if not 12 <= len(password) <= 128:
        raise SystemExit('Use 12 to 128 characters. No admin account was created.')
    if password != getpass.getpass('Confirm ADMIN LOGIN password (hidden): '):
        raise SystemExit('Passwords do not match. No admin account was created.')
    def read_code():
        print('A verification code was sent to ' + email + '. Check inbox/spam.')
        return getpass.getpass('6-digit EMAIL verification code (hidden): ')
    try:
        create_admin_account(app, email, password, read_code)
    except ApiError as error:
        print(error.message)
        if error.status == 503:
            print('Configure the sender with: python configure_email.py --gmail')
        raise SystemExit(1) from None
    except (KeyboardInterrupt, EOFError):
        raise SystemExit('\nAdmin setup cancelled.') from None
    print('Admin account created and email verified. Run python server.py, then use Sign in.')


if __name__ == '__main__':
    main()
