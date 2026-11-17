"""Independent admin business rules, ported from the archived GAS portal.

All operations use the local database. No original-site data or payment
credentials are imported. Payment execution remains disconnected.
"""
from policy_acceptance import current_policy, receipt_pdf, CONSENT
import base64
import binascii
import hashlib
import ipaddress
import json
import re
import secrets
import time
import unicodedata
from datetime import datetime, timezone
from urllib.parse import quote, urlsplit
from auth_support import EmailUnavailable, check_password, hash_password


class AdminError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


MODULES = {
    'loads': ('Gross Freight', ['loads.read', 'loads.create', 'loads.update']),
    'carrier_verifications': ('Carrier verification', ['carrier_verifications.read', 'carrier_verifications.create', 'carrier_verifications.verify', 'carrier_verifications.delete']),
    'shortlisted_leads': ('Shortlist', ['shortlisted_leads.read']),
    'carrier_leads': ('Lead CRM', ['carrier_leads.read', 'carrier_leads.update', 'carrier_leads.export']),
    'invoice_payments': ('Invoices & payments', ['invoice_payments.read', 'invoice_payments.create', 'invoice_payments.update']),
    'service_requests': ('Service inquiries', ['service_requests.read', 'service_requests.update', 'service_requests.reply']),
}
PERMISSIONS = [p for _, operations in MODULES.values() for p in operations]
LOAD_STATUSES = ['recorded', 'in_transit', 'delivered', 'completed']


def rows(db, sql, args=()):
    cursor = db.execute(sql, args)
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def one(db, sql, args=()):
    result = rows(db, sql, args)
    if not result:
        raise AdminError(404, 'Record not found.')
    return result[0]


def text(data, key, maximum=500, required=False):
    value = data.get(key, '')
    if not isinstance(value, str) or len(value) > maximum:
        raise AdminError(400, 'Invalid ' + key + '.')
    value = value.strip()
    if required and not value:
        raise AdminError(400, key + ' is required.')
    return value


def amount(data, key):
    value = data.get(key)
    if type(value) is not int or not 0 < value <= 2000000000:
        raise AdminError(400, 'Enter a positive amount in whole cents.')
    return value


def email_value(data, key='email'):
    email = text(data, key, 254, True).lower()
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email):
        raise AdminError(400, 'Enter a valid email address.')
    return email


def invoice_number(value):
    number = re.sub(r'\s+', '', value.strip().removeprefix('#')).upper()
    if not re.fullmatch(r'[A-Z0-9][A-Z0-9._-]{0,119}', number):
        raise AdminError(400, 'Enter a valid invoice number using letters, numbers, dots, underscores or hyphens.')
    return number


def goflex_url(value):
    if not value:
        return ''
    try:
        url = urlsplit(value)
        valid = (url.scheme == 'https' and url.netloc == 'app.trygoflex.com' and not url.query and not url.fragment
                 and re.fullmatch(r'/invoice/checkout/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}/?', url.path))
    except ValueError:
        valid = False
    if not valid:
        raise AdminError(400, 'Use a valid HTTPS GoFlex invoice checkout link without query parameters.')
    return 'https://app.trygoflex.com'+url.path.rstrip('/').lower()


def stamp():
    return datetime.now(timezone.utc).isoformat()


def fee(cents):
    # Same per-load Math.round(gross cents * 5 / 100) rule as the old portal.
    return (cents * 5 + 50) // 100


def required(actor, permission=None, owner=False):
    if owner:
        if actor['account_type'] != 'admin':
            raise AdminError(403, 'Full administrator access is required.')
    elif permission not in actor['permissions']:
        raise AdminError(403, 'Your account does not have permission for this action.')


