"""Outpatient review, patient identity, boundary and replay checks on synthetic stores."""
import concurrent.futures
import hashlib
import io
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

import test_workbench_http


class OutpatientHTTPTests(unittest.TestCase):
    setUp = test_workbench_http.WorkbenchHTTPTests.setUp
    tearDown = test_workbench_http.WorkbenchHTTPTests.tearDown
    new_client = test_workbench_http.WorkbenchHTTPTests.new_client
    setup_admin = test_workbench_http.WorkbenchHTTPTests.setup_admin
    path = '/api/outpatient-records/'
    source = ('\u60a3\u8005\u7f16\u53f7: SIM-NOTE\n\u59d3\u540d: Synthetic\n'
              '\u5c31\u8bca\u65f6\u95f4: 2026-11-15 09:30\n\u4e3b\u8bc9: synthetic example'.encode())

    def upload(self, client=None, content=None, filename='visit.txt'):
        return (client or self.client).post(self.path+'recognize', files={
            'file': (filename, self.source if content is None else content)})

    def recognize(self):
        result = self.upload()
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def payload(self, preview, create=True):
        return {'patient_id': 'SIM-NOTE', 'name': 'Synthetic', 'create_patient': create, 'fields': {
            **preview['fields'], 'visit_time': '2026-11-15 09:30', 'chief_complaint': 'Reviewed synthetic finding'}}

    def post(self, preview, data, client=None):
        return (client or self.client).post(self.path+preview['id']+'/confirm', json=data)

    def assert_integrity_error(self, response):
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {'detail': 'Outpatient original failed integrity check'})
        self.assertNotIn('content-disposition', response.headers)

    def test_download_and_confirmation_verify_bytes_against_upload_digest(self):
        self.setup_admin()
        preview = self.recognize()
        path = self.path + preview['id'] + '/source'
        data = self.payload(preview)
        digest = hashlib.sha256(self.source).hexdigest()
        different = self.source[:-1] + b'!'
        self.assertEqual(len(different), len(self.source))
        def set_stored_bytes(content):
            with self.server.db() as con:
                con.execute('UPDATE outpatient_sources SET content=? WHERE sha=?', (content, digest))

        set_stored_bytes(different)
        self.assert_integrity_error(self.client.get(path))
        self.assert_integrity_error(self.post(preview, data))
        self.assertEqual(self.client.get('/api/patient-registry').json()['total'], 0)
        with self.server.db() as con:
            self.assertEqual(con.execute('SELECT COUNT(*) FROM outpatient_notes').fetchone()[0], 0)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM audit WHERE event IN "
                              "('outpatient_record_confirmed','patient_registered')").fetchone()[0], 0)
        set_stored_bytes(self.source)
        saved = self.post(preview, data)
        saved.raise_for_status()
        set_stored_bytes(different)
        self.assert_integrity_error(self.client.get(path))
        self.assert_integrity_error(self.post(preview, data))
        notes = self.client.get('/api/patient-registry/SIM-NOTE').json()['outpatient_records']
        self.assertEqual([note['fields'] for note in notes], [data['fields']])
        set_stored_bytes(self.source)
        self.assertEqual(self.client.get(path).content, self.source)
        self.assertEqual(self.post(preview, data).json(), saved.json())

    def test_archived_download_requires_the_original_bound_to_that_note(self):
        self.setup_admin()
        preview = self.recognize()
        self.post(preview, self.payload(preview)).raise_for_status()
        other = self.upload(content=self.source + b' Second synthetic document.').json()
        digest = hashlib.sha256(self.source).hexdigest()
        with self.server.db() as con:
            con.execute('UPDATE outpatient_sources SET sha=? WHERE sha=?', ('unbound-fixture', digest))
        path = self.path + preview['id'] + '/source'
        self.assert_integrity_error(self.client.get(path))
        with self.server.db() as con:
            con.execute('UPDATE outpatient_sources SET sha=? WHERE sha=?', (digest, 'unbound-fixture'))
            con.execute('UPDATE outpatient_notes SET sha=(SELECT sha FROM outpatient_previews WHERE id=?) '
                        'WHERE preview_id=?', (other['id'], preview['id']))
        self.assert_integrity_error(self.client.get(path))

    def test_admin_exports_reject_a_damaged_original_before_publishing_the_snapshot(self):
        self.setup_admin()
        preview = self.recognize()
        self.post(preview, self.payload(preview)).raise_for_status()
        with self.server.db() as con:
            con.execute('UPDATE outpatient_sources SET content=?', (self.source[:-1] + b'!',))
        with patch.object(self.server.clinical, 'search', return_value=[]) as resources:
            for kind in ('database', 'archive'):
                response = self.client.get('/api/admin/export/' + kind)
                self.assertEqual(response.status_code, 503)
                self.assertNotIn('content-disposition', response.headers)
            resources.assert_not_called()
        exports = self.root / 'exports'
        self.assertFalse(exports.exists() and any(exports.iterdir()))
        with self.server.db() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM audit WHERE event IN "
                             "('business_database_export','business_archive_export')").fetchone()[0], 0)

    def test_review_creates_patient_and_keeps_original_retry_does_not_overwrite(self):
        self.setup_admin()
        preview = self.recognize()
        self.assertEqual(preview['patient_id'], 'SIM-NOTE')
        self.assertEqual(preview['name'], 'Synthetic')
        self.assertEqual(self.client.get('/api/patient-registry').json()['total'], 0)
        data = self.payload(preview)
        self.assertEqual(self.post(preview, {**data, 'patient_id': 'SIM-WRONG'}).status_code, 409)
        self.assertEqual(self.post(preview, {**data, 'create_patient': False}).status_code, 422)
        self.assertEqual(self.post(preview, {**data, 'fields': {**data['fields'], 'visit_time': '2026-02-30'}}).status_code, 422)
        empty = {key: '' for key in data['fields']}
        self.assertEqual(self.post(preview, {**data, 'fields': {**empty, 'visit_time': '2026-11-15'}}).status_code, 422)
        self.assertEqual(self.client.get('/api/patient-registry').json()['total'], 0)
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            writes = list(pool.map(lambda _: self.post(preview, data), range(2)))
        for result in writes:
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json(), {'id': preview['id'], 'patient_id': 'SIM-NOTE'})
        self.assertEqual(self.post(self.recognize(), {**data, 'fields': {**data['fields'], 'past_history': 'edited'}}).status_code, 409)
        detail = self.client.get('/api/patient-registry/SIM-NOTE').json()
        self.assertEqual(len(detail['outpatient_records']), 1)
        self.assertEqual(detail['outpatient_records'][0]['fields'], data['fields'])
        with patch.object(self.server, 'care_task_state', return_value=([], None)):
            care = self.client.get('/api/care/business/SIM-NOTE').json()
            self.assertEqual(care['timeline'], [{'kind':'outpatient', 'id':preview['id'], 'date':'2026-11-15',
                'visit_time':'2026-11-15 09:30', 'location':data['fields']['location'],
                'chief_complaint':data['fields']['chief_complaint']}])
            with patch.object(self.server.outpatient_records, 'timeline_events', side_effect=AssertionError('Roster queried notes')):
                self.client.get('/api/care/business').raise_for_status()
        source = self.client.get(self.path+preview['id']+'/source')
        self.assertEqual(source.content, self.source)
        self.assertIn('attachment', source.headers['content-disposition'])
        patient = self.client.get('/api/patient-registry').json()['patients'][0]
        self.assertEqual((patient['outpatient_count'], patient['latest_outpatient_time']), (1, '2026-11-15 09:30'))
        with self.server.db() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM audit WHERE event='outpatient_record_confirmed'").fetchone()[0], 1)

    def test_staff_cannot_read_or_confirm_others_preview_and_source_cannot_move(self):
        self.setup_admin()
        self.client.post('/api/admin/users', json={'username': 'staff-demo', 'password': self.password, 'role': 'staff'}).raise_for_status()
        content = self.source[self.source.index('\u5c31\u8bca\u65f6\u95f4'.encode()):]
        user_preview = self.upload(content=content).json()
        data = self.payload(user_preview)
        with self.new_client() as staff:
            staff.post('/api/auth/login', json={'username': 'staff-demo', 'password': self.password}).raise_for_status()
            source_path = self.path+user_preview['id']+'/source'
            self.assertEqual(staff.get(source_path).status_code, 404)
            self.assertEqual(self.post(user_preview, data, staff).status_code, 404)
            self.post(user_preview, data).raise_for_status()
            self.assertEqual(staff.get(source_path).content, content)
            other = self.upload(staff, content).json()
            self.assertNotEqual(user_preview['id'], other['id'])
            self.assertEqual(self.post(other, {**data, 'patient_id': 'SIM-OTHER'}, staff).status_code, 409)
            self.assertEqual(self.post(other, data, staff).json()['id'], user_preview['id'])
            self.assertEqual(self.client.get('/api/patient-registry').json()['total'], 1)

    def test_existing_patient_updates_without_registration(self):
        self.setup_admin()
        self.client.post('/api/patient-registry', json={'patient_id': 'SIM-NOTE', 'name': 'Synthetic', 'sex':'female'}).raise_for_status()
        before = self.client.get('/api/patient-registry').json()['patients'][0]
        self.assertEqual((before['outpatient_count'], before['latest_outpatient_time']), (0, None))
        first = self.recognize()
        self.post(first, self.payload(first, create=False)).raise_for_status()
        second = self.upload(content=self.source.replace(b'11-15', b'11-16')).json()
        body = self.payload(second, create=False)
        body['fields']['visit_time'] = '2026-11-16'
        self.post(second, body).raise_for_status()
        patient = self.client.get('/api/patient-registry').json()['patients'][0]
        self.assertEqual((patient['sex'], patient['outpatient_count'], patient['latest_outpatient_time']), ('female', 2, '2026-11-16'))
        self.assertEqual(self.client.get('/api/patient-registry/SIM-NOTE').json()['outpatient_records'][0]['id'], second['id'])

    def test_upload_auth_origin_and_format_boundaries(self):
        self.assertEqual(self.upload().status_code, 401)
        self.setup_admin()
        forbidden = self.client.post(self.path+'recognize', headers={'origin':'https://invalid.example'},
                                     files={'file': ('visit.txt', self.source)})
        self.assertEqual(forbidden.status_code, 403)
        self.assertEqual(self.upload(filename='bad.svg').status_code, 400)
        self.assertEqual(self.upload(content=b'').status_code, 413)
        self.assertEqual(self.upload(content=b'x'*10_000_001).status_code, 413)
        self.assertEqual(self.upload(content=b'not an image', filename='bad.png').status_code, 422)

    def test_file_only_recognition_in_demo_and_local_modes(self):
        self.setup_admin()
        for mode in ('synthetic', 'local'):
            with self.subTest(mode=mode), patch.object(self.server, 'DOCUMENT_MODE', mode):
                text = self.recognize()
                self.assertEqual(text['text'], self.source.decode())
                for fmt in ('PNG', 'JPEG'):
                    with self.subTest(fmt=fmt):
                        image = io.BytesIO()
                        Image.new('RGB', (20, 20), 'white').save(image, format=fmt)
                        with patch('extract.OCR.extract', return_value=SimpleNamespace(text=self.source.decode())) as ocr:
                            result = self.upload(content=image.getvalue(), filename='visit.'+fmt.lower())
                        self.assertEqual(result.status_code, 200, result.text)
                        preview = result.json()
                        ocr.assert_called_once()
                        self.assertEqual(preview['method'], 'local-ocr')
                        self.assertEqual(preview['fields'], text['fields'])
                        original = self.client.get(self.path+preview['id']+'/source')
                        self.assertEqual(original.content, image.getvalue())
        with patch.object(self.server, 'DOCUMENT_MODE', 'synthetic'):
            legacy = self.client.post('/api/upload', files={'file': ('visit.txt', self.source)})
            self.assertEqual(legacy.status_code, 400)
            self.assertEqual(legacy.json()['detail'], 'Synthetic-only acknowledgement required')

    def test_old_upload_and_new_note_share_the_same_source_patient_binding(self):
        self.setup_admin()
        for identity in ('SIM-ONE', 'SIM-TWO'):
            self.client.post('/api/patient-registry', json={'patient_id': identity, 'name': 'Synthetic'}).raise_for_status()
        content = self.source[self.source.index('\u5c31\u8bca\u65f6\u95f4'.encode()):]
        def legacy_upload(content, identity):
            return self.client.post('/api/upload', files={'file': ('visit.txt', content)}, data={'patient_id': identity})
        legacy_upload(content, 'SIM-ONE').raise_for_status()
        first = self.upload(content=content).json()
        data = {**self.payload(first), 'patient_id': 'SIM-TWO'}
        self.assertEqual(self.post(first, data).status_code, 409)
        self.post(first, {**data, 'patient_id': 'SIM-ONE'}).raise_for_status()

        second_content = content.replace(b'11-15', b'11-16')
        second = self.upload(content=second_content).json()
        self.post(second, {**self.payload(second), 'patient_id':'SIM-TWO'}).raise_for_status()
        self.assertEqual(legacy_upload(second_content, 'SIM-ONE').status_code, 409)
        legacy_upload(second_content, 'SIM-TWO').raise_for_status()


if __name__ == '__main__':
    unittest.main()
