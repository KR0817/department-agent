"""Local-only path selection using invented visit files and a fresh workbench."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import local_directory
import test_workbench_http


class LocalDirectoryTests(unittest.TestCase):
    setup_admin = test_workbench_http.WorkbenchHTTPTests.setup_admin
    tearDown = test_workbench_http.WorkbenchHTTPTests.tearDown
    endpoint = '/api/outpatient-records/'
    origin = 'http://localhost:13042'
    visit = b'Patient ID: DEMO-PATH\nName: Fixture\nVisit date: 2026-01-01\nChief complaint: Example.'

    def new_client(self, peer='127.0.0.1'):
        return TestClient(self.server.app, base_url=self.origin, client=(peer, 1234), headers={'origin': self.origin})

    def setUp(self):
        test_workbench_http.WorkbenchHTTPTests.setUp(self)
        self.enterContext(patch.dict(os.environ, {'AGENT_LOCAL_DIRECTORY_INTAKE': '1'}))
        work = Path(__file__).resolve().parents[1] / 'work'
        work.mkdir(exist_ok=True)
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(dir=work)))

    def listing(self, folder=None, client=None, headers=None):
        return (client or self.client).post(self.endpoint+'local-directory',
                json={'path': str(folder if folder is not None else self.folder)}, headers=headers)

    def recognize(self, listing, relative='visit.txt', client=None):
        return (client or self.client).post(self.endpoint+'recognize-local',
                json={'listing_id': listing['listing_id'], 'relative_path': relative})

    def test_list_and_recognize_original_only_after_explicit_selection(self):
        self.setup_admin()
        for part in ['first', 'second', '.hidden']:
            sub = self.folder / part
            sub.mkdir()
            (sub / 'visit.txt').write_bytes(self.visit)
        (self.folder / 'empty.jpg').touch()
        (self.folder / 'skip.pdf').touch()
        listing = self.listing().json()
        self.assertEqual([row['relative_path'] for row in listing['files']], ['first/visit.txt', 'second/visit.txt'])
        self.assertEqual(listing['files'][0]['size'], len(self.visit))
        self.assertNotIn(str(self.folder), str(listing))
        self.assertFalse(listing['truncated'])
        result = self.recognize(listing, 'second/visit.txt')
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()['filename'], 'visit.txt')
        self.assertEqual(self.client.get(self.endpoint+result.json()['id']+'/source').content, self.visit)
        self.assertEqual(self.client.get('/api/patient-registry').json()['total'], 0)

    def test_scope_expiry_and_changed_source(self):
        self.setup_admin()
        path = self.folder / 'visit.txt'
        path.write_bytes(self.visit)
        listing = self.listing().json()
        with self.new_client() as second:
            second.post('/api/auth/login', json={'username': 'ADMIN', 'password': self.password}).raise_for_status()
            self.assertEqual(self.recognize(listing, client=second).status_code, 404)
        self.assertEqual(self.recognize(listing, '../outside.txt').status_code, 404)
        path.write_bytes(b'new invented contents')
        self.assertEqual(self.recognize(listing).status_code, 409)
        with patch.object(local_directory.time, 'monotonic', return_value=10**15):
            self.assertEqual(self.recognize(listing).status_code, 404)

    def test_links_and_blocked_subfolders_omitted(self):
        self.setup_admin()
        path = self.folder / 'linked.txt'
        path.write_bytes(self.visit)
        (self.folder / 'second-link.txt').hardlink_to(path)
        sub = self.folder / 'internal-store'
        sub.mkdir()
        (sub / 'unlisted.txt').write_bytes(self.visit)
        with patch.dict(os.environ, {'DEPARTMENT_MINGYIRX_STATE_ROOT': str(sub)}):
            self.assertEqual(self.listing().json()['files'], [])
            self.assertEqual(self.listing(sub).status_code, 403)

    def test_local_boundary_and_bounded_scan(self):
        self.assertEqual(self.listing().status_code, 401)
        self.setup_admin()
        with self.new_client('192.0.2.1') as remote:
            remote.cookies.update(self.client.cookies)
            self.assertEqual(self.listing(client=remote).status_code, 403)
        with patch.dict(os.environ, {'AGENT_LOCAL_DIRECTORY_INTAKE':'0'}):
            self.assertEqual(self.listing().status_code, 403)
        for headers in [{'x-forwarded-for':'127.0.0.1'}, {'origin':'http://example.invalid'}]:
            self.assertEqual(self.listing(headers=headers).status_code, 403)
        for forbidden in [self.folder.anchor, self.root, 'relative/path', '//example.invalid/share']:
            self.assertEqual(self.listing(forbidden).status_code, 403)
        for name in ('api-key.txt', '.private', 'credentials.txt'):
            self.assertTrue(local_directory.protected_name(name))
        for n in range(3):
            (self.folder / f'{n}.txt').write_bytes(self.visit)
        with patch.object(local_directory, 'MAX_FILES', 2):
            listing = self.listing().json()
            self.assertTrue(listing['truncated'])
            self.assertEqual(len(listing['files']), 2)
