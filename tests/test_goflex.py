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
        self.assertEqual(set(data),{'invoiceNumber','amountCents','currency','checkoutUrl','dueDate'})
        self.assertEqual(data['checkoutUrl'],self.url);self.assertEqual(data['amountCents'],2500)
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
        self.assertEqual(found['checkoutUrl'],self.url);self.assertEqual(found['amountCents'],4000)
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
