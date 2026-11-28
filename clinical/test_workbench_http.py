"""Authenticated HTTP checks using fresh synthetic stores and no live clinical APIs."""
import asyncio
import contextlib
import hashlib
import importlib
import io
import json
import os
import pathlib
import sqlite3
import sys
import tempfile
import time
import unittest
import zipfile
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

import accounts
import outbox
import patient_overview


class WorkbenchHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.temp.name)
        self.previous_accounts = accounts.DATABASE
        self.previous_outbox = outbox.DATABASE
        self.previous_server = sys.modules.get('server')
        self.previous_namespace = dict(self.previous_server.__dict__) if self.previous_server else None
        self.environment = patch.dict(os.environ, {'AGENT_DATA': str(self.root), 'AGENT_DEMO': '0',
                                                   'AGENT_DOCUMENT_MODE': 'local', 'AGENT_PORT': '13042'})
        self.environment.start()
        self.server = importlib.reload(self.previous_server) if self.previous_server else importlib.import_module('server')
        self.client = self.new_client()
        self.password = 'Synthetic-http-test-password'

    def tearDown(self):
        self.client.close()
        accounts.DATABASE = self.previous_accounts
        outbox.DATABASE = self.previous_outbox
        self.environment.stop()
        if self.previous_namespace is not None:
            self.server.__dict__.clear()
            self.server.__dict__.update(self.previous_namespace)
        else:
            sys.modules.pop('server', None)
        self.temp.cleanup()

    def new_client(self):
        return TestClient(self.server.app, base_url='http://localhost:13042',
                          headers={'origin': 'http://localhost:13042'})

    def setup_admin(self):
        response = self.client.post('/api/auth/setup', json={'username': 'ADMIN', 'password': self.password})
        self.assertEqual(response.status_code, 200)
        return response

    def test_status_uses_selected_model_pin(self):
        self.setup_admin()
        for model in ('qwen3:4b', 'qwen3:14b'):
            expected = self.server.pinned_model_digest(model)
            for digest, ready in ((expected, True), ('wrong', False)):
                response = io.StringIO(json.dumps({'models': [{'name': model, 'digest': digest}]}))
                with self.subTest(model=model, digest=digest), patch.object(self.server, 'MODEL', model), \
                        patch('server.urllib.request.urlopen', return_value=response):
                    status = self.client.get('/api/status').json()
                    self.assertEqual(status['model'], model)
                    self.assertEqual(status['model_ready'], ready)
                    self.assertIs(status['prepared_exports'], True)
        with patch.object(self.server, 'DEMO', True), self.new_client() as demo:
            demo.get('/').raise_for_status()
            self.assertIs(demo.get('/api/status').json()['prepared_exports'], True)


    def upload_source(self, content=b'Synthetic source only', name='synthetic.txt'):
        identity = {'patient_id': 'SIM-HTTP', 'name': 'Synthetic Example'}
        if name.endswith('.csv'):
            candidate = self.server.extract_csv(content.decode('utf-8'))
            identity = {key: candidate[key] for key in ('patient_id', 'name')}
        self.assertEqual(self.client.post('/api/patient-registry', json=identity).status_code, 200)
        response = self.client.post('/api/upload', files={'file': (name, content)}, data={'patient_id': identity['patient_id']})
        self.assertEqual(response.status_code, 200)
        return response.json()['id']

    def test_anonymous_routes_and_legacy_cookie_are_denied(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('set-cookie', response.headers)
        self.assertEqual(self.client.get('/api/auth/state').json(),
                         {'setup_required': True, 'authenticated': False, 'user': None})
        for route in ('/api/status', '/api/jobs', '/api/jobs?limit=101&before=missing&state=blocked', '/api/jobs/unknown/source', '/api/admin/overview',
                      '/api/admin/export/database', '/api/admin/export/archive', '/api/outbox', '/api/demo/patient-overview'):
            self.assertEqual(self.client.get(route).status_code, 401)
        self.client.cookies.set('sjd_agent', 'synthetic-historical-demo-cookie')
        self.assertEqual(self.client.get('/api/jobs').status_code, 401)

    def test_job_original_checks_upload_digest_before_returning_bytes_or_ranges(self):
        self.setup_admin()
        original = b'Synthetic review document'
        job = self.upload_source(original, name='synthetic review.txt')
        path = self.root / 'sources' / job
        url = '/api/jobs/' + job + '/source'
        ready = self.client.get(url)
        self.assertEqual(ready.status_code, 200)
        self.assertEqual(ready.content, original)
        self.assertEqual(ready.headers['content-disposition'], "attachment; filename*=utf-8''synthetic%20review.txt")
        self.assertTrue(ready.headers['content-type'].startswith('text/plain'))
        self.assertEqual(ready.headers['cache-control'], 'no-store')
        self.assertEqual(self.client.head(url).status_code, 405)
        ranges = {'Range': 'bytes=0-8', 'If-Range': ready.headers['etag']}
        part = self.client.get(url, headers=ranges)
        self.assertEqual((part.status_code, part.content), (206, original[:9]))
        self.assertEqual(part.headers['content-range'], f'bytes 0-8/{len(original)}')
        self.assertEqual(self.client.get(url, headers={'Range': 'bytes=999-'}).status_code, 416)
        multiple = self.client.get(url, headers={'Range': 'bytes=0-2,10-12'})
        self.assertEqual(multiple.status_code, 206)
        self.assertIn('multipart/byteranges', multiple.headers['content-type'])
        self.assertIn(original[:3], multiple.content)
        self.assertIn(original[10:13], multiple.content)
        path.write_bytes(original[:-1] + b'!')
        for headers in ({}, {'Range': 'bytes=0-2'}):
            with self.subTest(headers=headers):
                response = self.client.get(url, headers=headers)
                self.assertEqual(response.status_code, 409)
                self.assertEqual(response.json(), {'detail': 'Job original failed integrity check'})
                self.assertNotIn('content-disposition', response.headers)
        path.rename(self.root / 'held-synthetic-original')
        with TestClient(self.server.app, base_url='http://localhost:13042', raise_server_exceptions=False,
                        cookies=self.client.cookies) as client:
            missing = client.get(url)
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.json(), {'detail': 'Job original not found'})
        path.write_bytes(original)
        self.assertEqual(self.client.get(url).content, original)
        self.assertEqual(self.client.get('/api/jobs/' + job).json()['sha'], hashlib.sha256(original).hexdigest())

    def test_job_original_accepts_the_upload_limit_and_rejects_larger_matching_files(self):
        self.setup_admin()
        limit = b'x' * 10_000_000
        job = self.upload_source(limit)
        route = '/api/jobs/' + job + '/source'
        self.assertEqual(self.client.get(route).content, limit)
        content = limit + b'x'
        (self.root / 'sources' / job).write_bytes(content)
        with self.server.db() as con:
            con.execute('UPDATE jobs SET sha=? WHERE id=?', (hashlib.sha256(content).hexdigest(), job))
        response = self.client.get(route)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json(), {'detail': 'Job original failed integrity check'})

    def test_job_original_sends_the_verified_snapshot_even_with_pathsend(self):
        self.setup_admin()
        original = b'Synthetic response snapshot'
        job = self.upload_source(original)
        response = self.server.source(job)
        (self.root / 'sources' / job).write_bytes(b'Synthetic replacement')
        async def deliver(headers):
            messages = []
            async def send(message):
                messages.append(message)
            await response({'type': 'http', 'method': 'GET', 'headers': headers, 'asgi': {'spec_version': '2.4'},
                            'extensions': {'http.response.pathsend': {}}}, None, send)
            self.assertNotIn('http.response.pathsend', [message['type'] for message in messages])
            return b''.join(message.get('body', b'') for message in messages)
        self.assertEqual(asyncio.run(deliver([])), original)
        self.assertEqual(asyncio.run(deliver([(b'range', b'bytes=2-6')])), original[2:7])

    def test_source_previews_recheck_original_before_rendering_or_using_a_cached_map(self):
        self.setup_admin()
        image = io.BytesIO()
        Image.new('RGB', (40, 20), 'white').save(image, 'PNG')
        content = image.getvalue()
        digest = hashlib.sha256(content).hexdigest()
        job = self.upload_source(content, 'synthetic.png')
        original = self.root / 'sources' / job
        held = self.root / 'held'
        base = '/api/jobs/' + job

        def check_failure(status, detail):
            for route in ('/source-map', '/page/1'):
                with self.subTest(route=route, status=status):
                    response = self.client.get(base + route)
                    self.assertEqual(response.status_code, status)
                    self.assertEqual(response.json(), {'detail': detail})
                    self.assertNotIn('x-source-sha256', response.headers)

        with patch.object(self.server.OCR, 'extract_tsv', side_effect=RuntimeError('Synthetic OCR offline')) as ocr:
            original.rename(held)
            check_failure(404, 'Job original not found')
            held.rename(original)
            for _ in range(2):
                mapped = self.client.get(base + '/source-map')
                mapped.raise_for_status()
                with self.subTest(verified='map'):
                    self.assertIs(mapped.json().get('source_verified'), True)
                self.assertEqual(mapped.json()['source_sha'], digest)
                self.assertTrue(mapped.json()['pages'][0]['image_available'])
            original.write_bytes(content[:-1] + bytes([content[-1] ^ 1]))
            check_failure(409, 'Job original failed integrity check')
            original.rename(held)
            check_failure(404, 'Job original not found')
            original.write_bytes(content)
            self.assertEqual(self.client.get(base + '/source-map').status_code, 200)
            self.assertEqual(ocr.call_count, 1)
            page = self.client.get(base + '/page/1')
            self.assertEqual(page.content, content)
            self.assertEqual(page.headers.get('x-source-sha256'), digest)
        self.assertEqual(self.client.get(base + '/page/2').status_code, 404)

    def test_preview_csp_allows_blob_images_only_on_the_host_page(self):
        directives = self.client.get('/').headers['content-security-policy'].split('; ')
        self.assertIn("img-src 'self' blob:", directives)
        self.assertEqual([d for d in directives if 'blob:' in d], ["img-src 'self' blob:"])
        self.assertNotIn('blob:', self.client.get('/api/auth/state').headers['content-security-policy'])

    def test_bootstrap_cookie_login_and_logout(self):
        response = self.setup_admin()
        cookie = response.headers['set-cookie'].lower()
        self.assertIn('sjd_workbench_13042=', cookie)
        self.assertIn('httponly', cookie)
        self.assertIn('samesite=strict', cookie)
        self.assertIn('path=/', cookie)
        self.assertIn('max-age=' + str(accounts.TTL_SECONDS), cookie)
        self.assertEqual(response.json()['user']['username'], 'admin')
        self.assertEqual(response.json()['user']['role'], 'admin')
        self.assertEqual(self.client.post('/api/auth/setup', json={'username': 'another', 'password': self.password}).status_code, 409)
        self.assertEqual(self.client.post('/api/auth/logout').status_code, 200)
        self.assertEqual(self.client.get('/api/jobs').status_code, 401)
        self.assertFalse(self.client.get('/api/auth/state').json()['setup_required'])
        response = self.client.post('/api/auth/login', json={'username': 'AdMiN', 'password': self.password})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(self.client.get('/api/auth/state').json()['authenticated'])

    def test_demo_overview_is_authenticated_and_does_not_write_business_records(self):
        self.setup_admin()
        with self.server.db() as con:
            before = list(con.iterdump())
        with patch('server.clinical.tasks', side_effect=AssertionError('No live clinical query')):
            response = self.client.get('/api/demo/patient-overview')
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response.headers['cache-control'])
        self.assertEqual(response.json()['summary']['enrolled'], 50)
        self.assertEqual(response.json()['summary']['completed'], 50)
        self.assertEqual(response.json()['summary']['visits'], 350)
        self.assertEqual(response.json()['summary']['attention_counts'], {'red': 6, 'orange': 8, 'yellow': 10, 'gray': 26})
        self.assertEqual(response.json()['detail_schema_version'], 2)
        self.assertEqual(len(response.json()['metric_definitions']), 6)
        self.assertIn('age_at_enrollment', response.json()['patients'][0]['profile'])
        self.assertIsNone(response.json()['patients'][24]['visits'][3]['measurements']['c3'])
        with self.server.db() as con:
            self.assertEqual(list(con.iterdump()), before)

    def test_staff_can_read_the_synthetic_overview(self):
        self.setup_admin()
        self.assertEqual(self.client.post('/api/admin/users', json={'username': 'staff-demo',
            'password': self.password, 'role': 'staff'}).status_code, 200)
        with self.new_client() as staff:
            self.assertEqual(staff.post('/api/auth/login', json={'username': 'staff-demo',
                'password': self.password}).status_code, 200)
            response = staff.get('/api/demo/patient-overview')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()['summary']['pending'], 0)
            self.assertEqual(staff.get('/api/admin/overview').status_code, 403)

    def test_demo_fixture_failure_does_not_return_fake_metrics(self):
        self.setup_admin()
        for failure in (FileNotFoundError('internal-path'), ValueError('bad-record')):
            with patch('server.load_demo_overview', side_effect=failure):
                response = self.client.get('/api/demo/patient-overview')
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json(), {'detail': 'Patient overview demo is unavailable'})

    def test_invalid_detail_fixture_fails_closed_through_http(self):
        self.setup_admin()
        source = json.loads(patient_overview.FIXTURE.read_text(encoding='utf-8'))
        fixture = self.root / 'invalid-synthetic-overview.json'
        for invalid in (True, 'internal-hidden-marker', float('nan'), float('inf'), -1, 1001):
            with self.subTest(value=repr(invalid)):
                source['patients'][0]['visits'][0]['measurements']['igg'] = invalid
                fixture.write_text(json.dumps(source), encoding='utf-8')
                with patch.object(patient_overview, 'FIXTURE', fixture):
                    response = self.client.get('/api/demo/patient-overview')
                self.assertEqual(response.status_code, 503)
                self.assertIn('no-store', response.headers['cache-control'])
                self.assertEqual(response.json(), {'detail': 'Patient overview demo is unavailable'})

    def test_auth_and_business_mutations_require_same_origin(self):
        payload = {'username': 'admin', 'password': self.password}
        for route in ('/api/auth/setup', '/api/auth/login', '/api/auth/logout'):
            self.assertEqual(self.client.post(route, json=payload, headers={'origin': 'https://outside.invalid'}).status_code, 403)
        self.setup_admin()
        self.assertEqual(self.client.post('/api/admin/users', json={**payload, 'role': 'staff'},
                                          headers={'origin': ''}).status_code, 403)
        self.assertEqual(self.client.post('/api/upload', files={'file': ('synthetic.txt', b'example')},
                                          headers={'origin': 'https://outside.invalid'}).status_code, 403)
        self.assertEqual(self.client.get('/api/auth/state', headers={'host': 'outside.invalid'}).status_code, 403)
        self.assertEqual(len(self.client.get('/api/admin/users').json()['users']), 1)

    def test_job_queue_pages_across_timestamp_ties_and_new_inserts(self):
        self.setup_admin()
        rows = [('job-%03d' % i, '2026-11-%02dT00:00:00Z' % (2 if i % 4 == 0 else 1)) for i in range(201)]
        insert = "INSERT INTO jobs(id,created,filename,state) VALUES (?,?,'synthetic.csv','review')"
        with self.server.db() as con:
            con.executemany(insert, rows)
        expected = [identity for identity, created in sorted(rows, key=lambda row: (row[1], row[0]), reverse=True)]

        def page(**params):
            response = self.client.get('/api/jobs', params=params)
            self.assertEqual(response.status_code, 200)
            return [row['id'] for row in response.json()]

        self.assertEqual(page(limit=101), expected[:101])
        summaries = self.server.jobs()
        self.assertEqual(page(), [row['id'] for row in summaries])
        self.assertEqual(page(), expected[:100])
        self.assertEqual(set(summaries[0]), {'id', 'filename', 'state', 'error', 'created'})
        self.assertEqual(page(limit=200), expected[:200])
        with self.server.db() as con:
            con.executemany(insert, [('job-999', '2026-11-01T00:00:00Z'), ('job-new', '2026-11-03T00:00:00Z')])
        self.assertEqual(page(limit=101, before=expected[99]), expected[100:])
        self.assertEqual(page(limit=101, before=expected[100]), expected[101:])
        self.assertEqual(page(limit=101, before=expected[199]), expected[200:])
        self.assertEqual(page(before=expected[-1]), [])
        self.assertEqual(page(before='unknown-anchor'), [])
        self.assertEqual(page(limit=1), ['job-new'])

    def test_job_queue_advertises_supported_states_in_both_modes(self):
        states = ['queued', 'reading', 'extracting', 'review', 'blocked', 'failed', 'publishing', 'partial', 'published']
        self.setup_admin()
        with patch('server.urllib.request.urlopen', side_effect=OSError('offline')):
            status = self.client.get('/api/status').json()
            self.assertEqual(status['queue_states'], states)
            self.assertIs(status['queue_filename_search'], True)
            self.assertIs(status['queue_job_id_search'], True)
        with patch.object(self.server, 'DEMO', True), self.new_client() as demo:
            self.assertEqual(demo.get('/api/status').status_code, 401)
            self.assertEqual(demo.get('/').status_code, 200)
            status = demo.get('/api/status').json()
            self.assertEqual(status['queue_states'], states)
            self.assertIs(status['queue_filename_search'], True)
            self.assertIs(status['queue_job_id_search'], True)
        for state in states:
            with self.subTest(state=state):
                response = self.client.get('/api/jobs', params={'state': state})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json(), [])

    def test_job_queue_filters_before_limiting_and_keeps_a_changed_anchor(self):
        self.setup_admin()
        blocked = [f'job-{i:03d}' for i in range(104, -1, -1)]
        rows = [(job, 'blocked') for job in blocked] + [(f'new-{i:03d}', 'queued') for i in range(105)]
        with self.server.db() as con:
            con.executemany("INSERT INTO jobs(id,state,created) VALUES (?,?,'2026-11-01')", rows)

        def page(state, **params):
            response = self.client.get('/api/jobs', params={'state': state, **params})
            self.assertEqual(response.status_code, 200)
            return [row['id'] for row in response.json()]

        self.assertEqual(page('blocked'), blocked[:100])
        self.assertEqual(page('blocked', limit=101), blocked[:101])
        anchor = blocked[99]
        with self.server.db() as con:
            con.execute("UPDATE jobs SET state='review' WHERE id=?", (anchor,))
        self.assertEqual(page('blocked', before=anchor), blocked[100:])
        self.assertEqual(page('review'), [anchor])
        self.assertEqual(page('blocked', before='unknown-anchor'), [])
        self.assertEqual(page('published'), [])

    def test_job_filename_search_pages_literal_matches_from_the_whole_queue(self):
        self.setup_admin()
        fragment = '\u5408\u6210Report%_'
        name = fragment + "O'Brien.csv"
        rows = [(f'new-{i:03d}', 'current.csv', 'review', '2026-11-03') for i in range(105)]
        rows.extend([('a', name, 'review', None), ('b', name, 'review', '2026-11-01'),
                     ('c', name, 'blocked', '2026-11-01'), ('d', None, 'review', '2026-11-02'),
                     ('e', name.replace('%', 'X'), 'review', '2026-11-02'),
                     ('f', name.replace('_', 'X'), 'review', '2026-11-02')])
        with self.server.db() as con:
            con.executemany('INSERT INTO jobs(id,filename,state,created,text) VALUES (?,?,?,?,?)',
                            [(*row, 'only-in-body') for row in rows])

        def search(term, **params):
            response = self.client.post('/api/jobs/search', json={'filename': term, **params})
            self.assertEqual(response.status_code, 200)
            return response.json()

        with self.server.db() as con:
            version = con.execute('PRAGMA data_version').fetchone()[0]
            self.assertEqual(len(search('current.csv')), 100)
            self.assertEqual([r['id'] for r in search('  ' + fragment.swapcase() + '  ')], ['c', 'b', 'a'])
            first = search(fragment, state='review', limit=1)
            self.assertEqual([r['id'] for r in first], ['b'])
            self.assertEqual(set(first[0]), {'id', 'filename', 'state', 'error', 'created'})
            last = search(name, state='review', limit=1, before='b')
            self.assertEqual([(r['id'], r['created']) for r in last], [('a', None)])
            self.assertEqual(search(name, before='missing'), [])
            self.assertEqual(search('only-in-body'), [])
            self.assertEqual(con.execute('PRAGMA data_version').fetchone()[0], version)

    def test_job_id_search_returns_one_exact_summary_within_the_queue_scope(self):
        self.setup_admin()
        job = 'a0bcdefa-bcde-4fab-8abc-de0123456789'
        opaque = "Legacy_%'Z"
        with self.server.db() as con:
            con.executemany("INSERT INTO jobs(id,state,filename,created,text) VALUES (?,?,'duplicate.csv',?,'synthetic body')",
                            [(job, 'review', None), (opaque, 'review', '2026-11-02'),
                             (opaque + '-other', 'blocked', '2026-11-03')])
            con.execute("INSERT INTO jobs(id,state,filename) VALUES ('uuid-filename','review',?)", (job,))

        def search(identity, **params):
            response = self.client.post('/api/jobs/search', json={'job_id': identity, **params})
            self.assertEqual(response.status_code, 200)
            return response.json()

        summary = {'id': job, 'state': 'review', 'filename': 'duplicate.csv', 'created': None, 'error': None}
        with self.server.db() as con:
            version = con.execute('PRAGMA data_version').fetchone()[0]
            self.assertEqual(search(job.upper(), state='review', before=opaque, limit=1), [summary])
            self.assertEqual(search(job, state='blocked'), [])
            self.assertEqual(search(job, before=job), [])
            self.assertEqual([r['id'] for r in search('  ' + opaque + ' ')], [opaque])
            filename_matches = self.client.post('/api/jobs/search', json={'filename': job}).json()
            self.assertEqual([r['id'] for r in filename_matches], ['uuid-filename'])
            for missing in (opaque.lower(), opaque[:-1], job[:8], job.replace('-', ''), 'duplicate.csv', 'synthetic body'):
                self.assertEqual(search(missing), [])
            self.assertEqual(con.execute('PRAGMA data_version').fetchone()[0], version)
        with self.server.db() as con:
            con.execute("INSERT INTO jobs(id,state) VALUES (?,'blocked')", (job.upper(),))
        self.assertEqual([r['id'] for r in search(job.upper())], [job.upper()])
        self.assertEqual(search(job.upper(), state='review'), [])

    def test_job_filename_search_requires_session_origin_and_bounded_json(self):
        endpoint = '/api/jobs/search'
        self.assertEqual(self.client.post(endpoint, json={'filename': 'synthetic'}).status_code, 401)
        self.assertEqual(self.client.post(endpoint, json={'job_id': 'synthetic'}).status_code, 401)
        self.setup_admin()
        for origin in ('', 'https://outside.invalid'):
            response = self.client.post(endpoint, json={'filename': 'synthetic'}, headers={'origin': origin})
            self.assertEqual(response.status_code, 403)
            self.assertEqual(self.client.post(endpoint, json={'job_id': 'synthetic'}, headers={'origin': origin}).status_code, 403)
        for body in ({}, {'filename': '  '}, {'filename': 'z' * 121}, {'filename': 'x', 'state': 'unknown'},
                     {'filename': 'x', 'limit': 201}, {'filename': 'x', 'before': '  '}, {'filename': 'x', 'job_id': 'y'},
                     {'filename': 'x', 'job_id': None}, {'job_id': ' '}, {'job_id': 'x' * 129},
                     {'job_id': 'x', 'state': 'unknown'}, {'job_id': 'x', 'limit': 0}, {'job_id': 'x', 'before': ''}):
            with self.subTest(body=body):
                self.assertEqual(self.client.post(endpoint, json=body).status_code, 422)
        self.assertEqual(self.client.post(endpoint, data={'filename': 'synthetic'}).status_code, 422)
        self.assertEqual(self.client.post(endpoint, json={'filename': ' ' + 'z' * 120 + ' '}).status_code, 200)
        self.assertEqual(self.client.post(endpoint, json={'job_id': 'x' * 128}).status_code, 200)

    def test_job_queue_rejects_invalid_page_parameters(self):
        self.setup_admin()
        for params in ({'limit': 0}, {'limit': 201}, {'limit': 'invalid'}, {'before': ''},
                       {'before': '  '}, {'before': 'x' * 129}, {'state': ''}, {'state': 'all'}, {'state': 'Review'}):
            with self.subTest(params=params):
                self.assertEqual(self.client.get('/api/jobs', params=params).status_code, 422)

    def test_job_queue_can_page_through_legacy_tasks_without_a_creation_time(self):
        self.setup_admin()
        with self.server.db() as con:
            con.executemany('INSERT INTO jobs(id,created) VALUES (?,?)',
                            [('current', '2026-11-01T00:00:00Z'), ('old-a', None), ('old-b', ''), ('old-c', None)])
        for anchor, expected in [(None, ['current', 'old-c']), ('current', ['old-c', 'old-b']),
                                 ('old-c', ['old-b', 'old-a']), ('old-b', ['old-a']), ('old-a', [])]:
            with self.subTest(anchor=anchor):
                params = {'limit': 2, **({'before': anchor} if anchor else {})}
                response = self.client.get('/api/jobs', params=params)
                self.assertEqual(response.status_code, 200)
                self.assertEqual([row['id'] for row in response.json()], expected)
                for row in response.json():
                    if row['id'] in ('old-a', 'old-c'):
                        self.assertIsNone(row['created'])

    def test_staff_cannot_access_administration_or_exports(self):
        self.setup_admin()
        response = self.client.post('/api/admin/users', json={'username': 'staff', 'password': self.password, 'role': 'staff'})
        self.assertEqual(response.status_code, 200)
        with self.new_client() as staff:
            self.assertEqual(staff.post('/api/auth/login', json={'username': 'staff', 'password': self.password}).status_code, 200)
            self.assertEqual(staff.get('/api/jobs').status_code, 200)
            for route in ('/api/admin/users', '/api/admin/overview', '/api/admin/export/database', '/api/admin/export/archive'):
                self.assertEqual(staff.get(route).status_code, 403)
            self.assertEqual(staff.post('/api/admin/users', json={'username': 'illegal', 'password': self.password,
                                                                 'role': 'admin'}).status_code, 403)

    def test_default_confirmation_records_authenticated_actor_and_origin(self):
        self.setup_admin()
        response = self.client.post('/api/admin/users', json={'username': 'reviewer', 'password': self.password,
                                                             'role': 'staff'})
        self.assertEqual(response.status_code, 200)
        text = ('# SJD-SYNTHETIC\npatient_id,name,visit_date,event_id,code,value,unit,source_note\n'
                'SIM-DEFAULT-ACTOR,Synthetic Example,2026-10-23,am,pain,3,,pain: 3\n')
        job = self.upload_source(text.encode(), 'synthetic-default-actor.csv')
        candidate = self.server.extract_csv(text)
        version = hashlib.sha256(text.encode()).hexdigest()
        self.server.update(job, state='review', text=text, candidate=json.dumps(candidate), version=version)

        def publish(candidate, source_hash, days, actor, progress, on_progress):
            self.assertEqual(actor, 'reviewer')
            for field in progress['fields'].values():
                field.update(state='archived', observation='synthetic-default-observation')
            on_progress(progress)
            return {'patient': 'synthetic-default-patient', 'task': 'synthetic-default-task',
                    'window_start': '2026-11-08', 'window_end': '2026-12-06'}

        with self.new_client() as staff:
            self.assertEqual(staff.post('/api/auth/login', json={'username': 'reviewer', 'password': self.password}).status_code, 200)
            self.assertEqual(staff.get('/api/jobs/' + job).json()['history'], [])
            body = {'version': version, 'review_revision': 0, 'reviewed': True, 'followup_days': 30,
                    'accept_defaults': True, 'actor': 'forged-admin'}
            with patch.object(self.server.clinical, 'publish', side_effect=publish) as clinical_publish:
                response = staff.post('/api/jobs/' + job + '/approve', json=body)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(staff.post('/api/jobs/' + job + '/approve', json=body).json(), response.json())
                self.assertEqual(clinical_publish.call_count, 1)
        record = self.client.get('/api/jobs/' + job).json()
        self.assertEqual(record['history'][0]['actor'], 'reviewer')
        self.assertEqual(record['history'][0]['origin'], 'batch_default_accept')
        self.assertEqual(record['publication']['plan']['reviewer'], 'reviewer')
        with self.server.db() as con:
            audit = con.execute("SELECT detail FROM audit WHERE job=? AND event='field_reviewed'", (job,)).fetchone()
        self.assertEqual(json.loads(audit[0])['actor'], 'reviewer')
        self.assertEqual(json.loads(audit[0])['origin'], 'batch_default_accept')

    def test_validation_and_authentication_errors_do_not_echo_password(self):
        invalid = self.client.post('/api/auth/setup', json={'username': 'admin', 'password': self.password, 'email': 'extra'})
        self.assertEqual(invalid.status_code, 422)
        self.assertTrue(self.password not in invalid.text, 'Validation response echoed a credential')
        self.setup_admin()
        for username in ('admin', 'not-existing'):
            response = self.client.post('/api/auth/login', json={'username': username, 'password': self.password + '-wrong'})
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.json(), {'detail': 'Invalid username or password'})
            self.assertTrue(self.password not in response.text, 'Login response echoed a credential')
        response = self.client.post('/api/auth/login', json={'username': 'admin', 'password': 'x' * 129})
        self.assertEqual(response.status_code, 422)
        self.assertTrue('x' * 129 not in response.text, 'Validation response echoed oversized input')

    def test_streamed_multipart_is_bounded_before_parsing(self):
        self.setup_admin()
        header = (b'--synthetic-boundary\r\nContent-Disposition: form-data; name="file"; '
                  b'filename="synthetic.txt"\r\nContent-Type: text/plain\r\n\r\n')
        footer = b'\r\n--synthetic-boundary--\r\n'
        headers = {'content-type': 'multipart/form-data; boundary=synthetic-boundary'}
        # No Content-Length: the limit must count received bytes, not trust headers.
        with patch('starlette.requests.Request.form', side_effect=AssertionError('Oversized multipart reached parsing')) as parse:
            response = self.client.post('/api/upload', content=iter([header, b'x' * 6_000_000,
                                                                    b'x' * 6_000_000, footer]), headers=headers)
        self.assertNotIn('content-length', response.request.headers)
        self.assertEqual(response.status_code, 413)
        self.assertLess(len(response.content), 200)
        parse.assert_not_called()
        self.assertEqual(self.client.get('/api/jobs').json(), [])
        self.assertEqual(list((self.root / 'sources').iterdir()), [])
        self.assertEqual(self.client.post('/api/patient-registry', json={'patient_id': 'SIM-STREAM',
                                                                       'name': 'Synthetic Stream'}).status_code, 200)
        selection = (b'--synthetic-boundary\r\nContent-Disposition: form-data; name="patient_id"\r\n\r\n'
                     b'SIM-STREAM\r\n')
        response = self.client.post('/api/upload', content=iter([selection, header, b'Synthetic small streamed upload', footer]),
                                    headers=headers)
        self.assertNotIn('content-length', response.request.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(self.client.get('/api/jobs').json()), 1)

    def test_invalid_length_and_unauthenticated_stream_are_rejected(self):
        response = self.client.post('/api/upload', content=iter([b'Synthetic anonymous stream']))
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.client.post('/api/upload', content=b'example',
                                          headers={'content-length': 'not-a-number'}).status_code, 400)
        self.setup_admin()
        self.assertEqual(self.client.post('/api/upload', content=b'example',
                                          headers={'content-length': '-1'}).status_code, 413)
        self.assertEqual(self.client.get('/api/jobs').json(), [])

    def test_asgi_limit_accumulates_multiple_receive_messages(self):
        sent, reached = [], []

        async def application(scope, receive, send):
            reached.append(True)

        async def run():
            messages = iter([{'type': 'http.request', 'body': b'a' * 6_000_000, 'more_body': True},
                             {'type': 'http.request', 'body': b'b' * 6_000_000, 'more_body': True}])

            async def receive():
                return next(messages)

            async def send(message):
                sent.append(message)

            await self.server.RequestBodyLimit(application)({'type': 'http'}, receive, send)

        asyncio.run(run())
        self.assertEqual(reached, [])
        self.assertEqual(sent[0]['status'], 413)
        self.assertLess(len(sent[1]['body']), 200)

    def test_prepared_exports_download_the_original_files_and_audit_once(self):
        self.setup_admin()
        exports = self.root / 'exports'
        cases = [('database', 'jobs.sqlite', 'sjd-workbench-', '.sqlite', 'application/vnd.sqlite3'),
                 ('archive', 'business-archive.zip', 'sjd-business-', '.zip', 'application/zip')]
        with patch.object(self.server.clinical, 'search', return_value=[]):
            for kind, artifact, prefix, suffix, media_type in cases:
                before = set(exports.glob('*'))
                with patch.object(pathlib.Path, 'read_bytes', side_effect=AssertionError('Whole-file read')):
                    result = self.client.post(f'/api/admin/export/{kind}/prepare')
                self.assertEqual(result.status_code, 200)
                self.assertEqual(set(result.json()), {'export_id'})
                identifier = result.json()['export_id']
                self.assertRegex(identifier, r'^[a-f0-9]{32}$')
                directory, = set(exports.iterdir()) - before
                for _ in range(2):
                    download = self.client.get('/api/admin/export/prepared/' + identifier)
                    self.assertEqual(download.status_code, 200)
                    self.assertEqual(download.headers['cache-control'], 'no-store')
                    self.assertEqual(download.headers['content-type'], media_type)
                    self.assertEqual(download.headers['content-disposition'],
                                     f'attachment; filename="{prefix}{directory.name[:8]}{suffix}"')
                    self.assertEqual(download.content, (directory / artifact).read_bytes())
                self.assertEqual(set(exports.iterdir()) - before, {directory})
        with self.server.db() as con:
            counts = dict(con.execute("SELECT event,count(*) FROM audit WHERE event LIKE 'business_%_export' GROUP BY event"))
        self.assertEqual(counts, {'business_database_export': 1, 'business_archive_export': 1})

    def test_prepared_export_requires_the_creating_admin_session(self):
        prepare = '/api/admin/export/database/prepare'
        self.assertEqual(self.client.post(prepare).status_code, 401)
        self.setup_admin()
        self.assertEqual(self.client.post(prepare, headers={'Origin': 'http://invalid.example'}).status_code, 403)
        result = self.client.post(prepare)
        result.raise_for_status()
        download = '/api/admin/export/prepared/' + result.json()['export_id']
        for username, role, expected in [('staff', 'staff', 403), ('another-admin', 'admin', 404)]:
            self.client.post('/api/admin/users', json={'username': username, 'role': role,
                                                       'password': self.password}).raise_for_status()
            with self.new_client() as other:
                self.assertEqual(other.get(download).status_code, 401)
                other.post('/api/auth/login', json={'username': username, 'password': self.password}).raise_for_status()
                self.assertEqual(other.get(download).status_code, expected)
                if role == 'staff':
                    self.assertEqual(other.post(prepare).status_code, 403)
        with self.new_client() as second_session:
            second_session.post('/api/auth/login', json={'username': 'admin', 'password': self.password}).raise_for_status()
            self.assertEqual(second_session.get(download).status_code, 404)
            self.assertEqual(self.client.get(download).status_code, 200)
            second_session.post('/api/auth/password', json={'current_password': self.password,
                                                           'new_password': self.password + '-rotated'}).raise_for_status()
            self.assertEqual(self.client.get(download).status_code, 401)
            self.assertEqual(second_session.get(download).status_code, 404)

    def test_prepared_exports_expire_and_oldest_is_evicted_at_capacity(self):
        self.setup_admin()
        def prepare():
            result = self.client.post('/api/admin/export/database/prepare')
            result.raise_for_status()
            return '/api/admin/export/prepared/' + result.json()['export_id']

        with patch.object(self.server, 'MAX_PREPARED_EXPORTS', 1):
            oldest, newest = prepare(), prepare()
        self.assertEqual(self.client.get(oldest).status_code, 404)
        self.assertEqual(self.client.get(newest).status_code, 200)
        with patch.object(self.server, 'PREPARED_EXPORT_TTL_SECONDS', 0):
            expired = prepare()
        self.assertEqual(self.client.get(expired).status_code, 404)

    def test_prepared_export_preserves_failure_and_recovers_on_retry(self):
        self.setup_admin()
        original = b'Synthetic original'
        source = self.root / 'sources' / self.upload_source(original)
        exports = self.root / 'exports'
        route = '/api/admin/export/archive/prepare'
        def check_failures(detail):
            for _ in range(2):
                result = self.client.post(route)
                self.assertEqual(result.status_code, 503)
                self.assertEqual(set(result.json()), {'detail'})
                self.assertIn(detail, result.json()['detail'])
                self.assertEqual(list(exports.iterdir()), [])

        with patch.object(self.server.clinical, 'search', side_effect=RuntimeError('Synthetic service unavailable')):
            check_failures('Clinical resource export unavailable')
        source.write_bytes(b'Corrupt synthetic source')
        with patch.object(self.server.clinical, 'search', return_value=[]):
            check_failures('Source integrity mismatch')
        with self.server.db() as con:
            self.assertEqual(con.execute("SELECT count(*) FROM audit WHERE event='business_archive_export'").fetchone()[0], 0)
        self.assertEqual(self.client.post('/api/admin/export/database/prepare').status_code, 200)
        source.write_bytes(original)
        with patch.object(self.server.clinical, 'search', return_value=[]):
            repaired = self.client.post(route)
        repaired.raise_for_status()
        self.assertEqual(self.client.get('/api/admin/export/prepared/' + repaired.json()['export_id']).status_code, 200)
        with self.server.db() as con:
            self.assertEqual(con.execute("SELECT count(*) FROM audit WHERE event='business_archive_export'").fetchone()[0], 1)

    def test_sqlite_export_is_business_only_and_audited(self):
        self.setup_admin()
        job = self.upload_source()
        response = self.client.get('/api/admin/export/database')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertIn('attachment;', response.headers['content-disposition'])
        snapshot = self.root / 'downloaded-business.sqlite'
        snapshot.write_bytes(response.content)
        with contextlib.closing(sqlite3.connect(snapshot)) as con:
            self.assertEqual(con.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            tables = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertTrue({'jobs', 'audit', 'followup_outbox', 'outbox_audit', 'patient_registry', 'job_patient_association'} <= tables)
            self.assertTrue(not {'users', 'sessions', 'attempts'} & tables)
            self.assertEqual(con.execute('SELECT id FROM jobs').fetchone()[0], job)
        self.assertTrue(self.password.encode() not in response.content, 'Export included a credential')
        with self.server.db() as con:
            audit = con.execute("SELECT detail FROM audit WHERE event='business_database_export'").fetchone()
        self.assertEqual(json.loads(audit[0])['actor'], 'admin')

    def test_archive_allowlist_hashes_and_integrity_failure(self):
        self.setup_admin()
        content = b'Synthetic source archive test'
        job = self.upload_source(content)
        resources = {kind: [{'resourceType': kind, 'id': 'synthetic-' + kind.lower()}]
                     for kind in ('Patient', 'Encounter', 'Observation', 'Provenance', 'Task', 'Basic')}
        with patch.object(self.server.clinical, 'search', side_effect=lambda kind, params: resources[kind]) as search:
            response = self.client.get('/api/admin/export/archive')
        self.assertEqual(response.status_code, 200)
        self.assertEqual({call.args[0] for call in search.call_args_list}, set(resources))
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            self.assertEqual(set(archive.namelist()), {'jobs.sqlite', 'clinical-resources.json', 'manifest.json', 'sources/' + job})
            manifest = json.loads(archive.read('manifest.json'))
            self.assertIn('accounts', manifest['excluded'])
            self.assertEqual(json.loads(archive.read('clinical-resources.json')), resources)
            self.assertEqual(archive.read('sources/' + job), content)
            for item in manifest['files']:
                self.assertEqual(hashlib.sha256(archive.read(item['path'])).hexdigest(), item['sha256'])
        (self.root / 'sources' / job).write_bytes(b'Changed synthetic source')
        with patch.object(self.server.clinical, 'search', return_value=[]):
            self.assertEqual(self.client.get('/api/admin/export/archive').status_code, 503)
        with patch.object(self.server.clinical, 'search', side_effect=RuntimeError('Synthetic unavailable backend')):
            self.assertEqual(self.client.get('/api/admin/export/archive').status_code, 503)

    def test_export_checks_the_completed_zip_member_before_publishing(self):
        self.setup_admin()
        content = b'Synthetic source A\n' * 70000
        job = self.upload_source(content)
        name = 'sources/' + job
        expected = hashlib.sha256(content).hexdigest()
        write_member = zipfile.ZipFile.write

        def write_fixture(bundle, filename, arcname):
            if arcname == name:
                # Stand in for a serializer returning a different equal-length payload.
                bundle.writestr(arcname, content[:-1] + b'!')
            else:
                write_member(bundle, filename, arcname)

        with patch.object(self.server.clinical, 'search', return_value=[]):
            with patch.object(zipfile.ZipFile, 'write', write_fixture):
                for method, route in [('GET', 'archive'), ('POST', 'archive/prepare')]:
                    with self.subTest(route=route):
                        result = self.client.request(method, '/api/admin/export/' + route)
                        self.assertEqual(result.status_code, 503)
                        self.assertEqual(result.json(), {'detail': 'Source integrity mismatch; archive refused'})
            self.assertEqual(list((self.root / 'exports').iterdir()), [])
            with self.server.db() as con:
                self.assertEqual(con.execute("SELECT count(*) FROM audit WHERE event='business_archive_export'").fetchone()[0], 0)
            ready = self.client.post('/api/admin/export/archive/prepare')
            ready.raise_for_status()
            download = self.client.get('/api/admin/export/prepared/' + ready.json()['export_id'])
        download.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
            manifest = json.loads(archive.read('manifest.json'))
            digests = {entry['path']: entry['sha256'] for entry in manifest['files']}
            self.assertEqual(set(digests), set(archive.namelist()) - {'manifest.json'})
            self.assertEqual(digests[name], expected)
            for member, digest in digests.items():
                with archive.open(member) as stream:
                    self.assertEqual(hashlib.file_digest(stream, 'sha256').hexdigest(), digest)

    def test_overview_reports_actual_counts_and_dependency_failure(self):
        self.setup_admin()
        self.upload_source()
        with patch.object(self.server.clinical, 'tasks', return_value=[]):
            response = self.client.get('/api/admin/overview')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['jobs_by_state'], {'queued': 1})
        self.assertEqual(response.json()['patients'], 0)
        with patch.object(self.server.clinical, 'tasks', side_effect=RuntimeError('Synthetic unavailable backend')):
            self.assertEqual(self.client.get('/api/admin/overview').status_code, 503)

    def test_relink_uses_the_authenticated_reviewer_and_one_previewed_task(self):
        self.setup_admin()
        day, patient = '2026-07-01', 'SIM-CARD-A'
        candidate = {'patient_id': patient, 'name': 'Synthetic patient', 'visits': [
            {'date': day, 'facts': [{'code': 'pain'}]}]}
        receipt = {'task': 'prior-task', 'window_start': '2026-09-01', 'window_end': '2026-10-01'}
        card = outbox.publication_ready('synthetic-job', candidate, receipt)
        route = '/api/outbox/' + card['id'] + '/relink'
        history = '/api/outbox/' + card['id'] + '/history'
        def summary(identity, owner):
            return {'id': identity, 'status': 'requested', 'version': '3', 'completion_mode': 'reviewed-visit-only',
                    'binding': {'status': 'verified', 'patient_id': owner, 'index_date': day},
                    'window': {'start': '2026-09-15', 'end': '2026-10-13'}}
        wrong = summary('prior-task', 'SIM-OTHER-PATIENT')
        matching = summary('correct-task', patient)
        def events():
            with self.server.db() as con:
                return [tuple(row) for row in con.execute(
                    'SELECT actor,event,revision,detail FROM outbox_audit WHERE outbox_id=? ORDER BY id', (card['id'],))]
        before = events()
        with self.new_client() as anonymous:
            self.assertEqual(anonymous.get(route).status_code, 401)
            self.assertEqual(anonymous.post(route, json={}).status_code, 401)
            self.assertEqual(anonymous.get(history).status_code, 401)
        self.assertEqual(self.client.get(history).json(), {'item_id': card['id'], 'corrections': []})
        self.assertEqual(self.client.get('/api/outbox/missing/history').status_code, 404)
        self.assertEqual(self.client.post(history, json={}).status_code, 405)
        authorities = {entry['id']: entry for entry in (wrong, matching)}
        with patch.object(self.server.clinical, 'followup_task', side_effect=lambda identity, **kw: authorities[identity]), \
                patch.object(self.server.clinical, 'followup_candidates', return_value=[matching]) as find:
            preview = self.client.get(route)
            self.assertEqual(preview.status_code, 200, preview.text)
            self.assertNotIn('SIM-OTHER-PATIENT', preview.text)
            self.assertEqual(events(), before)
            find.assert_called_once_with(patient, day)
            shown = preview.json()
            self.assertEqual((shown['revision'], shown['old_task_id'], shown['new_task_id'], shown['task_status']),
                             (card['revision'], 'prior-task', 'correct-task', 'requested'))
            command = {k: shown[k] for k in ('revision', 'old_task_id', 'new_task_id', 'task_version')}
            command['reason'] = 'Confirmed against the reviewed synthetic visit'
            self.assertEqual(self.client.post(route, json={**command, 'actor': 'claimed-staff'}).status_code, 422)
            self.assertEqual(self.client.post(route, json=command, headers={'origin': 'https://invalid.example'}).status_code, 403)
            self.assertEqual(self.client.post(route, json={**command, 'new_task_id': 'different-task'}).status_code, 409)
            self.assertEqual(events(), before)
            self.assertEqual(self.client.get(history).json()['corrections'], [])
            saved = self.client.post(route, json=command)
            self.assertEqual(saved.status_code, 200, saved.text)
            item = saved.json()
            self.assertEqual(item['pending_send_gate'], 'open')
            self.assertEqual((item['task_id'], item['status'], item['due_date'], item['revision']),
                             ('correct-task', card['status'], card['due_date'], card['revision'] + 1))
            self.assertEqual(len(events()), len(before) + 1)
            actor, event, revision, detail = events()[-1]
            self.assertEqual((actor, event, revision), ('admin', 'task_relinked', item['revision']))
            self.assertEqual(json.loads(detail)['reason'], command['reason'])
            self.assertEqual(self.client.post(route, json=command).json(), item)
            self.assertEqual(len(events()), len(before) + 1)
            with patch.object(self.server.clinical, 'followup_task', side_effect=RuntimeError('Unavailable')):
                recovered = self.client.post(route, json=command)
            self.assertEqual(recovered.status_code, 200)
            self.assertEqual((recovered.json()['task_id'], recovered.json()['pending_send_gate']), ('correct-task', 'unverified'))
            self.assertEqual(len(events()), len(before) + 1)
        with patch.object(self.server.clinical, 'tasks', side_effect=RuntimeError('Synthetic offline')):
            queue = self.client.get('/api/outbox').json()
            self.assertIn('sync_error', queue)
            self.assertTrue(queue['task_link_history'])
        accounts.create_user('synthetic-staff', self.password, 'staff')
        with self.new_client() as staff, patch.object(self.server.clinical, 'request',
                                                     side_effect=AssertionError('Unexpected clinical access')):
            login = staff.post('/api/auth/login', json={'username': 'synthetic-staff', 'password': self.password})
            self.assertEqual(login.status_code, 200)
            response = staff.get(history)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertEqual(response.json(), {'item_id': card['id'], 'corrections': [
            {'revision': item['revision'], 'at': item['updated_at'], 'actor': actor, 'reason': command['reason'],
             'old_task_id': 'prior-task', 'new_task_id': 'correct-task'}]})
        self.assertEqual(len(events()), len(before) + 1)

    def test_upload_to_reviewed_pending_queue_never_sends(self):
        self.setup_admin()
        text = ('# SJD-SYNTHETIC\npatient_id,name,visit_date,event_id,code,value,unit,source_note\n'
                'SIM-HTTP,Synthetic Example,2026-10-23,am,pain,3,,pain: 3\n')
        with self.client:
            job = self.upload_source(text.encode(), 'synthetic.csv')
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                record = self.client.get('/api/jobs/' + job).json()
                if record['state'] not in ('queued', 'reading', 'extracting'):
                    break
                time.sleep(0.05)
            self.assertEqual(record['state'], 'review')
            with patch.object(self.server.clinical, 'tasks', return_value=[]):
                queue = self.client.get('/api/outbox').json()
            self.assertFalse(queue['delivery_enabled'])
            draft = queue['items'][0]
            self.assertEqual(draft['status'], 'draft')
            self.assertEqual(draft['pending_send_gate'], 'unlinked')
            edit = {'revision': draft['revision'], 'due_date': draft['due_date'], 'message': 'Synthetic follow-up message',
                    'status': 'pending_send', 'reason': 'Synthetic queue test'}
            self.assertEqual(self.client.post('/api/outbox/' + draft['id'], json=edit).status_code, 422)
            response = self.client.post('/api/jobs/' + job + '/review', json={'version': record['version'],
                'review_revision': 0, 'field_id': record['fields'][0]['id'], 'action': 'accept'})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()['history'][0]['actor'], 'admin')

            def publish(candidate, source_hash, days, actor, progress, on_progress):
                progress['patient'] = 'synthetic-patient'
                for field in progress['fields'].values():
                    field.update(state='archived', observation='synthetic-observation')
                on_progress(progress)
                return {'patient': 'synthetic-patient', 'task': 'synthetic-task', 'visits': 1, 'fields': 1,
                        'window_start': '2026-11-08', 'window_end': '2026-12-06'}

            with patch.object(self.server.clinical, 'publish', side_effect=publish):
                response = self.client.post('/api/jobs/' + job + '/approve', json={'version': record['version'],
                    'review_revision': 1, 'reviewed': True, 'followup_days': 30})
            self.assertEqual(response.status_code, 200)
            with patch.object(self.server.clinical, 'tasks', return_value=[]):
                pending = self.client.get('/api/outbox').json()['items'][0]
            self.assertEqual(pending['status'], 'pending_send')
            self.assertEqual(pending['task_id'], 'synthetic-task')
            self.assertEqual(pending['pending_send_gate'], 'unverified')
            self.assertEqual(self.client.post('/api/outbox/' + draft['id'], json=edit).status_code, 409)
            self.assertEqual(self.client.post('/api/outbox/' + draft['id'] + '/send').status_code, 404)
            system, day = self.server.clinical.SYSTEM, pending['index_date']
            patient_key = 'patient:' + pending['patient_id']
            patient_ref, encounter_ref = 'Patient/synthetic-patient', 'Encounter/synthetic-index'
            resource = {'resourceType': 'Task', 'id': pending['task_id'], 'meta': {'versionId': '2'}, 'intent': 'plan',
                        'for': {'reference': patient_ref}, 'identifier': [{'system': system, 'value': patient_key + ':followup:' + day}],
                        'input': [{'type': {'text': 'Index visit date'}, 'valueDate': day},
                                  {'type': {'text': 'Index event'}, 'valueReference': {'reference': encounter_ref}}],
                        'code': {'coding': [{'system': system, 'code': 'visit-based-followup-v1'}]}}
            patient = {'resourceType': 'Patient', 'id': 'synthetic-patient', 'identifier': [{'system': system, 'value': patient_key}]}
            encounter = {'resourceType': 'Encounter', 'id': 'synthetic-index', 'status': 'finished',
                         'subject': {'reference': patient_ref}, 'period': {'start': day}}
            command = {**edit, 'revision': pending['revision'], 'status': 'pending_send'}
            for task_status, subject, expected in [('requested', 'Patient/other', 409),
                                                    ('cancelled', patient_ref, 409), ('requested', patient_ref, 200)]:
                documents = {'Task/' + pending['task_id']: {**resource, 'status': task_status},
                             patient_ref: patient, encounter_ref: {**encounter, 'subject': {'reference': subject}}}
                with patch.object(self.server.clinical, 'request', side_effect=lambda method, path: documents[path.removeprefix('/fhir/R4/')]) as read:
                    response = self.client.post('/api/outbox/' + pending['id'], json=command)
                self.assertEqual([call.args for call in read.call_args_list], [('GET', '/fhir/R4/' + ref) for ref in documents])
                self.assertEqual(response.status_code, expected)
            self.assertEqual(response.json()['pending_send_gate'], 'open')
            completed = {'id': 'synthetic-task', 'status': 'completed', 'completion_mode': 'reviewed-visit-only',
                         'evidence': ['Encounter/synthetic-followup'],
                         'binding': {'status': 'verified', 'patient_id': pending['patient_id'], 'index_date': day}}
            with patch.object(self.server.clinical, 'tasks', return_value=[completed]):
                queue = self.client.get('/api/outbox').json()
            self.assertFalse(queue['delivery_enabled'])
            self.assertEqual(queue['items'][0]['status'], 'completed')
            self.assertEqual(queue['items'][0]['pending_send_gate'], 'inactive')


if __name__ == '__main__':
    unittest.main()
