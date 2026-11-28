"""Loopback binding controls tested without a real credential, console or network."""
import unittest
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

import department
from kimi_binding import BindingError


class KimiBindingRouteTests(unittest.TestCase):
    route = '/api/department/knowledge/kimi-binding'
    origin = 'http://127.0.0.1:19016'

    def setUp(self):
        self.app = FastAPI()
        self.user = {'role': 'admin', 'id': 'local-admin'}

        @self.app.middleware('http')
        async def local_session(request, call_next):
            request.state.user = self.user
            return await call_next(request)

        self.app.include_router(department.router)
        self.client = self.enterContext(TestClient(self.app, base_url=self.origin, client=('127.0.0.1', 1024)))
        self.enterContext(patch.object(department, '_windows_desktop', True))
        self.enterContext(patch.object(department, '_binding_windows', {}))
        self.enterContext(patch.object(department.subprocess, 'CREATE_NO_WINDOW', 0x08000000, create=True))
        self.status = self.enterContext(patch('kimi_binding.binding_status', return_value='unbound'))
        self.save = self.enterContext(patch('kimi_binding.bind_current'))
        self.window = self.enterContext(patch('department.subprocess.Popen'))
        self.window.return_value.poll.return_value = None

    def post(self, data=None, headers=None, route=None):
        return self.client.post(route or self.route, json={'action': 'bind'} if data is None else data,
                                headers={'origin': self.origin} | (headers or {}))

    def test_requires_local_admin_matching_origin_and_no_forwarding(self):
        for user in (None, {'id': 'staff', 'role': 'staff'}):
            self.user = user
            self.assertEqual(self.post().status_code, 403)
        self.user = {'role': 'admin', 'id': 'administrator'}
        for headers in ({'origin': 'http://localhost:19016'}, {'sec-fetch-site': 'cross-site'},
                        {'forwarded': 'for=127.0.0.1'}, {'x-forwarded-proto': 'http'}):
            self.assertEqual(self.post(headers=headers).status_code, 403)
        with TestClient(self.app, base_url=self.origin, client=('192.0.2.1', 8080)) as remote:
            self.assertEqual(remote.get(self.route).status_code, 403)
        with patch.object(department, '_windows_desktop', False):
            self.assertEqual(self.post().status_code, 403)
        self.assertEqual(self.client.get(self.route + '?input=untrusted').status_code, 403)
        self.assertEqual(self.client.request('GET', self.route, content='untrusted').status_code, 422)
        self.assertEqual(self.post({'action': 'bind', 'value': 'untrusted'}).status_code, 422)
        self.assertEqual(self.post({'action': 'launch arbitrary command'}).status_code, 422)
        self.assertEqual(self.post(route='/api/department/knowledge/api-binding/custom').status_code, 404)
        self.assertEqual(self.post(route='/api/department/knowledge/api-binding/deepseek',
                                   headers={'origin': 'http://invalid.example'}).status_code, 403)
        self.status.assert_not_called()
        self.save.assert_not_called()
        self.window.assert_not_called()

    def test_native_confirmation_for_demo_and_one_window_per_run(self):
        self.user = {'role': 'admin', 'id': 'demo'}
        with patch.object(department.pathlib.Path, 'is_file', return_value=True):
            self.assertTrue(self.post().json()['window_open'])
        self.assertTrue(self.post().json()['window_open'])
        self.save.assert_not_called()
        self.window.assert_called_once()
        args = self.window.call_args.args[0]
        self.assertEqual(args[0], str(department.pathlib.Path(department.sys.executable).with_name('pythonw.exe')))
        self.assertEqual(args[1], '-B')
        self.assertEqual(args[2], str(department.pathlib.Path(department.__file__).resolve().parents[1] / 'scripts/check_kimi.py'))
        self.assertEqual(args[3:], ['--bind-interactive', '--provider', 'kimi', '--reuse-current'])
        self.assertEqual(self.window.call_args.kwargs['creationflags'], 0x08000000)
        self.window.return_value.poll.return_value = 0
        self.status.return_value = 'bound'
        self.assertEqual(self.client.get(self.route).json(), {'bound': True, 'window_open': False, 'window_failed': False})
        with patch.object(department.pathlib.Path, 'is_file', return_value=False):
            self.assertTrue(self.post({'action':'replace'}).json()['window_open'])
        self.assertEqual(self.window.call_args.args[0][0:2], [department.sys.executable, '-B'])
        self.assertEqual(self.window.call_args.args[0][3:], ['--bind-interactive', '--provider', 'kimi'])
        self.assertEqual(self.window.call_args.kwargs['creationflags'], 0x08000000)

    def test_reuses_current_only_on_first_binding_and_falls_back_on_rejection(self):
        self.assertTrue(self.post().json()['bound'])
        self.save.assert_called_once_with('kimi')
        self.window.assert_not_called()
        self.status.return_value = 'bound'
        self.assertTrue(self.post().json()['bound'])
        self.save.assert_called_once_with('kimi')
        self.status.return_value = 'unbound'
        self.assertEqual(self.post({'action':'replace'}).status_code, 409)
        for reason in ('api_authentication_failed', 'invalid_key_format'):
            with self.subTest(reason=reason), patch.object(department, '_binding_windows', {}):
                self.window.reset_mock()
                self.save.side_effect = BindingError(reason)
                self.assertTrue(self.post().json()['window_open'])
                self.window.assert_called_once()
                self.assertEqual(self.window.call_args.args[0][3:], ['--bind-interactive', '--provider', 'kimi'])

    def test_each_provider_uses_its_own_binding_and_native_dialog(self):
        base = '/api/department/knowledge/api-binding/'
        self.status.side_effect = lambda provider: 'bound' if provider == 'kimi' else 'unbound'
        self.assertTrue(self.client.get(base + 'kimi').json()['bound'])
        self.assertFalse(self.client.get(base + 'deepseek').json()['bound'])
        self.assertTrue(self.post(route=base + 'deepseek').json()['bound'])
        self.save.assert_called_once_with('deepseek')
        self.user = {'role': 'admin', 'id': 'demo'}
        handles = [Mock(), Mock()]
        for handle in handles:
            handle.poll.return_value = None
        self.window.side_effect = handles
        self.assertTrue(self.post({'action':'replace'}, route=base + 'kimi').json()['window_open'])
        self.assertFalse(self.client.get(base + 'deepseek').json()['window_open'])
        self.assertTrue(self.post(route=base + 'deepseek').json()['window_open'])
        self.assertTrue(self.post(route=base + 'deepseek').json()['window_open'])
        self.assertEqual(self.window.call_count, 2)
        self.assertEqual([call.args[0][3:] for call in self.window.call_args_list],
                         [['--bind-interactive', '--provider', 'kimi'],
                          ['--bind-interactive', '--provider', 'deepseek', '--reuse-current']])
        handles[1].poll.return_value = 1
        self.assertTrue(self.client.get(base + 'deepseek').json()['window_failed'])
        self.assertFalse(self.client.get(self.route).json()['window_failed'])
