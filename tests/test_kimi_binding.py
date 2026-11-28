"""Synthetic tests for the current-user Windows workbench binding."""
from contextlib import ExitStack, nullcontext
import ctypes
from ctypes import wintypes
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch
import uuid

import httpx

CLINICAL = Path(__file__).resolve().parents[1] / 'clinical'
sys.path.insert(0, str(CLINICAL))
sys.path.insert(0, str(CLINICAL.parent / 'scripts'))
import check_kimi
import department_llm as llm
import kimi_binding as binding


class BindingTests(unittest.TestCase):
    def test_deepseek_binding_confines_credential_model_check_and_write_to_selected_provider(self):
        self.assertEqual(binding.API_PROVIDERS['kimi']['target'], 'DepartmentAgent/Kimi/api.moonshot.cn')
        self.assertNotEqual(binding.API_PROVIDERS['deepseek']['target'], binding.API_PROVIDERS['kimi']['target'])
        available = 'deepseek-v4-pro'

        def answer(request):
            self.assertEqual((request.method, str(request.url)), ('GET', 'https://api.deepseek.com/models'))
            self.assertEqual(request.headers['Authorization'], 'Bearer synthetic-deepseek')
            return httpx.Response(200, json={'data': [{'id': available}]})

        check = binding.check_access
        env = {'DEEPSEEK_API_KEY': 'synthetic-deepseek', 'MOONSHOT_API_KEY': 'synthetic-kimi',
               'DEPARTMENT_DEEPSEEK_MODEL': 'deepseek-v4-pro'}
        with patch.object(binding, '_vault'), patch.object(binding, '_record', lambda provider: nullcontext(None)), \
                patch.dict(os.environ, env, clear=True), patch.object(binding, '_store') as write, \
                patch.object(binding, 'check_access', side_effect=lambda **kw: check(transport=httpx.MockTransport(answer), **kw)):
            self.assertEqual(binding.bind_current('deepseek'), {'status': 'bound'})
            write.assert_called_once_with('synthetic-deepseek', 'deepseek')
            available = 'deepseek-flash'
            with self.assertRaisesRegex(binding.BindingError, '^api_model_unavailable$'):
                binding.bind_current('deepseek')
            write.assert_called_once()

    def test_missing_deepseek_configuration_never_uses_kimi_and_unknown_provider_never_reaches_network(self):
        with patch.object(binding, '_record', lambda provider: nullcontext(None)), \
                patch.dict(os.environ, {'MOONSHOT_API_KEY': 'synthetic-kimi'}, clear=True), \
                patch.object(binding.httpx, 'Client') as client:
            self.assertEqual(binding.resolved_key('deepseek'), '')
            with self.assertRaisesRegex(binding.BindingError, '^api_key_missing$'):
                binding.check_access(provider='deepseek')
            with self.assertRaisesRegex(binding.BindingError, '^invalid_provider$'):
                binding.check_access(provider='untrusted', key='synthetic')
            client.assert_not_called()

    def test_cli_deepseek_access_uses_provider_default_model(self):
        flags = ['check_kimi.py', '--provider', 'deepseek', '--check-access']
        with patch.object(sys, 'argv', flags), patch.object(sys, 'stdout', io.StringIO()), \
                patch.object(check_kimi, 'check_access', return_value={'status': 'passed'}) as check:
            self.assertEqual(check_kimi.main(), 0)
            check.assert_called_once_with(None, provider='deepseek')

    def test_interactive_cli_opens_dialog_without_reading_stdin(self):
        for reuse, stdin, provider in ((False, None, 'kimi'), (True, io.StringIO('synthetic-redirected'), 'deepseek')):
            flags = ['--bind-interactive'] + (['--reuse-current'] if reuse else [])
            if provider != 'kimi':
                flags.extend(['--provider', provider])
            dialog = Mock()
            dialog.run_dialog.return_value = {'status': 'bound'}
            with self.subTest(reuse=reuse), patch.object(check_kimi.os, 'name', 'nt'), \
                    patch.dict(sys.modules, {'kimi_binding_dialog': dialog}), \
                    patch.object(sys, 'argv', ['check_kimi.py', *flags]), \
                    patch.object(sys, 'stdin', stdin), patch.object(sys, 'stdout', io.StringIO()) as stdout:
                self.assertEqual(check_kimi.main(), 0)
                self.assertEqual(json.loads(stdout.getvalue()), {'status': 'bound'})
                dialog.run_dialog.assert_called_once_with(reuse, provider=provider)
                if stdin is not None:
                    self.assertEqual(stdin.tell(), 0)

    def test_closed_dialog_returns_stable_cli_reason(self):
        dialog = Mock()
        dialog.run_dialog.side_effect = binding.BindingError('binding_cancelled')
        with patch.object(check_kimi.os, 'name', 'nt'), patch.dict(sys.modules, {'kimi_binding_dialog': dialog}), \
                patch.object(sys, 'argv', ['check_kimi.py', '--bind-interactive']), \
                patch.object(sys, 'stdout', io.StringIO()) as stdout:
            self.assertEqual(check_kimi.main(), 1)
            self.assertEqual(json.loads(stdout.getvalue()), {'status': 'failed', 'reason': 'binding_cancelled'})

    def test_replacement_validates_candidate_before_write_and_keeps_old_on_rejection(self):
        def reject(request):
            self.assertEqual((request.method, str(request.url)), ('GET', 'https://api.moonshot.cn/v1/models'))
            self.assertEqual(request.headers['Authorization'], 'Bearer synthetic-replacement')
            return httpx.Response(401, text='untrusted-upstream')

        check = binding.check_access
        with patch.object(binding, '_vault'), \
                patch.object(binding, 'check_access', side_effect=lambda **kw: check(transport=httpx.MockTransport(reject), **kw)), \
                patch.object(binding, '_store') as write:
            with self.assertRaises(binding.BindingError) as failure:
                binding.bind_key('synthetic-replacement')
        self.assertEqual(str(failure.exception), 'api_authentication_failed')
        write.assert_not_called()

    def test_adoption_leaves_prior_binding_alone_and_validates_legacy_configuration(self):
        with patch.object(binding, 'binding_status', return_value='bound'), patch.object(binding, 'bind_key') as adopt:
            self.assertEqual(binding.bind_current(), {'status': 'bound'})
            adopt.assert_not_called()
        with patch.object(binding, '_vault'), patch.object(binding, '_record', lambda provider: nullcontext(None)), \
                patch.dict(os.environ, {'MOONSHOT_API_KEY': 'synthetic-legacy'}, clear=True), \
                patch.object(binding, 'check_access') as check, patch.object(binding, '_store') as write:
            self.assertEqual(binding.bind_current(), {'status': 'bound'})
            check.assert_called_once_with(key='synthetic-legacy', provider='kimi')
            write.assert_called_once_with('synthetic-legacy', 'kimi')

    def test_bound_value_precedes_environment_in_real_transport_and_is_absent_from_config(self):
        env = {'MOONSHOT_API_KEY': 'synthetic-obsolete-kimi', 'DEEPSEEK_API_KEY': 'synthetic-obsolete-deepseek'}
        for provider, model in (('kimi', binding.MODEL), ('deepseek', 'deepseek-flash')):
            fake = ('synthetic-bound-' + provider).encode()
            blob = (ctypes.c_ubyte * len(fake)).from_buffer_copy(fake)
            row = binding._Credential(CredentialBlob=blob, CredentialBlobSize=len(blob))

            def own_record(requested_provider):
                self.assertEqual(requested_provider, provider)
                return nullcontext(row)

            with self.subTest(provider=provider), patch.object(binding, '_record', own_record), \
                    patch.dict(os.environ, env, clear=True), patch.object(llm.httpx, 'Client') as client:
                config = llm.model_configuration(provider)
                self.assertEqual(config, {'provider': provider, 'model': model, 'transport': 'https', 'configured': True})
                result = client.return_value.__enter__.return_value.stream
                response = result.return_value.__enter__.return_value
                response.status_code = 200
                response.iter_bytes.return_value = [json.dumps({'model': model, 'choices': [
                    {'finish_reason': 'stop', 'message': {'role': 'assistant', 'content': '{}'}}]}).encode()]
                schema = {'$defs': {'AnswerSection': {'properties': {'evidence_ids': {}}}}}
                request = llm.structured_request(model, 'Public synthetic question',
                                                 dict(kind='general', subject='methods', question='What is a cohort?'), schema)
                llm.api_completion(request, provider)
                self.assertEqual(result.call_args.args[:2], ('POST', binding.API_PROVIDERS[provider]['url']))
                self.assertEqual(result.call_args.kwargs['headers']['Authorization'], 'Bearer ' + fake.decode())

    @unittest.skipUnless(os.name == 'nt', 'requires Windows Credential Manager')
    def test_cold_process_recovers_two_isolated_synthetic_records(self):
        """Each test-only target is distinct from both production bindings."""
        prefix = 'DepartmentAgent/UnitTest/' + uuid.uuid4().hex + '/'
        erase = binding._vault().CredDeleteW
        erase.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD)
        erase.restype = wintypes.BOOL
        with ExitStack() as cleanup:
            for provider in ('kimi', 'deepseek'):
                target = prefix + provider
                cleanup.enter_context(patch.dict(binding.API_PROVIDERS[provider], {'target': target}))
                self.assertEqual(binding.binding_status(provider), 'unbound')
                binding._store('synthetic-' + provider, provider)
                cleanup.callback(lambda target=target: self.assertTrue(erase(target, binding.CRED_TYPE_GENERIC, 0)))
            program = """import sys
sys.path.insert(0, sys.argv[1])
import kimi_binding as k
for provider in ('kimi', 'deepseek'):
    k.API_PROVIDERS[provider]['target'] = sys.argv[2] + provider
    assert k.binding_status(provider) == 'bound'
    assert k.resolved_key(provider) == 'synthetic-' + provider
"""
            result = subprocess.run([sys.executable, '-I', '-c', program, str(CLINICAL), prefix],
                                    capture_output=True, timeout=30)
            self.assertEqual((result.returncode, result.stdout), (0, b''))
