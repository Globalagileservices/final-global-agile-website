"""Owner-operated local command. Admin membership is never inferred from an email in the browser."""
import os
from pathlib import Path
from server import Application, ROOT


def main():
    email = input('Existing verified account email to make admin: ').strip().lower()
    if not email:
        raise SystemExit('Email is required.')
    app = Application(os.environ.get('GAS_DATABASE_PATH', str(ROOT / '.gas-data' / 'gas.sqlite3')))
    with app.connect() as db:
        row = db.execute('SELECT id,email_verified,password_hash FROM accounts WHERE email=?', (email,)).fetchone()
        if not row or row[1] != 1 or not row[2]:
            raise SystemExit('No verified account with a password exists for this email. Complete registration and email verification first.')
        db.execute("UPDATE accounts SET role='admin' WHERE id=?", (row[0],))
        db.execute('DELETE FROM sessions WHERE account_id=?', (row[0],))
    print('Admin role saved. Sign in again from the common Sign in button.')


if __name__ == '__main__':
    main()
