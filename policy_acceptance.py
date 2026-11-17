"""Versioned checkbox receipts; PDF generation uses only the Python standard library."""
import hashlib
import textwrap
from html.parser import HTMLParser
from pathlib import Path

CONSENT = 'I have read and accept the No Refund Policy.'

class PolicyText(HTMLParser):
    def __init__(self):
        super().__init__(); self.active = False; self.parts = []
    def handle_starttag(self, tag, attrs):
        if tag == 'main': self.active = True
        if self.active and tag == 'br': self.parts.append(' ')
    def handle_endtag(self, tag):
        if tag == 'main': self.active = False
        if self.active and tag in ('p', 'h1', 'h2', 'li'): self.parts.append('\n')
    def handle_data(self, data):
        if self.active: self.parts.append(data)

def current_policy():
    source = Path(__file__).with_name('no-refund-policy').joinpath('index.html').read_text(encoding='utf-8')
    parser = PolicyText(); parser.feed(source)
    content = '\n'.join(' '.join(line.split()) for line in ''.join(parser.parts).splitlines() if line.strip())
    digest = hashlib.sha256(content.encode()).hexdigest()
    return {'text': content, 'hash': digest, 'version': 'NRP-' + digest[:16]}

def receipt_pdf(record):
    """Build a fixed-layout receipt from immutable database values, never the live policy."""
    def ascii_text(value):
        return str(value).replace('\u2019', "'").replace('\u2018', "'").replace('\u2013', '-').replace('\u2014', '-').encode('cp1252', 'backslashreplace').decode('cp1252')
    items = [
        record.get('issuer_name', 'Global Agile Services LLC').upper(), 'POLICY ACCEPTANCE RECEIPT', '',
        'Accepted via checkbox', 'Invoice number: ' + record['invoice_number'],
        'Policy version: ' + record['policy_version'], 'Accepted at (UTC): ' + record['accepted_at'],
        'Acceptance ID: ' + record['id'],
        'Cardholder name (self-declared): ' + (' '.join(filter(None, [record.get('first_name'), record.get('last_name')])) or 'Not recorded'),
        'Initials (generated from entered name): ' + (record.get('initials') or 'Not recorded'),
        'Acceptance IP address: ' + (record.get('ip_address') or 'Not recorded'),
        *(['', 'Distinct IP addresses recorded for this invoice:'] + [f'IP address {i}: {address}' for i, address in enumerate(record['ip_addresses'], 1)] if record.get('ip_addresses') else []),
        '', 'Consent statement:', record['consent_text'], '',
        'This records a checkbox acceptance before opening checkout.',
        'It does not verify payer identity or confirm a successful payment.', '',
        'Archived policy SHA-256:', record['policy_hash'], '', 'ARCHIVED NO REFUND POLICY', '',
        *record['policy_text'].splitlines()
    ]
    lines = []
    for item in items:
        lines.extend(textwrap.wrap(ascii_text(item), width=86, break_long_words=True) or [''])
    pages = [lines[i:i+47] for i in range(0, len(lines), 47)]
    objects = [b'', b'', b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>']
    kids = []
    for page_number, page_lines in enumerate(pages, 1):
        page_id = len(objects)+1; stream_id = page_id+1; kids.append(f'{page_id} 0 R')
        commands = ['BT /F1 10 Tf 14 TL 48 750 Td']
        for i, line in enumerate(page_lines):
            escaped = line.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
            commands.append(('T* ' if i else '') + f'({escaped}) Tj')
        commands.extend(['ET', f'BT /F1 9 Tf 48 35 Td (Page {page_number} of {len(pages)}) Tj ET'])
        stream = '\n'.join(commands).encode('cp1252')
        objects.append(f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {stream_id} 0 R >>'.encode())
        objects.append(f'<< /Length {len(stream)} >>\nstream\n'.encode()+stream+b'\nendstream')
    objects[0] = b'<< /Type /Catalog /Pages 2 0 R >>'
    objects[1] = f'<< /Type /Pages /Kids [{" ".join(kids)}] /Count {len(pages)} >>'.encode()
    pdf = bytearray(b'%PDF-1.4\n'); offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(pdf)); pdf.extend(f'{index} 0 obj\n'.encode()+obj+b'\nendobj\n')
    start = len(pdf); pdf.extend(f'xref\n0 {len(offsets)}\n0000000000 65535 f \n'.encode())
    for offset in offsets[1:]: pdf.extend(f'{offset:010d} 00000 n \n'.encode())
    pdf.extend(f'trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n'.encode())
    return bytes(pdf)
