"""Password hashing and email-code delivery. Secrets stay on the server."""
import hashlib
import hmac
import os
import json
import secrets
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path


def hash_password(password):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), 600000)
    return 'pbkdf2_sha256$600000$' + salt + '$' + digest.hex()


def check_password(password, encoded):
    try:
        kind, iterations, salt, expected = encoded.split('$')
        if kind != 'pbkdf2_sha256' or int(iterations) != 600000:
            return False
        actual = hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), int(iterations)).hex()
        return hmac.compare_digest(actual, expected)
    except (ValueError, AttributeError, TypeError):
        return False


def code_digest(secret, token_hash, email, code):
    return hmac.new(secret, (token_hash + '\n' + email + '\n' + code).encode(), hashlib.sha256).hexdigest()


class EmailUnavailable(Exception):
    pass


def send_verification_code(email, code):
    return send_text_email(email, 'Your Global Agile Services verification code',
                           'Your Global Agile Services verification code is: ' + code +
                           '\n\nThis code expires in 10 minutes. Do not share it.\n'
                           'If you did not request this code, you can ignore this email.')


def send_text_email(email, subject, body):
    try:
        saved = json.loads((Path(__file__).resolve().parent / '.gas-data' / 'email.json').read_text())
        if not isinstance(saved, dict):
            saved = {}
    except (OSError, ValueError):
        saved = {}
    def setting(name, default=''):
        return os.environ.get(name, saved.get(name, default))
    host = setting('GAS_SMTP_HOST')
    username = setting('GAS_SMTP_USER')
    password = setting('GAS_SMTP_PASSWORD')
    sender = setting('GAS_EMAIL_FROM')
    if not all((host, username, password, sender)):
        raise EmailUnavailable('Email verification is not configured yet. Please contact Global Agile Services.')
    try:
        port = int(setting('GAS_SMTP_PORT', '587'))
        message = EmailMessage()
        message['From'] = sender
        message['To'] = email
        message['Subject'] = subject
        message.set_content(body)
        context = ssl.create_default_context()
        transport = smtplib.SMTP_SSL if port == 465 else smtplib.SMTP
        with transport(host, port, timeout=15, context=context) if port == 465 else transport(host, port, timeout=15) as smtp:
            if port != 465:
                smtp.starttls(context=context)
            smtp.login(username, password)
            if smtp.send_message(message):
                raise EmailUnavailable('The verification email could not be sent. Please try again.')
    except (OSError, ValueError, smtplib.SMTPException):
        raise EmailUnavailable('The verification email could not be sent. Please try again.') from None
