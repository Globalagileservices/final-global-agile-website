import tempfile
import unittest
from pathlib import Path
import server
from admin_backend import AdminError
from auth_support import EmailUnavailable

class CarrierIntakeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.sent=[]
        self.app=server.Application(Path(self.temp.name)/'test.db',send_notice=lambda *args:self.sent.append(args))
        self.data=dict(intakeType='carrier_callback',name='Test Carrier',email='test@example.com',state='Texas',phone='4795550123',dot='1234567',noDot=False)
    def tearDown(self):
        self.temp.cleanup()
    def test_saved_inquiry_and_lead_include_callback_details(self):
        result=self.app.submit_inquiry(self.data)
        with self.app.connect() as db:
            inquiry=db.execute('SELECT message,reference FROM service_inquiries').fetchone()
            lead=db.execute('SELECT phone,dot,mc FROM admin_leads').fetchone()
        self.assertIn('Phone: 4795550123',inquiry[0]);self.assertIn('USDOT: 1234567',inquiry[0]);self.assertEqual(result['reference'],inquiry[1]);self.assertEqual(tuple(lead),('4795550123','1234567',''))
        self.assertTrue(self.sent)
    def test_invalid_phone_and_dot_do_not_create_inquiry(self):
        for values in [dict(phone='123'),dict(dot='abc'),dict(dot='')]:
            with self.assertRaises(AdminError):self.app.submit_inquiry(self.data|values)
        with self.app.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM service_inquiries').fetchone()[0],0)
    def test_no_dot_and_email_outage_preserve_inquiry(self):
        def unavailable(*args):raise EmailUnavailable('offline')
        self.app.send_notice=unavailable
        result=self.app.submit_inquiry(self.data|dict(noDot=True,dot=''))
        with self.app.connect() as db:
            row=db.execute('SELECT message,notification FROM service_inquiries WHERE reference=?',(result['reference'],)).fetchone()
        self.assertIn('Not yet available',row[0]);self.assertEqual(row[1],'failed')
