import json
import sqlite3
import unittest
import test_admin_modules as fixtures
from admin_backend import AdminError
import server

class GoFlexTests(unittest.TestCase):
    setUpClass=classmethod(fixtures.AdminModulesTests.setUpClass.__func__)
    setUp=fixtures.AdminModulesTests.setUp
    tearDown=fixtures.AdminModulesTests.tearDown
    account=fixtures.AdminModulesTests.account
    api=fixtures.AdminModulesTests.api
    http_request=fixtures.AdminModulesTests.http_request
    rejects=fixtures.AdminModulesTests.rejects
    url='https://app.trygoflex.com/invoice/checkout/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
    def customer(self):
        return self.api('customers',{'companyName':'Phone Customer LLC','email':'BILLING@example.com'})['id']
    def invoice(self,**changes):
        data=dict(savedCarrierId=self.customer(),invoiceNumber=' # inv-123 ',balanceCents=2500,checkoutUrl=self.url,dueDate='2026-11-30')
        return self.api('invoices',data|changes)['id']
    def test_account_free_customer_and_invoice_lookup_privacy(self):
        identity=self.invoice()
        with self.app.connect() as db:
            row=db.execute('SELECT name,email,address,contact_name,company_name FROM billing_carriers').fetchone()
            self.assertEqual(tuple(row),('Phone Customer LLC','billing@example.com','','','Phone Customer LLC'))
            self.assertEqual(db.execute("SELECT count(*) FROM accounts WHERE email='billing@example.com'").fetchone()[0],0)
        status,body,_headers=self.http_request('/api/invoices/lookup',{'invoiceNumber':' #inv-123 '})
        self.assertEqual(status,200);data=json.loads(body)
        self.assertEqual(set(data),{'invoiceNumber','amountCents','currency','acceptanceToken','policyVersion','dueDate'})
        self.assertNotIn('checkoutUrl',data);self.assertEqual(data['amountCents'],2500)
        self.assertEqual(self.api('invoices')['invoices'][0]['status'],'unpaid')
    def test_customer_validation_and_case_insensitive_duplicate(self):
        self.rejects(400,lambda:self.api('customers',{'email':'x@example.com'}))
        self.rejects(400,lambda:self.api('customers',{'contactName':'Name','email':'bad'}))
        self.customer()
        self.rejects(409,lambda:self.api('customers',{'contactName':'Other','email':'billing@EXAMPLE.com'}))
        identity=self.api('customers',{'contactName':'Contact only','email':'other@example.com'})['id']
        self.assertTrue(identity)
    def test_invoice_url_number_and_date_validation(self):
        customer=self.customer()
        base=dict(savedCarrierId=customer,invoiceNumber='INV-1',balanceCents=2500)
        for bad in ['javascript:alert(1)','https://evil.example/invoice/checkout/a',self.url+'?x=1',self.url.replace('app.trygoflex.com','app.trygoflex.com.evil.example'),self.url.replace('https:','http:')]:
            self.rejects(400,lambda:self.api('invoices',base|dict(checkoutUrl=bad)))
        self.rejects(400,lambda:self.api('invoices',base|dict(dueDate='2026-02-30')))
        self.api('invoices',base|dict(checkoutUrl=self.url))
        self.rejects(409,lambda:self.api('invoices',base|dict(invoiceNumber='#inv-1',checkoutUrl=self.url.replace('aaaaaaaa','bbbbbbbb'))))
        self.rejects(409,lambda:self.api('invoices',base|dict(invoiceNumber='INV-2',checkoutUrl=self.url)))
    def test_edit_persistence_and_legacy_invoice_not_public(self):
        identity=self.invoice()
        self.api('invoices/'+identity,{'balanceCents':4000},'PATCH')
        restarted=server.Application(self.app.database)
        found=restarted.lookup_invoice({'invoiceNumber':'INV-123'},'new-client')
        self.assertTrue(found['acceptanceToken']);self.assertEqual(found['amountCents'],4000)
        self.api('invoices/'+identity,{'checkoutUrl':''},'PATCH')
        with self.assertRaises(AdminError) as err:restarted.lookup_invoice({'invoiceNumber':'INV-123'},'new-client')
        self.assertEqual(err.exception.status,404)
    def test_rate_limit_shared_across_restarts_and_no_cross_origin(self):
        for _ in range(5):
            self.assertEqual(self.http_request('/api/invoices/lookup',{'invoiceNumber':'MISSING'})[0],404)
        self.assertEqual(self.http_request('/api/invoices/lookup',{'invoiceNumber':'MISSING'})[0],429)
        restarted=server.Application(self.app.database)
        with self.assertRaises(AdminError) as err:restarted.lookup_invoice({'invoiceNumber':'MISSING'},'127.0.0.1')
        self.assertEqual(err.exception.status,429)
        self.assertEqual(self.http_request('/api/invoices/lookup',{'invoiceNumber':'MISSING'},origin='https://evil.example')[0],403)
    def test_permissions_and_status_cannot_be_forged(self):
        self.rejects(403,lambda:self.api('customers',token=self.employee))
        self.rejects(403,lambda:self.api('customers',{'contactName':'X','email':'x@example.com'},token=self.carrier))
        identity=self.invoice()
        self.rejects(400,lambda:self.api('invoices/'+identity,{'status':'paid'},'PATCH'))
        self.assertEqual(self.http_request('/api/admin/customers')[0],401)
    def test_additive_migration_keeps_old_records(self):
        identity=self.invoice()
        with self.app.connect() as db:
            db.execute('DROP TABLE invoice_lookup_limits')
            db.execute('ALTER TABLE billing_carriers DROP COLUMN contact_name')
            db.execute('ALTER TABLE billing_carriers DROP COLUMN company_name')
            db.execute('ALTER TABLE admin_invoices DROP COLUMN checkout_url')
            db.execute('ALTER TABLE admin_invoices DROP COLUMN due_date')
        server.Application(self.app.database)
        row=self.api('invoices')['invoices'][0]
        self.assertEqual(row['id'],identity);self.assertEqual(row['checkout_url'],'')
        self.assertEqual(len(self.api('customers')['customers']),1)

    def test_acceptance_persists_is_idempotent_and_pdf_is_admin_only(self):
        identity=self.invoice()
        found=self.app.lookup_invoice({'invoiceNumber':'INV-123'},'acceptance-test')
        self.assertNotIn('checkoutUrl',found)
        data={'acceptanceToken':found['acceptanceToken'],'accepted':True,'firstName':'Fahad','lastName':'Ghauri'}
        status,body,_=self.http_request('/api/invoices/accept-policy',data)
        self.assertEqual(status,201);saved=json.loads(body)
        self.assertEqual(saved['checkoutUrl'],self.url)
        restarted=server.Application(self.app.database)
        self.assertEqual(restarted.accept_invoice_policy(data),saved)
        records=self.api('invoice-acceptances',query={'invoiceId':identity})['acceptances']
        self.assertEqual(len(records),1)
        self.assertEqual(records[0]['policy_version'],found['policyVersion'])
        path='/api/admin/invoice-acceptances/'+saved['acceptanceId']
        self.assertEqual(self.http_request(path)[0],401)
        self.assertEqual(self.http_request(path,token=self.employee)[0],403)
        status,pdf,headers=self.http_request(path,token=self.admin)
        self.assertEqual(status,200);self.assertEqual(headers['Content-Type'],'application/pdf')
        self.assertIn(b'Accepted via checkbox',pdf);self.assertIn(b'INV-123',pdf)
        self.assertIn(saved['acceptedAt'].encode(),pdf)
        self.assertIn(b'no-store',headers['Cache-Control'].encode())
        with self.app.connect() as db:
            self.assertEqual(db.execute('SELECT status FROM admin_invoices WHERE id=?',(identity,)).fetchone()[0],'unpaid')
            archived=db.execute('SELECT policy_hash,policy_text FROM invoice_acceptances').fetchone()
            import hashlib
            self.assertEqual(hashlib.sha256(archived[1].encode()).hexdigest(),archived[0])
        self.api('invoices/'+identity,{'invoiceNumber':'INV-CHANGED'},'PATCH')
        self.assertEqual(self.http_request(path,token=self.admin)[1],pdf)

    def test_acceptance_rejects_missing_false_forged_and_expired_tokens(self):
        self.invoice();found=self.app.lookup_invoice({'invoiceNumber':'INV-123'},'validation')
        data={'acceptanceToken':found['acceptanceToken']}
        for value in [False,'true',1,None]:
            self.rejects(400,lambda:self.app.accept_invoice_policy(data|{'accepted':value}))
        self.rejects(409,lambda:self.app.accept_invoice_policy({'acceptanceToken':'forged','accepted':True,'firstName':'Fahad','lastName':'Ghauri'}))
        with self.app.connect() as db:db.execute('UPDATE invoice_consent_tokens SET expires_at=0')
        self.rejects(409,lambda:self.app.accept_invoice_policy(data|{'accepted':True,'firstName':'Fahad','lastName':'Ghauri'}))
        self.assertEqual(self.http_request('/api/invoices/accept-policy',data|{'accepted':True,'firstName':'Fahad','lastName':'Ghauri'},origin='https://evil.example')[0],403)
        with self.app.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM invoice_acceptances').fetchone()[0],0)

    def test_acceptance_rejects_invoice_or_policy_changes(self):
        from unittest.mock import patch
        from policy_acceptance import current_policy
        identity=self.invoice();found=self.app.lookup_invoice({'invoiceNumber':'INV-123'},'changes')
        data={'acceptanceToken':found['acceptanceToken'],'accepted':True,'firstName':'Fahad','lastName':'Ghauri'}
        with patch('admin_backend.current_policy',return_value=current_policy()|{'hash':'changed'}):
            self.rejects(409,lambda:self.app.accept_invoice_policy(data))
        self.api('invoices/'+identity,{'balanceCents':3000},'PATCH')
        self.rejects(409,lambda:self.app.accept_invoice_policy(data))

    def test_latest_pdf_distinct_ips_and_unchanged_historical_receipt(self):
        identity=self.invoice()
        def accept(ip):
            session=self.app.lookup_invoice({'invoiceNumber':'INV-123'},'ip-test')
            return self.app.accept_invoice_policy({'accepted':True,'firstName':'Fahad','lastName':'Ghauri','acceptanceToken':session['acceptanceToken']},ip)
        first=accept('198.51.100.10')
        original=self.api('invoice-acceptances/'+first['acceptanceId'])['_download']['content']
        accept('198.51.100.10')
        latest=accept('2001:db8::2')
        saved=self.api('invoice-acceptances',query={'invoiceId':identity})['acceptances']
        self.assertEqual(len(saved),3);self.assertEqual(saved[0]['id'],latest['acceptanceId'])
        self.assertEqual(saved[0]['ip_address'],'2001:db8::2')
        pdf=self.api('invoice-acceptances/latest',query={'invoiceId':identity})['_download']['content']
        self.assertIn(latest['acceptedAt'].encode(),pdf)
        self.assertIn(b'IP address 1: 198.51.100.10',pdf)
        self.assertIn(b'IP address 2: 2001:db8::2',pdf)
        self.assertNotIn(b'IP address 3:',pdf)
        self.assertEqual(self.api('invoice-acceptances/'+first['acceptanceId'])['_download']['content'],original)
        restarted=server.Application(self.app.database)
        records=restarted.admin_request('GET','/api/admin/invoice-acceptances',{'invoiceId':identity},{},self.admin,'')['acceptances']
        self.assertEqual(records[0]['ip_address'],'2001:db8::2')
        self.rejects(404,lambda:self.api('invoice-acceptances/latest',query={'invoiceId':'missing'}))

    def test_http_ip_capture_ignores_spoofed_json(self):
        self.invoice();found=self.app.lookup_invoice({'invoiceNumber':'INV-123'},'http-ip')
        status,body,_=self.http_request('/api/invoices/accept-policy',{'acceptanceToken':found['acceptanceToken'],'accepted':True,'firstName':'Fahad','lastName':'Ghauri','ipAddress':'203.0.113.99'})
        self.assertEqual(status,201)
        with self.app.connect() as db:
            self.assertEqual(db.execute('SELECT ip_address FROM invoice_acceptances WHERE id=?',(json.loads(body)['acceptanceId'],)).fetchone()[0],'127.0.0.1')

    def test_legacy_acceptances_migration_does_not_invent_ip(self):
        self.invoice();found=self.app.lookup_invoice({'invoiceNumber':'INV-123'},'old-ip')
        self.app.accept_invoice_policy({'acceptanceToken':found['acceptanceToken'],'accepted':True,'firstName':'Fahad','lastName':'Ghauri'},'198.51.100.1')
        with self.app.connect() as db:db.execute('ALTER TABLE invoice_acceptances DROP COLUMN ip_address')
        server.Application(self.app.database)
        with self.app.connect() as db:self.assertEqual(db.execute('SELECT ip_address FROM invoice_acceptances').fetchone()[0],'')

    def test_trusted_proxy_ip_resolution(self):
        from unittest.mock import patch
        import os
        with patch.dict(os.environ,{'GAS_TRUSTED_PROXY_CIDRS':'','GAS_CLIENT_IP_HEADER':'X-Forwarded-For'}):
            self.assertEqual(server.acceptance_client_ip('127.0.0.1',{'X-Forwarded-For':'198.51.100.2'}),'127.0.0.1')
        with patch.dict(os.environ,{'GAS_TRUSTED_PROXY_CIDRS':'127.0.0.0/8,10.0.0.0/8','GAS_CLIENT_IP_HEADER':'X-Forwarded-For'}):
            self.assertEqual(server.acceptance_client_ip('127.0.0.1',{'X-Forwarded-For':'203.0.113.99, 198.51.100.2, 10.0.0.1'}),'198.51.100.2')
            self.assertEqual(server.acceptance_client_ip('127.0.0.1',{'X-Forwarded-For':'not-an-ip'}),'127.0.0.1')
            self.assertEqual(server.acceptance_client_ip('192.0.2.1',{'X-Forwarded-For':'198.51.100.2'}),'192.0.2.1')
        with patch.dict(os.environ,{'GAS_TRUSTED_PROXY_CIDRS':'127.0.0.0/8','GAS_CLIENT_IP_HEADER':'CF-Connecting-IP'}):
            self.assertEqual(server.acceptance_client_ip('127.0.0.1',{'CF-Connecting-IP':'2001:db8::1'}),'2001:db8::1')

    def test_cardholder_required_names_initials_and_immutable_record(self):
        self.invoice();found=self.app.lookup_invoice({'invoiceNumber':'INV-123'},'cardholder')
        base={'acceptanceToken':found['acceptanceToken'],'accepted':True}
        self.rejects(400,lambda:self.app.accept_invoice_policy(base))
        for first,last in [('', 'Smith'),('John',''),('123','Smith'),('<script>','Smith'),('X'*81,'Smith')]:
            self.rejects(400,lambda:self.app.accept_invoice_policy(base|{'firstName':first,'lastName':last}))
        saved=self.app.accept_invoice_policy(base|{'firstName':'  Anne   Marie ','lastName':"O’Connor",'initials':'FORGED'},'198.51.100.1')
        with self.app.connect() as db:
            row=db.execute('SELECT first_name,last_name,initials FROM invoice_acceptances WHERE id=?',(saved['acceptanceId'],)).fetchone()
            self.assertEqual(tuple(row),('Anne Marie','O’Connor','A.O.'))
        pdf=self.api('invoice-acceptances/'+saved['acceptanceId'])['_download']['content']
        self.assertIn(b'Cardholder name',pdf);self.assertIn(b'Anne Marie',pdf);self.assertIn(b'A.O.',pdf)
        self.rejects(409,lambda:self.app.accept_invoice_policy(base|{'firstName':'Other','lastName':'Person'}))
        self.assertEqual(self.app.accept_invoice_policy(base|{'firstName':'Anne Marie','lastName':'O’Connor'}),saved)

    def test_legacy_name_migration_does_not_invent_initials(self):
        self.invoice();found=self.app.lookup_invoice({'invoiceNumber':'INV-123'},'legacy-name')
        saved=self.app.accept_invoice_policy({'acceptanceToken':found['acceptanceToken'],'accepted':True,'firstName':'John','lastName':'Smith'})
        with self.app.connect() as db:
            for column in ('first_name','last_name','initials'):db.execute('ALTER TABLE invoice_acceptances DROP COLUMN '+column)
        server.Application(self.app.database)
        with self.app.connect() as db:self.assertEqual(tuple(db.execute('SELECT first_name,last_name,initials FROM invoice_acceptances').fetchone()),('','',''))
        pdf=self.api('invoice-acceptances/'+saved['acceptanceId'])['_download']['content']
        self.assertIn(b'Not recorded',pdf)

    def test_rebrand_preserves_historical_issuer_and_policy(self):
        identity=self.invoice()
        session=self.app.lookup_invoice({'invoiceNumber':'INV-123'},'rebrand')
        saved=self.app.accept_invoice_policy({'acceptanceToken':session['acceptanceToken'],'accepted':True,'firstName':'John','lastName':'Smith'})
        with self.app.connect() as db:
            record=db.execute('SELECT issuer_name FROM invoice_acceptances WHERE id=?',(saved['acceptanceId'],)).fetchone()
            self.assertEqual(record[0],'RigVerge LLC')
        pdf=self.api('invoice-acceptances/'+saved['acceptanceId'])['_download']['content']
        self.assertIn(b'RIGVERGE LLC',pdf)
        with self.app.connect() as db:
            db.execute('UPDATE invoice_acceptances SET policy_text=?,policy_hash=?',('Original accepted policy','original-hash'))
            db.execute('ALTER TABLE invoice_acceptances DROP COLUMN issuer_name')
        server.Application(self.app.database)
        with self.app.connect() as db:
            self.assertEqual(tuple(db.execute('SELECT issuer_name,policy_text,policy_hash FROM invoice_acceptances').fetchone()),('Global Agile Services LLC','Original accepted policy','original-hash'))
        old_pdf=self.api('invoice-acceptances/'+saved['acceptanceId'])['_download']['content']
        self.assertIn(b'GLOBAL AGILE SERVICES LLC',old_pdf)
        self.assertNotIn(b'RIGVERGE LLC',old_pdf)
