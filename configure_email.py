"""Run locally to configure SMTP without sharing credentials in chat or Git."""
import getpass
import json
import os
from pathlib import Path


def main():
    print('Configure the email sender used for registration codes.')
    print('Use SMTP settings from your existing email service. This does not send an email.')
    host = input('SMTP host: ').strip()
    port = input('SMTP port [587, or 465 for SSL]: ').strip() or '587'
    username = input('SMTP username: ').strip()
    sender = input('Verified sender email address: ').strip()
    password = getpass.getpass('SMTP password or app password (hidden): ')
    if not host or not username or not password or '@' not in sender or '\n' in sender or '\r' in sender or port not in ('465', '587'):
        raise SystemExit('Incomplete or invalid settings. Nothing was saved.')
    folder = Path(__file__).resolve().parent / '.gas-data'
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = folder / 'email.json'
    values = {'GAS_SMTP_HOST': host, 'GAS_SMTP_PORT': port, 'GAS_SMTP_USER': username,
              'GAS_SMTP_PASSWORD': password, 'GAS_EMAIL_FROM': sender}
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as file:
        json.dump(values, file)
    os.chmod(path, 0o600)
    print('Email settings saved locally. Run python server.py to start the website.')


if __name__ == '__main__':
    main()
