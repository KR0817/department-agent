"""Current-user provider bindings for the Windows workbench."""
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
from functools import lru_cache
import json
import os

import httpx

MODEL = 'kimi-k3.1-pro'
API_PROVIDERS = {
    'kimi': {'url': 'https://api.moonshot.cn/v1/chat/completions', 'target': 'DepartmentAgent/Kimi/api.moonshot.cn',
             'key_env': 'MOONSHOT_API_KEY', 'model_env': 'DEPARTMENT_KIMI_MODEL', 'model': 'kimi-k2.6'},
    'deepseek': {'url': 'https://api.deepseek.com/chat/completions', 'target': 'DepartmentAgent/DeepSeek/api.deepseek.com',
                 'key_env': 'DEEPSEEK_API_KEY', 'model_env': 'DEPARTMENT_DEEPSEEK_MODEL', 'model': 'deepseek-flash'},
}
CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2  # This user, across logons on this device.
MAX_BLOB = 2560


class BindingError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _provider_entry(provider):
    if not isinstance(provider, str) or provider not in API_PROVIDERS:
        raise BindingError('invalid_provider')
    return API_PROVIDERS[provider]


class _Credential(ctypes.Structure):
    _fields_ = [('Flags', wintypes.DWORD), ('Type', wintypes.DWORD),
                ('TargetName', wintypes.LPWSTR), ('Comment', wintypes.LPWSTR),
                ('LastWritten', wintypes.FILETIME), ('CredentialBlobSize', wintypes.DWORD),
                ('CredentialBlob', ctypes.POINTER(ctypes.c_ubyte)), ('Persist', wintypes.DWORD),
                ('AttributeCount', wintypes.DWORD), ('Attributes', ctypes.c_void_p),
                ('TargetAlias', wintypes.LPWSTR), ('UserName', wintypes.LPWSTR)]


@lru_cache(maxsize=1)
def _vault():
    if os.name != 'nt':
        raise BindingError('binding_unavailable')
    try:
        api = ctypes.WinDLL('advapi32', use_last_error=True)
    except OSError:
        raise BindingError('binding_unavailable') from None
    ptr = ctypes.POINTER(_Credential)
    api.CredReadW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ptr))
    api.CredReadW.restype = wintypes.BOOL
    api.CredWriteW.argtypes = (ptr, wintypes.DWORD)
    api.CredWriteW.restype = wintypes.BOOL
    api.CredFree.argtypes = (ctypes.c_void_p,)
    api.CredFree.restype = None
    return api


@contextmanager
def _record(provider):
    target = _provider_entry(provider)['target']
    if os.name != 'nt':
        yield None
        return
    api = _vault()
    ptr = ctypes.POINTER(_Credential)()
    if not api.CredReadW(target, CRED_TYPE_GENERIC, 0, ctypes.byref(ptr)):
        if ctypes.get_last_error() == 1168:  # ERROR_NOT_FOUND
            yield None
            return
        raise BindingError('binding_unavailable')
    try:
        record = ptr.contents
        if not (record.CredentialBlob and 0 < record.CredentialBlobSize <= MAX_BLOB):
            raise BindingError('binding_unavailable')
        yield record
    finally:
        api.CredFree(ptr)


def binding_status(provider='kimi'):
    """Inspect only the requested provider's binding."""
    with _record(provider) as record:
        return 'unbound' if record is None else 'bound'


def resolved_key(provider='kimi'):
    """Resolve inside the transport process only. Never expose through the CLI or HTTP."""
    with _record(provider) as record:
        if record is not None:
            try:
                return ctypes.string_at(record.CredentialBlob, record.CredentialBlobSize).decode('ascii')
            except UnicodeDecodeError:
                raise BindingError('binding_unavailable') from None
    return os.environ.get(_provider_entry(provider)['key_env'], '').strip()


def _store(key, provider):
    target = _provider_entry(provider)['target']
    api = _vault()
    blob = (ctypes.c_ubyte * len(key)).from_buffer_copy(key.encode('ascii'))
    record = _Credential(Type=CRED_TYPE_GENERIC, TargetName=target, Persist=CRED_PERSIST_LOCAL_MACHINE,
                         CredentialBlob=blob, CredentialBlobSize=len(blob))
    try:
        if not api.CredWriteW(ctypes.byref(record), 0):
            raise BindingError('binding_unavailable')
    finally:
        ctypes.memset(blob, 0, len(blob))


def check_access(model=None, *, provider='kimi', transport=None, key=None):
    """Verify access against the fixed official model list without inference."""
    from department_llm import api_failure_code

    entry = _provider_entry(provider)
    if model is None:
        model = MODEL if provider == 'kimi' else os.environ.get(entry['model_env'], entry['model'])
    key = resolved_key(provider) if key is None else key
    if not key:
        raise BindingError('api_key_missing')
    if len(key) > MAX_BLOB or not key.isascii() or not key.isprintable() or ' ' in key:
        raise BindingError('invalid_key_format')
    try:
        with httpx.Client(transport=transport, trust_env=False, follow_redirects=False, timeout=15) as client:
            url = entry['url'].removesuffix('/chat/completions') + '/models'
            with client.stream('GET', url, headers={'Authorization': 'Bearer ' + key}) as response:
                if response.status_code != 200:
                    code = api_failure_code(response, provider) if response.status_code != 404 else 'api_request_failed'
                    raise BindingError(code)
                raw = bytearray()
                for chunk in response.iter_bytes(chunk_size=4096):
                    raw.extend(chunk)
                    if len(raw) > 131072:
                        raise BindingError('api_response_limit')
    except httpx.HTTPError:
        raise BindingError('api_request_failed') from None
    try:
        models = json.loads(raw)['data']
        if not isinstance(models, list) or any(not isinstance(row, dict) or not isinstance(row.get('id'), str)
                                               for row in models):
            raise ValueError
    except (ValueError, TypeError, KeyError, RecursionError):
        raise BindingError('api_invalid_response') from None
    if not any(row['id'] == model for row in models):
        raise BindingError('api_model_unavailable')
    return {'status': 'passed', 'check': 'model_list', 'model': model}


def bind_key(candidate, provider='kimi'):
    """Validate against this provider before replacing only its binding."""
    _provider_entry(provider)
    _vault()
    key = candidate.strip()
    check_access(key=key, provider=provider)
    _store(key, provider)
    return {'status': 'bound'}


def bind_current(provider='kimi'):
    """Adopt this process's configured key once. A prior binding has precedence."""
    entry = _provider_entry(provider)
    if binding_status(provider) == 'bound':
        return {'status': 'bound'}
    return bind_key(os.environ.get(entry['key_env'], ''), provider)