class AdminBackend:
    def admin_initialize(self):
        with self.connect() as db:
            columns = {row[1] for row in db.execute('PRAGMA table_info(accounts)')}
            for name, definition in [('permissions', "TEXT NOT NULL DEFAULT '[]'"), ('is_active', 'INTEGER NOT NULL DEFAULT 1'), ('banned', 'INTEGER NOT NULL DEFAULT 0'), ('ban_reason', "TEXT NOT NULL DEFAULT ''")]:
                if name not in columns:
                    db.execute('ALTER TABLE accounts ADD COLUMN ' + name + ' ' + definition)
            db.executescript('''
              CREATE TABLE IF NOT EXISTS admin_loads (
                id TEXT PRIMARY KEY, carrier_id TEXT NOT NULL, load_number TEXT NOT NULL,
                commodity TEXT NOT NULL, gross_cents INTEGER NOT NULL, status TEXT NOT NULL,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL, delivered_at TEXT,
                completed_at TEXT, pod_confirmed_by TEXT, version INTEGER NOT NULL DEFAULT 1);
              CREATE TABLE IF NOT EXISTS load_documents (
                id TEXT PRIMARY KEY, load_id TEXT NOT NULL, document_type TEXT NOT NULL,
                file_name TEXT NOT NULL, mime_type TEXT NOT NULL, size_bytes INTEGER NOT NULL,
                content BLOB NOT NULL, created_at TEXT NOT NULL, uploaded_by TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS admin_verifications (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, dot TEXT NOT NULL, mc TEXT NOT NULL,
                result TEXT, notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, verified_at TEXT);
              CREATE TABLE IF NOT EXISTS admin_leads (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '', dot TEXT NOT NULL DEFAULT '', mc TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'new', notes TEXT NOT NULL DEFAULT '',
                motus_follow_up INTEGER NOT NULL DEFAULT 0, fmcsa_follow_up INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS billing_carriers (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL, address TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS admin_invoices (
                id TEXT PRIMARY KEY, carrier_id TEXT, saved_carrier_id TEXT, carrier_name TEXT NOT NULL,
                invoice_number TEXT NOT NULL UNIQUE, balance_cents INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'unpaid', currency TEXT NOT NULL DEFAULT 'USD',
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL, created_by TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS payment_attempts (
                id TEXT PRIMARY KEY, invoice_id TEXT NOT NULL, status TEXT NOT NULL,
                amount_cents INTEGER NOT NULL, provider TEXT NOT NULL, reference TEXT,
                failure_reason TEXT, created_at TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS service_inquiries (
                id TEXT PRIMARY KEY, reference TEXT NOT NULL, name TEXT NOT NULL,
                email TEXT NOT NULL, state TEXT NOT NULL, message TEXT NOT NULL,
                campaign_source TEXT NOT NULL DEFAULT '', campaign_name TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'received', note TEXT NOT NULL DEFAULT '',
                history TEXT NOT NULL DEFAULT '[]', notification TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1);
              CREATE TABLE IF NOT EXISTS admin_modules (module TEXT PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 1);
              CREATE TABLE IF NOT EXISTS admin_module_policies (
                module TEXT NOT NULL, subject TEXT NOT NULL, effect TEXT NOT NULL,
                PRIMARY KEY(module,subject));
              CREATE TABLE IF NOT EXISTS staff_invites (
                token_hash TEXT PRIMARY KEY, email TEXT NOT NULL, name TEXT NOT NULL,
                account_type TEXT NOT NULL, permissions TEXT NOT NULL, expires_at INTEGER NOT NULL,
                created_at TEXT NOT NULL);
            ''')
            for table, additions in {
                'billing_carriers': [('contact_name', "TEXT NOT NULL DEFAULT ''"), ('company_name', "TEXT NOT NULL DEFAULT ''")],
                'admin_invoices': [('checkout_url', "TEXT NOT NULL DEFAULT ''"), ('due_date', "TEXT NOT NULL DEFAULT ''")]
            }.items():
                columns = {row[1] for row in db.execute('PRAGMA table_info('+table+')')}
                for column, definition in additions:
                    if column not in columns:
                        db.execute('ALTER TABLE '+table+' ADD COLUMN '+column+' '+definition)
            db.executescript('''
              CREATE TABLE IF NOT EXISTS invoice_consent_tokens (
                token_hash TEXT PRIMARY KEY, invoice_id TEXT NOT NULL, snapshot TEXT NOT NULL,
                policy_version TEXT NOT NULL, policy_hash TEXT NOT NULL, policy_text TEXT NOT NULL,
                expires_at INTEGER NOT NULL);
              CREATE TABLE IF NOT EXISTS invoice_acceptances (
                id TEXT PRIMARY KEY, token_hash TEXT NOT NULL UNIQUE, invoice_id TEXT NOT NULL,
                invoice_number TEXT NOT NULL, policy_version TEXT NOT NULL, policy_hash TEXT NOT NULL,
                policy_text TEXT NOT NULL, consent_text TEXT NOT NULL, accepted_at TEXT NOT NULL,
                checkout_url TEXT NOT NULL);
              CREATE INDEX IF NOT EXISTS invoice_acceptance_invoice ON invoice_acceptances(invoice_id,accepted_at);
            ''')
            if 'ip_address' not in {row[1] for row in db.execute('PRAGMA table_info(invoice_acceptances)')}:
                db.execute("ALTER TABLE invoice_acceptances ADD COLUMN ip_address TEXT NOT NULL DEFAULT ''")
            for column in ('first_name', 'last_name', 'initials'):
                if column not in {row[1] for row in db.execute('PRAGMA table_info(invoice_acceptances)')}:
                    db.execute("ALTER TABLE invoice_acceptances ADD COLUMN " + column + " TEXT NOT NULL DEFAULT ''")
            if 'issuer_name' not in {row[1] for row in db.execute('PRAGMA table_info(invoice_acceptances)')}:
                db.execute("ALTER TABLE invoice_acceptances ADD COLUMN issuer_name TEXT NOT NULL DEFAULT 'Global Agile Services LLC'")
            db.execute('CREATE TABLE IF NOT EXISTS invoice_lookup_limits (client TEXT PRIMARY KEY, window_start INTEGER NOT NULL, attempts INTEGER NOT NULL)')

    def admin_actor(self, token):
        if not token or len(token) > 128:
            raise AdminError(401, 'Sign in to continue.')
        with self.connect() as db:
            result = rows(db, '''SELECT a.id,a.email,a.role AS account_type,a.permissions FROM sessions s
              JOIN accounts a ON a.id=s.account_id WHERE s.token_hash=? AND s.expires_at>?
              AND a.email_verified=1 AND a.is_active=1 AND a.banned=0''',
              (hashlib.sha256(token.encode()).hexdigest(), int(time.time())))
            if not result:
                raise AdminError(401, 'Sign in to continue.')
            actor = result[0]
            if actor['account_type'] not in ('admin', 'employee', 'sub_admin'):
                raise AdminError(403, 'Administrator access is required.')
            allowed = set(PERMISSIONS if actor['account_type'] == 'admin' else json.loads(actor['permissions']))
            states = {r['module']: bool(r['enabled']) for r in rows(db, 'SELECT * FROM admin_modules')}
            policies = {(r['module'], r['subject']): r['effect'] for r in rows(db, 'SELECT * FROM admin_module_policies')}
            access = {}
            for module, (_, permissions) in MODULES.items():
                effect = policies.get((module, 'user:' + actor['id']), policies.get((module, 'role:' + actor['account_type']), 'inherit'))
                if not states.get(module, True) or (actor['account_type'] != 'admin' and effect == 'deny'):
                    allowed.difference_update(permissions)
                elif effect == 'allow':
                    allowed.add(permissions[0])
                access[module] = permissions[0] in allowed
            actor['permissions'] = sorted(allowed.intersection(PERMISSIONS))
            actor['modules'] = access
            return actor

    def carrier_choices(self, db):
        return rows(db, "SELECT id,business_name AS name,dot_number AS dot,email,address FROM accounts WHERE role='carrier' AND email_verified=1 ORDER BY business_name,id")

    def sync_registration_leads(self, db):
        for carrier in self.carrier_choices(db):
            if not rows(db, 'SELECT id FROM admin_leads WHERE email=? OR (dot<>\'\' AND dot=?)', (carrier['email'], carrier['dot'])):
                now = stamp()
                db.execute('INSERT INTO admin_leads (id,name,email,dot,source,created_at,updated_at) VALUES (?,?,?,?,?,?,?)',
                           (secrets.token_hex(16), carrier['name'], carrier['email'], carrier['dot'], 'carrier_registration', now, now))

    def admin_request(self, method, path, query, data, token, origin):
        actor = self.admin_actor(token)
        part = path.removeprefix('/api/admin/').strip('/').split('/')
        resource, identity = part[0], part[1] if len(part) > 1 else ''
        if resource == 'bootstrap' and method == 'GET':
            with self.connect() as db:
                metrics = {'dispatchRevenueCents': 0, 'activeLoads': 0, 'completedLoads': 0}
                if 'loads.read' in actor['permissions']:
                    for load in rows(db, 'SELECT gross_cents,status FROM admin_loads'):
                        metrics['dispatchRevenueCents'] += fee(load['gross_cents'])
                        metrics['completedLoads' if load['status'] == 'completed' else 'activeLoads'] += 1
                return {'metrics': metrics, 'permissions': actor['permissions'], 'modules': actor['modules'],
                        'isFullAdmin': actor['account_type'] == 'admin', 'carriers': self.carrier_choices(db) if any(p in actor['permissions'] for p in ('loads.read','invoice_payments.read')) else [],
                        'paymentProviderConnected': False}
        if resource == 'loads':
            return self.admin_loads(actor, method, identity, part, query, data)
        if resource == 'documents' and method == 'GET':
            required(actor, 'loads.read')
            with self.connect() as db:
                document = one(db, 'SELECT * FROM load_documents WHERE id=?', (identity,))
            return {'_download': document}
        if resource == 'verifications':
            return self.admin_verifications(actor, method, identity, data)
        if resource == 'shortlist' and method == 'GET':
            required(actor, 'shortlisted_leads.read')
            with self.connect() as db:
                records = rows(db, 'SELECT * FROM admin_verifications ORDER BY verified_at DESC')
            return {'items': [self.verification_item(r) for r in records if r['result'] and json.loads(r['result']).get('status') == 'verified']}
        if resource == 'leads':
            return self.admin_crm(actor, method, identity, query, data)
        if resource == 'customers':
            return self.admin_customers(actor, method, data)
        if resource == 'invoice-acceptances' and method == 'GET':
            return self.admin_acceptances(actor, identity, query)
        if resource in ('invoices', 'billing-carriers'):
            return self.admin_billing(actor, method, resource, identity, query, data)
        if resource == 'users':
            return self.admin_users(actor, method, identity, query, data)
        if resource in ('staff', 'modules'):
            required(actor, owner=True)
            return self.admin_controls(actor, method, resource, identity, data, origin)
        if resource == 'inquiries':
            return self.admin_inquiries(actor, method, identity, part, query, data)
        raise AdminError(404, 'Admin endpoint not found.')

    def admin_loads(self, actor, method, identity, part, query, data):
        required(actor, 'loads.read' if method == 'GET' else 'loads.create' if method == 'POST' and not identity else 'loads.update')
        with self.connect() as db:
            if method == 'GET':
                if identity:
                    load = one(db, 'SELECT l.*,a.business_name AS carrier_name FROM admin_loads l JOIN accounts a ON a.id=l.carrier_id WHERE l.id=?', (identity,))
                    load['documents'] = rows(db, 'SELECT id,document_type,file_name,mime_type,size_bytes,created_at FROM load_documents WHERE load_id=? ORDER BY created_at DESC', (identity,))
                    load['dispatch_fee_cents'] = fee(load['gross_cents'])
                    return {'load': load}
                where, args = [], []
                if query.get('carrierId'):
                    where.append('l.carrier_id=?'); args.append(query['carrierId'])
                status = query.get('status', 'active')
                if status == 'active': where.append("l.status<>'completed'")
                elif status == 'completed': where.append("l.status='completed'")
                elif status != 'all': raise AdminError(400, 'Invalid load group.')
                sql = 'SELECT l.*,a.business_name AS carrier_name FROM admin_loads l JOIN accounts a ON a.id=l.carrier_id'
                items = rows(db, sql + (' WHERE ' + ' AND '.join(where) if where else '') + ' ORDER BY l.created_at DESC,l.id', args)
                for item in items: item['dispatch_fee_cents'] = fee(item['gross_cents'])
                return {'loads': items}
            if method == 'POST' and len(part) == 3 and part[2] == 'documents':
                one(db, 'SELECT id FROM admin_loads WHERE id=?', (identity,))
                kind = text(data, 'documentType', 32, True)
                if kind not in ('rate_confirmation','bol','pod'): raise AdminError(400, 'Choose Rate Confirmation, BOL or POD.')
                name, mime = text(data,'fileName',200,True), text(data,'mimeType',100,True)
                try: content = base64.b64decode(data.get('base64',''), validate=True)
                except (binascii.Error, ValueError, TypeError): raise AdminError(400, 'Invalid file content.') from None
                signatures = {'application/pdf': content.startswith(b'%PDF-'), 'image/png': content.startswith(b'\x89PNG\r\n\x1a\n'),
                              'image/jpeg': content.startswith(b'\xff\xd8\xff'), 'image/gif': content.startswith((b'GIF87a',b'GIF89a')),
                              'image/webp': content.startswith(b'RIFF') and content[8:12] == b'WEBP'}
                if not signatures.get(mime) or not 0 < len(content) <= (50 if mime == 'application/pdf' else 20)*1024*1024:
                    raise AdminError(400, 'Use a valid PDF (up to 50 MB) or JPEG/PNG/GIF/WebP image (up to 20 MB).')
                name = name.replace('\\','/').split('/')[-1].replace('\r','').replace('\n','')
                doc_id = secrets.token_hex(16)
                db.execute('INSERT INTO load_documents VALUES (?,?,?,?,?,?,?,?,?)', (doc_id,identity,kind,name,mime,len(content),content,stamp(),actor['id']))
                return {'id': doc_id}
            if method == 'POST' and not identity:
                carrier = text(data,'carrierId',100,True)
                one(db, "SELECT id FROM accounts WHERE id=? AND role='carrier' AND email_verified=1", (carrier,))
                load_id, now = secrets.token_hex(16), stamp()
                db.execute('INSERT INTO admin_loads (id,carrier_id,load_number,commodity,gross_cents,status,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)',
                           (load_id,carrier,text(data,'loadNumber',120,True),text(data,'commodity',200,True),amount(data,'grossCents'),'recorded',now,now))
                return {'id': load_id}
            if method == 'PATCH' and identity:
                db.execute('BEGIN IMMEDIATE')
                load = one(db,'SELECT * FROM admin_loads WHERE id=?',(identity,))
                if type(data.get('version')) is not int or data['version'] != load['version']: raise AdminError(409, 'This load changed. Reload before editing.')
                if set(data)-{'version','loadNumber','commodity','grossCents','status'}: raise AdminError(400,'Unsupported load field.')
                new_status = data.get('status',load['status'])
                if new_status != load['status'] and (load['status']=='completed' or LOAD_STATUSES.index(load['status'])+1 >= len(LOAD_STATUSES) or LOAD_STATUSES[LOAD_STATUSES.index(load['status'])+1] != new_status):
                    raise AdminError(409,'Loads move from recorded to in transit, delivered, then completed.')
                if new_status == 'completed' and not rows(db,"SELECT id FROM load_documents WHERE load_id=? AND document_type='pod'",(identity,)):
                    raise AdminError(409,'Attach a POD to this load before completing it.')
                now = stamp()
                db.execute('UPDATE admin_loads SET load_number=?,commodity=?,gross_cents=?,status=?,updated_at=?,delivered_at=?,completed_at=?,pod_confirmed_by=?,version=version+1 WHERE id=?',
                           (text(data,'loadNumber',120,True) if 'loadNumber' in data else load['load_number'],text(data,'commodity',200,True) if 'commodity' in data else load['commodity'],amount(data,'grossCents') if 'grossCents' in data else load['gross_cents'],new_status,now,
                            load['delivered_at'] or (now if new_status in ('delivered','completed') else None),load['completed_at'] or (now if new_status=='completed' else None),actor['id'] if new_status=='completed' else None,identity))
                return {'ok': True}
        raise AdminError(405,'Unsupported load action.')

    def verification_item(self, row):
        result = json.loads(row['result']) if row['result'] else {'status':'pending','sources':[]}
        return {**row, 'result': result}

    def admin_verifications(self, actor, method, identity, data):
        permission = 'read' if method=='GET' else 'delete' if method=='DELETE' or identity in ('bulk-delete','cleanup') else 'verify' if identity else 'create'
        required(actor,'carrier_verifications.'+permission)
        if method=='POST' and identity=='verify':
            ids = data.get('ids')
            if not isinstance(ids,list) or not 1<=len(ids)<=100 or any(not isinstance(v,str) for v in ids) or len(set(ids))!=len(ids): raise AdminError(400,'Select up to 100 unique records.')
            for item_id in ids:
                with self.connect() as db: row = one(db,'SELECT * FROM admin_verifications WHERE id=?',(item_id,))
                try:
                    found = self.admin_lookup(row['dot'])
                    result = {**found, 'status':'verified' if str(found.get('dotStatus','')).lower()=='active' and str(found.get('authorityStatus','')).lower()=='active' else 'unverified', 'sources':['apps-script']}
                except Exception:
                    result = {'status':'unverified','sources':[],'lookupFailed':True,'reason':'Carrier lookup unavailable or record not found. Try again.'}
                with self.connect() as db:
                    db.execute('UPDATE admin_verifications SET result=?,verified_at=? WHERE id=?',(json.dumps(result),stamp(),item_id))
                    if not result.get('lookupFailed'):
                        self.upsert_lead(db,result.get('businessName') or row['name'],result.get('email',''),result.get('phone',''),row['dot'],result.get('mcNumber') or row['mc'],'verification')
            return {'updated': len(ids)}
        with self.connect() as db:
            if method=='GET': return {'items':[self.verification_item(r) for r in rows(db,'SELECT * FROM admin_verifications ORDER BY created_at DESC')]}
            if method=='POST' and not identity:
                entries = data.get('rows')
                if not isinstance(entries,list) or not 1<=len(entries)<=100: raise AdminError(400,'Paste 1 to 100 carriers.')
                for item in entries:
                    if not isinstance(item,dict): raise AdminError(400,'Invalid carrier row.')
                    dot = text(item,'dot',8,True)
                    if not re.fullmatch(r'[0-9]{5,8}',dot): raise AdminError(400,'DOT numbers must contain 5 to 8 digits.')
                    db.execute('INSERT INTO admin_verifications (id,name,dot,mc,created_at) VALUES (?,?,?,?,?)',(secrets.token_hex(16),text(item,'name',120,True),dot,text(item,'mc',30),stamp()))
                return {'created':len(entries)}
            if method=='PATCH' and identity:
                one(db,'SELECT id FROM admin_verifications WHERE id=?',(identity,))
                db.execute('UPDATE admin_verifications SET notes=? WHERE id=?',(text(data,'notes',2000),identity));return {'ok':True}
            if method=='DELETE' and identity:
                db.execute('DELETE FROM admin_verifications WHERE id=?',(identity,));return {'ok':True}
            if method=='POST' and identity in ('bulk-delete','cleanup'):
                records = rows(db,'SELECT * FROM admin_verifications')
                selected = data.get('ids',[])
                if identity=='bulk-delete' and (not isinstance(selected,list) or not 1<=len(selected)<=100 or any(not isinstance(x,str) for x in selected)): raise AdminError(400,'Choose up to 100 records.')
                ids=[r['id'] for r in records if (r['id'] in selected if identity=='bulk-delete' else r['result'] and json.loads(r['result']).get('lookupFailed') is True)]
                for item_id in ids: db.execute('DELETE FROM admin_verifications WHERE id=?',(item_id,))
                return {'deleted':len(ids)}
        raise AdminError(405,'Unsupported verification action.')

    def upsert_lead(self, db, name, email, phone, dot, mc, source):
        found = rows(db,"SELECT id FROM admin_leads WHERE (email<>'' AND email=?) OR (dot<>'' AND dot=?)",(email,dot))
        if found:
            db.execute("UPDATE admin_leads SET name=?,email=CASE WHEN ?<>'' THEN ? ELSE email END,phone=CASE WHEN ?<>'' THEN ? ELSE phone END,mc=?,updated_at=? WHERE id=?",(name,email,email,phone,phone,mc,stamp(),found[0]['id']))
        else:
            now=stamp();db.execute('INSERT INTO admin_leads (id,name,email,phone,dot,mc,source,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)',(secrets.token_hex(16),name,email,phone,dot,mc,source,now,now))

    def admin_crm(self, actor, method, identity, query, data):
        required(actor,'carrier_leads.read' if method=='GET' else 'carrier_leads.update')
        with self.connect() as db:
            if method=='GET':
                self.sync_registration_leads(db)
                items=rows(db,'SELECT * FROM admin_leads ORDER BY updated_at DESC')
                q=query.get('q','').lower();status=query.get('status','')
                items=[r for r in items if (not q or q in ' '.join(str(v) for v in r.values()).lower()) and (not status or r['status']==status)]
                if identity=='export':
                    required(actor,'carrier_leads.export')
                    if len(items)>10000: raise AdminError(400,'Narrow your filters to export up to 10,000 leads.')
                    import csv,io
                    stream=io.StringIO();writer=csv.writer(stream);writer.writerow(['Name','Email','Phone','DOT','MC','Source','Status'])
                    for r in items:
                        writer.writerow([("'"+str(r[k]) if str(r[k]).startswith(('=','+','-','@')) else r[k]) for k in ['name','email','phone','dot','mc','source','status']])
                    content=stream.getvalue()
                    if len(content.encode())>10*1024*1024: raise AdminError(400,'Narrow your filters to export a file smaller than 10 MB.')
                    return {'_csv':content}
                page=max(1,min(int(query.get('page','1')),max(1,(len(items)+24)//25)))
                return {'items':items[(page-1)*25:page*25], 'total':len(items),'page':page,'pageSize':25}
            if method=='PATCH' and identity:
                lead=one(db,'SELECT * FROM admin_leads WHERE id=?',(identity,))
                status=data.get('status',lead['status'])
                if status not in ('new','contacted','onboarded','archived'): raise AdminError(400,'Invalid lead status.')
                for key in ('motusFollowUp','fmcsaFollowUp'):
                    if key in data and type(data[key]) is not bool: raise AdminError(400,'Invalid follow-up flag.')
                db.execute('UPDATE admin_leads SET status=?,notes=?,motus_follow_up=?,fmcsa_follow_up=?,updated_at=? WHERE id=?',(status,text(data,'notes',2000) if 'notes' in data else lead['notes'],data.get('motusFollowUp',lead['motus_follow_up']),data.get('fmcsaFollowUp',lead['fmcsa_follow_up']),stamp(),identity));return {'ok':True}
        raise AdminError(405,'Unsupported CRM action.')

    def admin_customers(self, actor, method, data):
        permission = 'service_requests.read' if method == 'GET' else 'service_requests.update'
        billing_permission = 'invoice_payments.read' if method == 'GET' else 'invoice_payments.create'
        if permission not in actor['permissions'] and billing_permission not in actor['permissions']:
            raise AdminError(403, 'Customer access is required.')
        with self.connect() as db:
            if method == 'GET':
                return {'customers': rows(db, 'SELECT * FROM billing_carriers ORDER BY name')}
            if method != 'POST':
                raise AdminError(405, 'Unsupported customer action.')
            contact = text(data, 'contactName', 120)
            company = text(data, 'companyName', 160)
            if not contact and not company:
                raise AdminError(400, 'Enter a customer name or company name.')
            email = email_value(data)
            db.execute('BEGIN IMMEDIATE')
            if rows(db, 'SELECT id FROM billing_carriers WHERE lower(email)=?', (email,)):
                raise AdminError(409, 'A customer with this email already exists. Select the existing customer.')
            identity = secrets.token_hex(16)
            db.execute('INSERT INTO billing_carriers (id,name,email,address,contact_name,company_name) VALUES (?,?,?,?,?,?)',
                       (identity,company or contact,email,'',contact,company))
            return {'id': identity}

    def lookup_invoice(self, data, address):
        # Shared SQLite limit survives restarts and applies across server threads.
        now = int(time.time()); client = hashlib.sha256(address.encode()).hexdigest()
        blocked = False
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM invoice_lookup_limits WHERE window_start<?', (now-60,))
            previous = db.execute('SELECT window_start,attempts FROM invoice_lookup_limits WHERE client=?', (client,)).fetchone()
            if previous and previous[0] > now-30 and previous[1] >= 5:
                blocked = True
            elif previous and previous[0] > now-30:
                db.execute('UPDATE invoice_lookup_limits SET attempts=attempts+1 WHERE client=?', (client,))
            else:
                db.execute('INSERT OR REPLACE INTO invoice_lookup_limits VALUES (?,?,1)', (client,now))
        if blocked:
            raise AdminError(429, 'Too many attempts. Please wait 30 seconds and try again.')
        raw = text(data, 'invoiceNumber', 120, True)
        try:
            number = invoice_number(raw)
        except AdminError:
            raise AdminError(404, 'Invoice not found. Please check your invoice number.')
        with self.connect() as db:
            matches = [r for r in rows(db, "SELECT id,invoice_number,balance_cents,currency,checkout_url,due_date,status FROM admin_invoices WHERE checkout_url<>''")
                       if re.sub(r'\s+', '', r['invoice_number'].lstrip('#')).upper() == number]
        if len(matches) != 1 or matches[0]['status'] == 'paid':
            raise AdminError(404, 'Invoice not found. Please check your invoice number or contact our team.')
        row = matches[0]
        policy = current_policy(); token = secrets.token_urlsafe(32)
        with self.connect() as db:
            db.execute('DELETE FROM invoice_consent_tokens WHERE expires_at<?', (now,))
            db.execute('INSERT INTO invoice_consent_tokens VALUES (?,?,?,?,?,?,?)',
                (hashlib.sha256(token.encode()).hexdigest(), row['id'], json.dumps(row, sort_keys=True),
                 policy['version'], policy['hash'], policy['text'], now+900))
        return {'invoiceNumber': row['invoice_number'], 'amountCents': row['balance_cents'], 'currency': row['currency'],
                'dueDate': row['due_date'], 'acceptanceToken': token, 'policyVersion': policy['version']}

    def accept_invoice_policy(self, data, address=''):
        try:
            address = str(ipaddress.ip_address(address)) if address else ''
        except ValueError:
            raise AdminError(400, 'Invalid request address.')
        if data.get('accepted') is not True:
            raise AdminError(400, 'Accept the No Refund Policy to continue.')
        names = []
        for key in ('firstName', 'lastName'):
            name = ' '.join(text(data, key, 80, True).split())
            if not any(c.isalpha() for c in name) or any(unicodedata.category(c)[0] not in ('L', 'M') and c not in " '-.’" for c in name):
                raise AdminError(400, 'Enter a valid cardholder first and last name.')
            names.append(name)
        first_name, last_name = names
        initials = '.'.join(next(c for c in name if c.isalpha()).upper() for name in names) + '.'
        token = text(data, 'acceptanceToken', 128, True)
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            pending = next(iter(rows(db, 'SELECT * FROM invoice_consent_tokens WHERE token_hash=?', (digest,))), None)
            if not pending or pending['expires_at'] <= int(time.time()):
                raise AdminError(409, 'This invoice session expired. Fetch the invoice again.')
            row = next(iter(rows(db, 'SELECT id,invoice_number,balance_cents,currency,checkout_url,due_date,status FROM admin_invoices WHERE id=?', (pending['invoice_id'],))), None)
            policy = current_policy()
            if not row or row['status']=='paid' or json.dumps(row, sort_keys=True)!=pending['snapshot'] or policy['hash']!=pending['policy_hash']:
                raise AdminError(409, 'The invoice or policy changed. Fetch the invoice again.')
            record = next(iter(rows(db, 'SELECT * FROM invoice_acceptances WHERE token_hash=?', (digest,))), None)
            if record and (record['first_name'], record['last_name']) != (first_name, last_name):
                raise AdminError(409, 'This acceptance was already saved with another name. Fetch the invoice again.')
            if not record:
                identity = secrets.token_hex(16)
                db.execute('INSERT INTO invoice_acceptances (id,token_hash,invoice_id,invoice_number,policy_version,policy_hash,policy_text,consent_text,accepted_at,checkout_url,ip_address,first_name,last_name,initials,issuer_name) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (identity, digest, row['id'], row['invoice_number'], pending['policy_version'],
                     pending['policy_hash'], pending['policy_text'], CONSENT, stamp(), goflex_url(row['checkout_url']), address, first_name, last_name, initials, 'RigVerge LLC'))
                record = one(db, 'SELECT * FROM invoice_acceptances WHERE id=?', (identity,))
        return {'acceptanceId': record['id'], 'acceptedAt': record['accepted_at'], 'checkoutUrl': record['checkout_url']}

    def admin_acceptances(self, actor, identity, query):
        required(actor, 'invoice_payments.read')
        with self.connect() as db:
            if identity:
                if identity == 'latest':
                    invoice_id = text(query, 'invoiceId', 64, True)
                    record = one(db, 'SELECT * FROM invoice_acceptances WHERE invoice_id=? ORDER BY accepted_at DESC,rowid DESC LIMIT 1', (invoice_id,))
                    addresses = rows(db, "SELECT ip_address FROM invoice_acceptances WHERE invoice_id=? AND ip_address<>'' GROUP BY ip_address ORDER BY MIN(rowid)", (invoice_id,))
                    record['ip_addresses'] = [r['ip_address'] for r in addresses]
                else:
                    record = one(db, 'SELECT * FROM invoice_acceptances WHERE id=?', (identity,))
                content = receipt_pdf(record)
                return {'_download': {'content': content, 'size_bytes': len(content), 'mime_type': 'application/pdf',
                                      'file_name': 'policy-acceptance-'+record['id']+'.pdf'}}
            identity = text(query, 'invoiceId', 64, True)
            return {'acceptances': rows(db, 'SELECT id,invoice_number,policy_version,accepted_at,ip_address,first_name,last_name,initials FROM invoice_acceptances WHERE invoice_id=? ORDER BY accepted_at DESC,rowid DESC', (identity,))}

    def admin_billing(self, actor, method, resource, identity, query, data):
        required(actor,'invoice_payments.read' if method=='GET' else 'invoice_payments.update' if method=='PATCH' else 'invoice_payments.create')
        with self.connect() as db:
            if resource=='billing-carriers' and method=='POST':
                carrier_id=secrets.token_hex(16)
                db.execute('INSERT INTO billing_carriers (id,name,email,address) VALUES (?,?,?,?)',(carrier_id,text(data,'name',160,True),email_value(data),text(data,'address',300,True)))
                return {'id':carrier_id}
            if method=='GET':
                status=query.get('status','all')
                if status not in ('all','unpaid','paid','failed'): raise AdminError(400,'Invalid invoice status.')
                invoices=rows(db,'SELECT * FROM admin_invoices'+(' WHERE status=?' if status!='all' else '')+' ORDER BY created_at DESC', (status,) if status!='all' else ())
                for invoice in invoices: invoice['attempts']=rows(db,'SELECT * FROM payment_attempts WHERE invoice_id=? ORDER BY created_at DESC',(invoice['id'],))
                return {'invoices':invoices,'carriers':self.carrier_choices(db),'savedCarriers':rows(db,'SELECT * FROM billing_carriers ORDER BY name'), 'providerConnected':False}
            if set(data)-{'carrierId','savedCarrierId','invoiceNumber','balanceCents','checkoutUrl','dueDate'}:
                raise AdminError(400,'Invoice status and payment confirmation cannot be edited manually.')
            if method in ('POST','PATCH'):
                db.execute('BEGIN IMMEDIATE')
                old=one(db,'SELECT * FROM admin_invoices WHERE id=?',(identity,)) if method=='PATCH' else None
                if old and old['status']!='unpaid': raise AdminError(409,'Only unpaid invoices can be edited.')
                carrier=text(data,'carrierId',100) if 'carrierId' in data or not old else old['carrier_id']
                saved=text(data,'savedCarrierId',100) if 'savedCarrierId' in data or not old else old['saved_carrier_id']
                if bool(carrier)==bool(saved): raise AdminError(400,'Choose exactly one registered or saved carrier.')
                name=one(db,"SELECT business_name AS name FROM accounts WHERE id=? AND role='carrier'",(carrier,))['name'] if carrier else one(db,'SELECT name FROM billing_carriers WHERE id=?',(saved,))['name']
                number=invoice_number(text(data,'invoiceNumber',120,True)) if 'invoiceNumber' in data or not old else old['invoice_number']
                balance=amount(data,'balanceCents') if 'balanceCents' in data or not old else old['balance_cents']
                checkout = goflex_url(text(data,'checkoutUrl',500)) if 'checkoutUrl' in data else (old['checkout_url'] if old else '')
                due = text(data,'dueDate',10) if 'dueDate' in data else (old['due_date'] if old else '')
                if due:
                    try:
                        if datetime.strptime(due, '%Y-%m-%d').strftime('%Y-%m-%d') != due: raise ValueError()
                    except ValueError:
                        raise AdminError(400, 'Use a valid due date in YYYY-MM-DD format.')
                for existing in rows(db, 'SELECT id,invoice_number,checkout_url FROM admin_invoices WHERE id<>?', (identity,)):
                    if re.sub(r'\s+', '', existing['invoice_number'].lstrip('#')).upper() == number:
                        raise AdminError(409, 'This invoice number already exists.')
                    if checkout and existing['checkout_url'] == checkout:
                        raise AdminError(409, 'This GoFlex checkout link is already saved.')
                if old:
                    db.execute('UPDATE admin_invoices SET carrier_id=?,saved_carrier_id=?,carrier_name=?,invoice_number=?,balance_cents=?,updated_at=?,checkout_url=?,due_date=? WHERE id=?',(carrier or None,saved or None,name,number,balance,stamp(),checkout,due,identity))
                else:
                    identity,now=secrets.token_hex(16),stamp()
                    db.execute('INSERT INTO admin_invoices (id,carrier_id,saved_carrier_id,carrier_name,invoice_number,balance_cents,created_at,updated_at,created_by,checkout_url,due_date) VALUES (?,?,?,?,?,?,?,?,?,?,?)',(identity,carrier or None,saved or None,name,number,balance,now,now,actor['id'],checkout,due))
                return {'id':identity}
        raise AdminError(405,'Unsupported billing action.')

    def admin_users(self, actor, method, identity, query, data):
        required(actor,owner=True)
        with self.connect() as db:
            if method=='GET':
                items=rows(db,"SELECT id,email,business_name,email_verified,banned,ban_reason,is_active,created_at FROM accounts WHERE role='carrier' ORDER BY created_at DESC")
                q=query.get('q','').lower();verification=query.get('verification','all');restriction=query.get('restriction','all')
                items=[r for r in items if (not q or q in (r['email']+' '+r['business_name']).lower()) and (verification=='all' or bool(r['email_verified'])==(verification=='verified')) and (restriction=='all' or bool(r['banned'])==(restriction=='banned'))]
                return {'items':items}
            if method=='PATCH':
                user=one(db,'SELECT id,role FROM accounts WHERE id=?',(identity,))
                if user['role']!='carrier' or user['id']==actor['id']: raise AdminError(403,'Staff and admin accounts cannot be restricted here.')
                action=data.get('action')
                if action not in ('ban','unban'): raise AdminError(400,'Choose ban or unban.')
                reason=text(data,'reason',500,action=='ban')
                db.execute('UPDATE accounts SET banned=?,ban_reason=? WHERE id=?',(action=='ban',reason if action=='ban' else '',identity))
                db.execute('DELETE FROM sessions WHERE account_id=?',(identity,));return {'ok':True}
        raise AdminError(405,'Unsupported user action.')

    def validate_permissions(self, data):
        permissions=data.get('permissions',[])
        if not isinstance(permissions,list) or any(not isinstance(p,str) or p not in PERMISSIONS for p in permissions) or len(permissions)!=len(set(permissions)):
            raise AdminError(400,'Choose valid, unique permissions.')
        return permissions

    def admin_controls(self, actor, method, resource, identity, data, origin):
        with self.connect() as db:
            if resource=='modules':
                if method=='GET':
                    return {'catalog':[{'key':key,'label':label,'permissions':permissions} for key,(label,permissions) in MODULES.items()],
                            'states':rows(db,'SELECT * FROM admin_modules'),'policies':rows(db,'SELECT * FROM admin_module_policies'),
                            'staff':rows(db,"SELECT id,email,business_name,role FROM accounts WHERE role IN ('employee','sub_admin') AND is_active=1")}
                if method=='PUT':
                    entries=data.get('modules')
                    if not isinstance(entries,list) or len(entries)>len(MODULES): raise AdminError(400,'Invalid module settings.')
                    seen=set()
                    for item in entries:
                        if not isinstance(item,dict) or not isinstance(item.get('key'),str) or item['key'] not in MODULES or item['key'] in seen or type(item.get('enabled')) is not bool: raise AdminError(400,'Invalid module setting.')
                        seen.add(item['key']);policies=item.get('policies',[])
                        if not isinstance(policies,list) or len(policies)>102: raise AdminError(400,'Too many policy overrides.')
                        subjects=set()
                        for policy in policies:
                            if not isinstance(policy,dict): raise AdminError(400,'Invalid policy override.')
                            subject=policy.get('subject','') if isinstance(policy,dict) else ''
                            if not isinstance(subject,str) or subject in subjects or policy.get('effect') not in ('inherit','allow','deny'): raise AdminError(400,'Invalid policy override.')
                            subjects.add(subject)
                            if subject not in ('role:employee','role:sub_admin'):
                                if not subject.startswith('user:') or not rows(db,"SELECT id FROM accounts WHERE id=? AND role IN ('employee','sub_admin')",(subject[5:],)): raise AdminError(400,'Choose an existing staff account.')
                        db.execute('INSERT OR REPLACE INTO admin_modules VALUES (?,?)',(item['key'],item['enabled']))
                        db.execute('DELETE FROM admin_module_policies WHERE module=?',(item['key'],))
                        for policy in policies: db.execute('INSERT INTO admin_module_policies VALUES (?,?,?)',(item['key'],policy['subject'],policy['effect']))
                    return {'ok':True}
            if resource=='staff':
                if method=='GET':
                    staff=rows(db,"SELECT id,email,business_name,role,permissions,is_active FROM accounts WHERE role IN ('employee','sub_admin') ORDER BY business_name")
                    for item in staff: item['permissions']=json.loads(item['permissions'])
                    invites=rows(db,'SELECT email,name,account_type,permissions,expires_at,created_at FROM staff_invites ORDER BY created_at DESC')
                    for item in invites: item['permissions']=json.loads(item['permissions'])
                    return {'items':staff,'invites':invites,'permissionKeys':PERMISSIONS}
                if method=='POST':
                    email=email_value(data);name=text(data,'name',120,True);role=text(data,'accountType',30,True);permissions=self.validate_permissions(data)
                    if role not in ('employee','sub_admin'): raise AdminError(400,'Choose employee or sub-admin.')
                    if rows(db,"SELECT id FROM accounts WHERE email=? AND role='admin'",(email,)): raise AdminError(403,'A full administrator cannot be reassigned through staff invites.')
                    token=secrets.token_urlsafe(32);url=origin+'/invite/?token='+quote(token)
                    try: self.send_notice(email,'RigVerge staff invitation','You have been invited as '+role.replace('_',' ')+'.\nOpen this link within 24 hours to set or confirm your account password:\n'+url+'\n\nIf you did not expect this invitation, ignore it.')
                    except EmailUnavailable as error: raise AdminError(503,str(error)) from None
                    db.execute('DELETE FROM staff_invites WHERE email=?',(email,))
                    db.execute('INSERT INTO staff_invites VALUES (?,?,?,?,?,?,?)',(hashlib.sha256(token.encode()).hexdigest(),email,name,role,json.dumps(permissions),int(time.time())+86400,stamp()))
                    return {'sent':True}
                if method=='PATCH' and identity:
                    staff=one(db,'SELECT * FROM accounts WHERE id=?',(identity,))
                    if staff['role'] not in ('employee','sub_admin'): raise AdminError(403,'Choose an employee or sub-admin.')
                    permissions=self.validate_permissions(data) if 'permissions' in data else json.loads(staff['permissions'])
                    role=data.get('accountType',staff['role']);active=data.get('isActive',bool(staff['is_active']))
                    if role not in ('employee','sub_admin') or type(active) is not bool: raise AdminError(400,'Invalid staff settings.')
                    db.execute('UPDATE accounts SET role=?,permissions=?,is_active=? WHERE id=?',(role,json.dumps(permissions),active,identity))
                    db.execute('DELETE FROM sessions WHERE account_id=?',(identity,));return {'ok':True}
        raise AdminError(405,'Unsupported control action.')

    def invitation_info(self, token):
        if not isinstance(token,str) or not 20<=len(token)<=128: raise AdminError(404,'Invitation not found.')
        with self.connect() as db:
            invite=one(db,'SELECT email,name,account_type,expires_at FROM staff_invites WHERE token_hash=? AND expires_at>?',(hashlib.sha256(token.encode()).hexdigest(),int(time.time())))
            existing=rows(db,'SELECT password_hash FROM accounts WHERE email=?',(invite['email'],))
        return {**invite,'existingAccount':bool(existing and existing[0]['password_hash'])}

    def accept_invitation(self, data):
        token=text(data,'token',128,True);password=data.get('password')
        if not isinstance(password,str) or not 12<=len(password)<=128: raise AdminError(400,'Use a password of 12 to 128 characters.')
        digest=hashlib.sha256(token.encode()).hexdigest()
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            invite=one(db,'SELECT * FROM staff_invites WHERE token_hash=? AND expires_at>?',(digest,int(time.time())))
            existing=rows(db,'SELECT * FROM accounts WHERE email=?',(invite['email'],))
            if existing and existing[0]['role']=='admin': raise AdminError(403,'A full administrator cannot accept this staff invitation.')
            if existing and existing[0]['password_hash'] and not check_password(password,existing[0]['password_hash']): raise AdminError(401,'Use your existing account password to accept the invitation.')
            if existing:
                identity=existing[0]['id']
                db.execute('UPDATE accounts SET role=?,permissions=?,email_verified=1,is_active=1,password_hash=? WHERE id=?',(invite['account_type'],invite['permissions'],existing[0]['password_hash'] or hash_password(password),identity))
            else:
                identity=secrets.token_hex(16)
                db.execute('INSERT INTO accounts (id,email,business_name,dot_number,mc_number,address,email_verified,created_at,password_hash,role,permissions) VALUES (?,?,?,\'\',\'\',\'\',1,?,?,?,?)',(identity,invite['email'],invite['name'],int(time.time()),hash_password(password),invite['account_type'],invite['permissions']))
            db.execute('DELETE FROM sessions WHERE account_id=?',(identity,))
            db.execute('DELETE FROM staff_invites WHERE token_hash=?',(digest,))
        return {'ok':True}

    def submit_inquiry(self, data):
        name=text(data,'name',120,True);email=email_value(data);state=text(data,'state',100,True)
        phone = ''; dot = ''
        if data.get('intakeType') == 'carrier_callback':
            phone = text(data,'phone',40,True)
            if not 10 <= len(re.sub(r'\D', '', phone)) <= 15:
                raise AdminError(400, 'Enter a phone number with 10 to 15 digits.')
            no_dot = data.get('noDot') is True
            dot = '' if no_dot else text(data,'dot',8,True)
            if not no_dot and not re.fullmatch(r'[0-9]{1,8}', dot):
                raise AdminError(400, 'Enter a valid USDOT number or select the no-DOT option.')
            message = 'Carrier callback request\nPhone: '+phone+'\nUSDOT: '+(dot or 'Not yet available')
        else:
            message=text(data,'message',4000,True)
        identity=secrets.token_hex(16);reference='GAS-'+secrets.token_hex(4).upper()
        with self.connect() as db:
            db.execute('INSERT INTO service_inquiries (id,reference,name,email,state,message,campaign_source,campaign_name,created_at) VALUES (?,?,?,?,?,?,?,?,?)',(identity,reference,name,email,state,message,text(data,'campaignSource',200),text(data,'campaignName',200),stamp()))
            self.upsert_lead(db,name,email,phone,dot,'','service_inquiry')
        # Persist first: an SMTP outage must never lose the visitor's inquiry.
        notification='failed'
        try:
            if self.notification_email:
                self.send_notice(self.notification_email,'Service inquiry '+reference,name+'\n'+email+'\n'+state+'\n'+message)
                notification='sent'
        except EmailUnavailable:
            pass
        with self.connect() as db:
            db.execute('UPDATE service_inquiries SET notification=? WHERE id=?',(notification,identity))
        return {'reference':reference}

    def admin_inquiries(self, actor, method, identity, part, query, data):
        permission='read' if method=='GET' else 'reply' if len(part)>2 and part[2]=='reply' else 'update'
        required(actor,'service_requests.'+permission)
        with self.connect() as db:
            if method=='GET':
                if identity:return {'inquiry':one(db,'SELECT * FROM service_inquiries WHERE id=?',(identity,))}
                all_items=rows(db,'SELECT * FROM service_inquiries ORDER BY created_at DESC')
                groups={key:{} for key in ('state','campaign_source','campaign_name')}
                for item in all_items:
                    for key in groups:
                        label=item[key] or 'Unknown';groups[key][label]=groups[key].get(label,0)+1
                q=query.get('q','').lower();status=query.get('status','')
                items=[r for r in all_items if (not q or q in (r['reference']+' '+r['email']+' '+r['name']).lower()) and (not status or r['status']==status)]
                for key in ('state','campaign_source','campaign_name'):
                    if query.get(key):items=[r for r in items if r[key].lower()==query[key].lower()]
                return {'items':items,'summary':{'submittedInquiryCount':len(all_items),**groups}}
            inquiry=one(db,'SELECT * FROM service_inquiries WHERE id=?',(identity,))
            if method=='POST' and len(part)>2 and part[2] in ('reply','retry'):
                if part[2]=='reply':
                    subject=text(data,'subject',160,True);message=text(data,'message',4000,True);recipient=inquiry['email']
                else:
                    subject='Service inquiry '+inquiry['reference'];message=inquiry['name']+'\n'+inquiry['email']+'\n'+inquiry['message'];recipient=self.notification_email
                    if not recipient:raise AdminError(503,'Configure a business notification email first.')
                try:self.send_notice(recipient,subject,message)
                except EmailUnavailable as error:raise AdminError(503,str(error)) from None
                if part[2]=='retry':db.execute("UPDATE service_inquiries SET notification='sent' WHERE id=?",(identity,))
                return {'sent':True}
            if method=='PATCH':
                db.execute('BEGIN IMMEDIATE')
                inquiry=one(db,'SELECT * FROM service_inquiries WHERE id=?',(identity,))
                if type(data.get('version')) is not int or data['version']!=inquiry['version']:raise AdminError(409,'This inquiry changed. Reload it before saving.')
                status=data.get('status',inquiry['status']);transitions={'received':['in_progress','declined'],'in_progress':['processed','declined'],'processed':['in_progress'],'declined':['in_progress']}
                if status!=inquiry['status'] and status not in transitions[inquiry['status']]:raise AdminError(409,'Invalid inquiry status transition.')
                history=json.loads(inquiry['history'])
                if status!=inquiry['status']:history.append({'from':inquiry['status'],'to':status,'at':stamp(),'by':actor['email']})
                db.execute('UPDATE service_inquiries SET status=?,note=?,history=?,version=version+1 WHERE id=?',(status,text(data,'note',2000),json.dumps(history),identity));return {'ok':True}
        raise AdminError(405,'Unsupported inquiry action.')
