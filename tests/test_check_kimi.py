"""Offline checks of the all-Kimi-only real-model probe with HTTPX MockTransport."""
import json
from pathlib import Path
import sys
import unittest
from contextlib import nullcontext
from unittest.mock import patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import check_kimi as probe


class KimiProbeTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch('kimi_binding._record', lambda provider: nullcontext(None)))

    def test_access_preflight_sends_only_one_authenticated_model_list_request(self):
        requests = []

        def handler(request):
            requests.append((request.method, str(request.url), request.content))
            self.assertEqual(request.headers['authorization'], 'Bearer invented-for-unit-test')
            return httpx.Response(200, json={'data': [{'id': probe.MODEL}]})

        with patch.dict('os.environ', {'MOONSHOT_API_KEY': ' invented-for-unit-test\n'}, clear=True):
            summary = probe.check_access(transport=httpx.MockTransport(handler))
        self.assertEqual(summary, {'status': 'passed', 'check': 'model_list', 'model': probe.MODEL})
        self.assertEqual(requests, [('GET', 'https://api.moonshot.cn/v1/models', b'')])

    def test_access_errors_are_distinct_and_sanitized(self):
        cases = [
            (401, {}, 'api_authentication_failed'), (403, {}, 'api_permission_denied'),
            (404, {}, 'api_request_failed'),
            (429, {'error': {'type': 'exceeded_current_quota_error'}}, 'api_quota_exceeded'),
            (429, {'error': {'type': 'engine_overloaded_error'}}, 'api_service_busy'),
            (429, {'error': {'type': 'rate_limit_reached_error'}}, 'api_rate_limited'),
            (307, {}, 'api_request_failed'), (200, {'data': []}, 'api_model_unavailable'),
            (200, {'data': [{'oops': 'missing id'}]}, 'api_invalid_response')
        ]
        for status, body, expected in cases:
            with self.subTest(status=status, reason=expected), \
                    patch.dict('os.environ', {'MOONSHOT_API_KEY': 'invented-for-unit-test'}, clear=True):
                def handler(request):
                    return httpx.Response(status, json=body, headers={'Location': 'https://invalid.example'})
                with self.assertRaisesRegex(probe.CheckError, '^' + expected + '$'):
                    probe.check_access(transport=httpx.MockTransport(handler))

    def scenario(self, fault=''):
        routes = []
        index = 'b' * 64
        job = 'a' * 32
        scope = 'public_question_selected_passages_and_reports'

        def handler(req):
            path = req.url.path
            routes.append((req.method, path))
            self.assertEqual(req.url.host, '127.0.0.1')
            self.assertEqual(req.headers['origin'], 'http://127.0.0.1:18000')
            if path == '/':
                return httpx.Response(200)
            if path.endswith('/catalog'):
                if fault == 'workbench_auth':
                    return httpx.Response(401, text='SYNTHETIC_PRIVATE_RESPONSE')
                if fault == 'redirect':
                    return httpx.Response(307, headers={'location':'https://invalid.example'})
                return httpx.Response(200, json={
                    'index_sha256': index, 'collaboration':{'enabled':True, 'providers':['kimi'],
                        'modes':['local_kimi'] if fault == 'hybrid_only' else ['all_kimi']},
                    'consultation':{'providers':[{'provider':'kimi', 'enabled':True, 'configured':True,
                        'model':'kimi-k2.6' if fault == 'old_model' else probe.MODEL}]}})
            if path.endswith('/collaborate'):
                self.assertEqual(req.method, 'POST')
                body = json.loads(req.content)
                self.assertEqual(body['provider'], 'kimi')
                self.assertEqual(body['expert_mode'], 'all_kimi')
                self.assertTrue(body['public_topic_confirmed'] and body['public_evidence_confirmed'])
                self.assertEqual(body['index_sha256'], index)
                return httpx.Response(200, json={'job_id':job, 'status':'running'})
            self.assertEqual((req.method,path), ('GET',probe.API + '/collaborations/' + job))
            calls = [{'role':r, 'provider':'kimi', 'model':probe.MODEL, 'reported_model':probe.MODEL,
                      'status':'completed', 'attempted':True, 'sent_passage_count':int(r in ('evidence','pharmacy')),
                      'sent_scope':'public_question_only' if r == 'tcm' else scope} for r in probe.ROLES]
            if fault == 'upstream_auth':
                calls = [{**calls[0], 'status':'failed','provider_error':'api_authentication_failed'}]
            if fault == 'upstream_model':
                calls[1]['reported_model'] = 'unexpected'
            result = {'execution':'all_kimi', 'provider':'kimi', 'model':probe.MODEL,'index_sha256':index,
                      'role_models':{r:{'provider':'kimi','model':probe.MODEL} for r in probe.ROLES},
                      'model_calls':calls, 'status':'partial' if fault == 'upstream_auth' else 'completed',
                      'sent_scope':scope, 'retrieval_budget':{'included':1}, 'roles':dict.fromkeys(probe.ROLES,'completed'),
                      'synthesis':{'overview':'SYNTHETIC_PRIVATE_RESPONSE'}}
            return httpx.Response(200, json={'status':result['status'],'job_id':job,'result':result})

        return httpx.MockTransport(handler), routes

    def test_passes_only_with_four_verified_kimi_receipts(self):
        transport, routes = self.scenario()
        summary = probe.check(18000, transport=transport, poll_interval=0)
        self.assertEqual(summary['verified_calls'], 4)
        self.assertEqual(summary['selected_public_passages'], 1)
        self.assertNotIn('SYNTHETIC_PRIVATE_RESPONSE', json.dumps(summary))
        self.assertEqual([p for m,p in routes if m == 'POST'], [probe.API + '/collaborate'])

    def test_upstream_auth_and_unverified_model_never_resubmit(self):
        for fault, reason in [('upstream_auth','kimi_authentication_failed'),
                              ('upstream_model','incomplete_or_unverified_kimi_call')]:
            transport, routes = self.scenario(fault)
            with self.subTest(fault=fault), self.assertRaisesRegex(probe.CheckError, '^'+reason+'$'):
                probe.check(18000, transport=transport, poll_interval=0)
            self.assertEqual([p for m,p in routes if m == 'POST'], [probe.API + '/collaborate'])

    def test_refuses_invalid_config_auth_and_redirect_before_dispatch(self):
        for fault, reason in [('hybrid_only','all_kimi_31_not_configured'),('old_model','all_kimi_31_not_configured'),
                              ('workbench_auth','workbench_authentication_or_access_failed'),
                              ('redirect','workbench_request_failed')]:
            transport, routes = self.scenario(fault)
            with self.subTest(fault=fault), self.assertRaisesRegex(probe.CheckError, '^'+reason+'$'):
                probe.check(18000, transport=transport)
            self.assertFalse(any(method == 'POST' for method,_ in routes))


if __name__ == '__main__':
    unittest.main()
