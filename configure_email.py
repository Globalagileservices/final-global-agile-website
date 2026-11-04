"""Run locally to configure SMTP without sharing credentials in chat or Git."""
import argparse
import getpass
import json
import os
from pathlib import Path


GMAIL_SENDER = "boltandbeamconnect@gmail.com"


def main():
    parser = argparse.ArgumentParser(description="Configure registration email delivery")
    parser.add_argument("--gmail", action="store_true", help="Use the configured GAS Gmail sender")
    args = parser.parse_args()
    print('Configure the email sender used for registration codes.')
    print('Use SMTP settings from your existing email service. This does not send an email.')
    if args.gmail:
        host, port = 'smtp.gmail.com', '587'
        username = sender = GMAIL_SENDER
        print('Gmail sender: ' + sender)
        print('Enable Google 2-Step Verification and create an App Password for this website.')
        print('Enter the App Password below, not your normal Google password.')
        password = ''.join(getpass.getpass('Gmail App Password (hidden): ').split())
        if len(password) != 16:
            raise SystemExit('A Google App Password has 16 characters. Nothing was saved.')
    else:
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
