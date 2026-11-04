import base64
import hashlib
import http.client
import json
import re
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

import server
from admin_backend import AdminError, fee
from auth_support import EmailUnavailable, hash_password


class AdminModulesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.password = 'Testing!Password!123'
        cls.encoded = hash_password(cls.password)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.sent = []
        def lookup(dot):
            if dot == '9999999':
                raise OSError('unavailable')
            return {'dotNumber': dot, 'businessName': 'Carrier '+dot, 'mcNumber': 'MC123',
                    'address': 'Austin, TX', 'dotStatus': 'Active',
                    'authorityStatus': 'Inactive' if dot == '2222222' else 'Active',
                    'email': 'contact@example.com', 'phone': '5551234567'}
        self.app = server.Application(Path(self.temp.name)/'test.sqlite3', lookup=lookup,
                                      admin_lookup=lookup, send_code=lambda *a: None,
                                      send_notice=lambda *a: self.sent.append(a))
        self.app.notification_email = 'business@example.com'
        self.admin = self.account('admin', 'admin@example.com', 'admin')
        self.carrier = self.account('carrier', 'carrier@example.com', 'carrier')
        self.employee = self.account('employee', 'employee@example.com', 'employee', ['loads.read'])
        self.http = ThreadingHTTPServer(('127.0.0.1', 0), server.handler_for(self.app))
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        self.temp.cleanup()

    def account(self, identity, email, role, permissions=None):
        token = identity+'-session-token'
        with self.app.connect() as db:
            db.execute('''INSERT INTO accounts (id,email,business_name,dot_number,mc_number,address,
              email_verified,created_at,password_hash,role,permissions) VALUES (?,?,?,?,?,?,1,?,?,?,?)''',
              (identity,email,identity+' LLC','1234567' if role=='carrier' else '',
               'MC123','Austin, TX',int(time.time()),self.encoded,role,json.dumps(permissions or [])))
            db.execute('INSERT INTO sessions VALUES (?,?,?)',
                       (hashlib.sha256(token.encode()).hexdigest(),identity,int(time.time())+3600))
        return token

    def api(self, resource, data=None, method=None, token=None, query=None):
        return self.app.admin_request(method or ('POST' if data is not None else 'GET'),
                    '/api/admin/'+resource,query or {},data or {},self.admin if token is None else token,
                    'http://127.0.0.1:'+str(self.http.server_port))

    def http_request(self, path, data=None, method=None, token=None, origin=None):
        host='127.0.0.1:'+str(self.http.server_port)
        headers={'Content-Type':'application/json','Origin':origin or 'http://'+host}
        if token: headers['Cookie']='gas_session='+token
        client=http.client.HTTPConnection(host)
        client.request(method or ('POST' if data is not None else 'GET'),path,
                       json.dumps(data) if data is not None else None,headers)
        response=client.getresponse();result=response.status,response.read(),dict(response.getheaders())
        client.close();return result

    def rejects(self, status, callback):
        with self.assertRaises(AdminError) as error: callback()
        self.assertEqual(error.exception.status,status)

    def load(self, number='L1', gross=1010, carrier='carrier'):
        return self.api('loads',{'carrierId':carrier,'loadNumber':number,'commodity':'Goods','grossCents':gross})['id']

    def advance(self, identity, status):
        version=self.api('loads/'+identity)['load']['version']
        return self.api('loads/'+identity,{'version':version,'status':status},'PATCH')

    def document(self, identity, kind='pod'):
        return self.api('loads/'+identity+'/documents',{'documentType':kind,'fileName':'proof.pdf',
            'mimeType':'application/pdf','base64':base64.b64encode(b'%PDF-1.4\n test document').decode()})['id']

    def test_load_lifecycle_requires_this_loads_pod_and_correct_version(self):
        first=self.load();second=self.load('L2')
        self.rejects(409,lambda:self.advance(first,'completed'))
        self.advance(first,'in_transit');self.advance(first,'delivered')
        self.document(second)
        self.rejects(409,lambda:self.advance(first,'completed'))
        document=self.document(first)
        self.advance(first,'completed')
        load=self.api('loads/'+first)['load']
        self.assertEqual(load['status'],'completed')
        self.assertEqual(load['documents'][0]['id'],document)
        self.assertEqual(load['pod_confirmed_by'],'admin')
        self.rejects(409,lambda:self.api('loads/'+first,{'version':1,'grossCents':2000},'PATCH'))
        self.rejects(409,lambda:self.advance(first,'recorded'))
        metrics=self.api('bootstrap')['metrics']
        self.assertEqual(metrics,{'dispatchRevenueCents':102,'activeLoads':1,'completedLoads':1})
        self.assertEqual(fee(10),1)
        self.assertEqual(len(self.api('loads',query={'status':'completed','carrierId':'carrier'})['loads']),1)
        self.assertEqual(len(self.api('loads',query={'status':'active','carrierId':'missing'})['loads']),0)

    def test_load_documents_are_private_validated_downloads(self):
        identity=self.load();document=self.document(identity,'bol')
        path='/api/admin/documents/'+document+'/file'
        self.assertEqual(self.http_request(path)[0],401)
        self.assertEqual(self.http_request(path,token=self.carrier)[0],403)
        status,content,headers=self.http_request(path,token=self.admin)
        self.assertEqual(status,200);self.assertTrue(content.startswith(b'%PDF-'))
        self.assertIn('attachment',headers['Content-Disposition'])
        self.assertEqual(headers['Cache-Control'],'no-store')
        self.rejects(400,lambda:self.api('loads/'+identity+'/documents',{'documentType':'pod',
            'fileName':'bad.pdf','mimeType':'application/pdf','base64':base64.b64encode(b'not PDF').decode()}))
        self.assertEqual(self.http_request('/admin_backend.py',token=self.admin)[0],404)

    def test_verification_shortlist_cleanup_and_batch_validation(self):
        self.api('verifications',{'rows':[{'name':'Active','dot':'1234567'},
                  {'name':'Inactive','dot':'2222222'},{'name':'Failed','dot':'9999999'}]})
        records=self.api('verifications')['items']
        self.api('verifications/verify',{'ids':[r['id'] for r in records]})
        self.assertEqual(len(self.api('shortlist')['items']),1)
        self.assertEqual(self.api('verifications/cleanup',{})['deleted'],1)
        self.assertEqual(len(self.api('verifications')['items']),2)
        self.rejects(400,lambda:self.api('verifications/verify',{'ids':[{}]}))
        self.rejects(400,lambda:self.api('verifications',{'rows':[{'name':'Bad','dot':'1234567'},{}]}))
        self.assertEqual(len(self.api('verifications')['items']),2)

    def test_crm_merge_filtered_export_notes_and_formula_protection(self):
        with self.app.connect() as db:
            self.app.upsert_lead(db,'=FORMULA','other@example.com','','5555555','','verification')
        items=self.api('leads')['items']
        lead=next(r for r in items if r['name']=='=FORMULA')
        self.api('leads/'+lead['id'],{'status':'contacted','notes':'Follow up',
                 'motusFollowUp':True,'fmcsaFollowUp':False},'PATCH')
        selected=self.api('leads',query={'status':'contacted'})['items']
        self.assertEqual(len(selected),1);self.assertEqual(selected[0]['notes'],'Follow up')
        csv=self.api('leads/export',query={'status':'contacted'})['_csv']
        self.assertIn("'=FORMULA",csv);self.assertNotIn('carrier@example.com',csv)
        self.api('leads');self.api('leads')
        with self.app.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM admin_leads WHERE email='carrier@example.com'").fetchone()[0],1)

    def test_invoice_registered_and_saved_carrier_workflows_do_not_charge(self):
        invoice=self.api('invoices',{'carrierId':'carrier','invoiceNumber':' inv  001 ','balanceCents':25000})['id']
        self.rejects(409,lambda:self.api('invoices',{'carrierId':'carrier','invoiceNumber':'INV 001','balanceCents':25000}))
        self.rejects(400,lambda:self.api('invoices/'+invoice,{'status':'paid'},'PATCH'))
        self.rejects(400,lambda:self.api('invoices',{'carrierId':'carrier','invoiceNumber':'X','balanceCents':12.5}))
        saved=self.api('billing-carriers',{'name':'Other LLC','email':'billing@example.com','address':'Dallas, TX'})['id']
        self.api('invoices',{'savedCarrierId':saved,'invoiceNumber':'INV 002','balanceCents':5000})
        self.api('invoices/'+invoice,{'balanceCents':24000},'PATCH')
        result=self.api('invoices')
        self.assertFalse(result['providerConnected']);self.assertEqual(len(result['invoices']),2)
        self.assertTrue(all(i['status']=='unpaid' and i['attempts']==[] for i in result['invoices']))
        self.assertEqual(self.sent,[])

    def test_permissions_module_overrides_and_staff_cannot_escalate(self):
        self.api('loads',token=self.employee)
        self.rejects(403,lambda:self.api('loads',{'carrierId':'carrier','loadNumber':'X','commodity':'X','grossCents':100},token=self.employee))
        self.rejects(403,lambda:self.api('staff',token=self.employee))
        self.api('modules',{'modules':[{'key':'loads','enabled':True,'policies':[
            {'subject':'role:employee','effect':'deny'},{'subject':'user:employee','effect':'allow'}]}]},'PUT')
        self.api('loads',token=self.employee)
        self.rejects(403,lambda:self.api('loads',{},token=self.employee))
        self.api('modules',{'modules':[{'key':'loads','enabled':False,'policies':[]}]},'PUT')
        self.rejects(403,lambda:self.api('loads',token=self.employee))
        self.rejects(403,lambda:self.api('loads'))
        self.api('modules')  # owner can restore a disabled module
        self.rejects(400,lambda:self.api('modules',{'modules':[{'key':'loads','enabled':True,'policies':[None]}]},'PUT'))

    def test_invitations_are_email_bound_expiring_single_use_and_preserve_permissions(self):
        self.api('staff',{'email':'new@example.com','name':'New Staff','accountType':'sub_admin','permissions':['loads.read']})
        token=re.search(r'token=([^\s]+)',self.sent[-1][2]).group(1)
        self.assertEqual(self.app.invitation_info(token)['email'],'new@example.com')
        self.assertEqual(self.api('staff')['invites'][0]['permissions'],['loads.read'])
        self.app.accept_invitation({'token':token,'password':self.password})
        self.rejects(404,lambda:self.app.accept_invitation({'token':token,'password':self.password}))
        _,session=self.app.sign_in({'email':'new@example.com','password':self.password,'role':'admin'})
        self.assertEqual(self.app.current_account(session)['redirect'],'/admin/')
        self.assertEqual(self.app.admin_actor(session)['permissions'],['loads.read'])
        self.api('staff',{'email':'expired@example.com','name':'Expired','accountType':'employee','permissions':[]})
        token=re.search(r'token=([^\s]+)',self.sent[-1][2]).group(1)
        with self.app.connect() as db:db.execute('UPDATE staff_invites SET expires_at=0')
        self.rejects(404,lambda:self.app.invitation_info(token))

    def test_existing_account_invite_requires_current_password_and_cannot_target_admin(self):
        self.api('staff',{'email':'carrier@example.com','name':'Carrier','accountType':'employee','permissions':[]})
        token=re.search(r'token=([^\s]+)',self.sent[-1][2]).group(1)
        self.rejects(401,lambda:self.app.accept_invitation({'token':token,'password':'wrong-password-123'}))
        self.assertEqual(self.app.current_account(self.carrier)['role'],'carrier')
        self.app.accept_invitation({'token':token,'password':self.password})
        with self.app.connect() as db:self.assertEqual(db.execute("SELECT role FROM accounts WHERE id='carrier'").fetchone()[0],'employee')
        self.rejects(403,lambda:self.api('staff',{'email':'admin@example.com','name':'Owner','accountType':'employee','permissions':[]}))

    def test_failed_invite_delivery_does_not_create_invitation(self):
        def fail(*args):raise EmailUnavailable('Unavailable')
        self.app.send_notice=fail
        self.rejects(503,lambda:self.api('staff',{'email':'new@example.com','name':'New','accountType':'employee','permissions':[]}))
        self.assertEqual(self.api('staff')['invites'],[])

    def test_ban_and_staff_deactivation_revoke_current_sessions(self):
        self.rejects(400,lambda:self.api('users/carrier',{'action':'ban'},'PATCH'))
        self.api('users/carrier',{'action':'ban','reason':'Review required'},'PATCH')
        self.assertEqual(self.http_request('/api/auth/me',token=self.carrier)[0],401)
        self.assertEqual(self.http_request('/api/auth/login',{'email':'carrier@example.com','password':self.password})[0],401)
        self.api('users/carrier',{'action':'unban'},'PATCH')
        self.assertEqual(self.http_request('/api/auth/me',token=self.carrier)[0],401)
        self.api('staff/employee',{'isActive':False},'PATCH')
        self.rejects(401,lambda:self.api('loads',token=self.employee))
        self.rejects(403,lambda:self.api('users/admin',{'action':'ban','reason':'Invalid'},'PATCH'))

    def test_inquiries_persist_on_mail_failure_and_summary_ignores_filters(self):
        def fail(*args):raise EmailUnavailable('Unavailable')
        self.app.send_notice=fail
        result=self.http_request('/api/service-inquiries',{'name':'One','email':'one@example.com','state':'TX',
                    'message':'Dispatch please','campaignSource':'ads','campaignName':'launch'})
        self.assertEqual(result[0],201);self.assertIn('reference',json.loads(result[1]))
        self.app.submit_inquiry({'name':'Two','email':'two@example.com','state':'CA','message':'Hello'})
        result=self.api('inquiries',query={'state':'TX'})
        self.assertEqual(len(result['items']),1);self.assertEqual(result['summary']['submittedInquiryCount'],2)
        self.assertEqual(result['items'][0]['notification'],'failed')
        row=result['items'][0]
        self.rejects(409,lambda:self.api('inquiries/'+row['id'],{'version':1,'status':'processed'},'PATCH'))
        self.api('inquiries/'+row['id'],{'version':1,'status':'in_progress','note':'Called'},'PATCH')
        self.rejects(409,lambda:self.api('inquiries/'+row['id'],{'version':1,'status':'declined'},'PATCH'))
        self.app.send_notice=lambda *a:self.sent.append(a)
        self.api('inquiries/'+row['id']+'/reply',{'subject':'Reply','message':'Hello','email':'forged@example.com'})
        self.assertEqual(self.sent[-1][0],'one@example.com')
        self.api('inquiries/'+row['id']+'/retry',{})
        self.assertEqual(self.sent[-1][0],'business@example.com')
        updated=self.api('inquiries/'+row['id'])['inquiry']
        self.assertEqual(updated['notification'],'sent');self.assertEqual(len(json.loads(updated['history'])),1)

    def test_http_security_methods_static_pages_and_migration(self):
        self.assertEqual(self.http_request('/api/admin/bootstrap')[0],401)
        self.assertEqual(self.http_request('/api/admin/bootstrap',token=self.carrier)[0],403)
        self.assertEqual(self.http_request('/api/admin/loads',{},token=self.admin,origin='https://other.example')[0],403)
        identity=self.load()
        self.assertEqual(self.http_request('/api/admin/loads/'+identity,{'version':1,'status':'in_transit'},'PATCH',self.admin)[0],200)
        for path in ('/admin/','/assets/admin-modules.js','/assets/admin-modules.css','/invite/','/request-service/','/assets/public-forms.js'):
            self.assertEqual(self.http_request(path,token=self.admin)[0],200,path)
        server.Application(self.app.database,send_notice=lambda *a:None)
        self.assertEqual(self.app.current_account(self.carrier)['email'],'carrier@example.com')
        self.assertEqual(len(self.api('loads')['loads']),1)


if __name__=='__main__':
    unittest.main()
