"""Same-origin adapters protected by the clinical workbench session boundary."""
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import threading

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

router = APIRouter(prefix='/api/department')
_services = {}
_lock = threading.Lock()
_workspaces = {}
_binding_lock = threading.Lock()
_binding_windows = {}
_windows_desktop = sys.platform == 'win32'


def source_root(name):
    value = os.environ.get('DEPARTMENT_' + name.upper() + '_ROOT', '')
    return pathlib.Path(value) if value else None


def configured(name):
    root = source_root(name)
    suffix = 'app/extractive.py' if name == 'knowledge' else 'src/mingyirx/case_import.py'
    return root is not None and (root / suffix).is_file()


def service(name):
    if not configured(name):
        raise HTTPException(503, 'Department module is not configured')
    with _lock:
        if name not in _services:
            if name == 'knowledge':
                from department_knowledge import Knowledge
                data = pathlib.Path(os.environ.get('AGENT_DATA', '/data'))
                _services[name] = Knowledge(source_root(name), history_path=data / 'expert-history.sqlite')
            else:
                from department_analysis import Analysis
                _services[name] = Analysis(source_root(name))
        return _services[name]


async def payload(request, limit):
    if request.headers.get('content-type', '').split(';')[0].strip().lower() != 'application/json':
        raise HTTPException(415, 'JSON content type required')
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > limit:
            raise HTTPException(413, 'Department request exceeds limit')
    try:
        def invalid_constant(value):
            raise ValueError('Non-finite JSON number')
        def unique_fields(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError('Duplicate JSON field')
                result[key] = value
            return result
        value = json.loads(data, parse_constant=invalid_constant, object_pairs_hook=unique_fields)
        if not isinstance(value, dict):
            raise ValueError('Object required')
        return value
    except (ValueError, UnicodeError, RecursionError):
        raise HTTPException(422, 'Invalid department request') from None


async def invoke(name, method, *args):
    try:
        module = await run_in_threadpool(service, name)
        return await run_in_threadpool(getattr(module, method), *args)
    except HTTPException:
        raise
    except Exception as exc:
        # Domain errors deliberately expose bounded messages, never exception text.
        from department_knowledge import KnowledgeError
        from department_analysis import AnalysisError
        if isinstance(exc, (KnowledgeError, AnalysisError)):
            raise HTTPException(exc.status, exc.detail) from None
        raise HTTPException(503, 'Department module is unavailable; check local source configuration') from None


@router.get('/status')
def status():
    return {'version': '2.0.0', 'authentication': 'clinical_workbench_session',
            'knowledge': {'configured': configured('knowledge'), 'input_scope': 'public_literature_only'},
            'analysis': {'configured': configured('mingyirx'), 'persistence': 'reviewed_versioned_collection',
                         'full_workspace': bool(os.environ.get('DEPARTMENT_MINGYIRX_SITE')),
                         'review_required': True},
            'clinical_authority': 'existing_reviewed_workflow', 'automatic_prescribing': False}


def _binding_admin(request):
    from local_directory import local_peer
    user = getattr(request.state, 'user', None) or {}
    return (_windows_desktop and user.get('role') == 'admin'
            and request.url.hostname in ('localhost', '127.0.0.1') and local_peer(request))


@router.get('/knowledge/catalog')
async def knowledge_catalog(request: Request):
    catalog = await invoke('knowledge', 'catalog')
    allowed = _binding_admin(request)
    return {**catalog, 'can_manage_api_bindings': allowed, 'can_manage_kimi_binding': allowed}


def _binding_result(provider, action, demo):
    from kimi_binding import BindingError, binding_status, bind_current

    with _binding_lock:
        bound = binding_status(provider) == 'bound'
        window = _binding_windows.get(provider)
        exit_code = window.poll() if window is not None else None
        opened = window is not None and exit_code is None
        if action is None or opened or (action == 'bind' and bound):
            return {'bound': bound, 'window_open': opened, 'window_failed': exit_code not in (None, 0)}
        if action == 'replace' and not bound:
            raise HTTPException(409, 'Refresh the binding status before continuing')
        if action == 'bind' and not demo:
            try:
                bind_current(provider)
                return {'bound': True, 'window_open': False, 'window_failed': False}
            except BindingError as exc:
                if exc.code not in ('api_key_missing', 'invalid_key_format', 'api_authentication_failed',
                                    'api_model_unavailable', 'api_permission_denied'):
                    raise
        # The demo session is issued on the home page. Confirm reuse in the
        # native Windows dialog before allowing that session to save anything.
        script = pathlib.Path(__file__).resolve().parents[1] / 'scripts' / 'check_kimi.py'
        windowed = pathlib.Path(sys.executable).with_name('pythonw.exe')
        args = [str(windowed) if windowed.is_file() else sys.executable, '-B', str(script),
                '--bind-interactive', '--provider', provider]
        if demo and action == 'bind':
            args.append('--reuse-current')
        _binding_windows[provider] = subprocess.Popen(args, cwd=script.parent.parent, creationflags=subprocess.CREATE_NO_WINDOW,
                                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {'bound': bound, 'window_open': True, 'window_failed': False}


@router.api_route('/knowledge/kimi-binding', methods=['GET', 'POST'])
async def knowledge_kimi_binding(request: Request):
    return await knowledge_api_binding('kimi', request)


@router.api_route('/knowledge/api-binding/{provider}', methods=['GET', 'POST'])
async def knowledge_api_binding(provider: str, request: Request):
    from kimi_binding import BindingError

    origin = request.headers.get('origin')
    expected = 'http://' + request.headers.get('host', '')
    if (not _binding_admin(request) or request.url.query or request.url.scheme != 'http'
            or request.headers.get('sec-fetch-site', 'same-origin') != 'same-origin'
            or origin not in ((expected,) if request.method == 'POST' else (expected, None))):
        raise HTTPException(403, 'Local administrator session required')
    if provider not in ('kimi', 'deepseek'):
        raise HTTPException(404, 'Unknown API provider')
    if request.method == 'GET' and (request.headers.get('content-length', '0') != '0'
                                    or 'transfer-encoding' in request.headers):
        raise HTTPException(422, 'Empty request required')
    action = None
    if request.method == 'POST':
        data = await payload(request, 64)
        if set(data) != {'action'} or data['action'] not in ('bind', 'replace'):
            raise HTTPException(422, 'Invalid binding action')
        action = data['action']
    try:
        return await run_in_threadpool(_binding_result, provider, action, request.state.user.get('id') == 'demo')
    except (OSError, BindingError):
        raise HTTPException(503, 'Local API binding unavailable') from None


@router.get('/knowledge/library')
async def knowledge_library():
    return await invoke('knowledge', 'library')


@router.post('/knowledge/extract')
async def knowledge_extract(request: Request):
    return await invoke('knowledge', 'extract', await payload(request, 32768))


@router.post('/knowledge/ask')
async def knowledge_ask(request: Request):
    return await invoke('knowledge', 'ask', await payload(request, 8192))


@router.post('/knowledge/consult')
async def knowledge_consult(request: Request):
    return await invoke('knowledge', 'consult', await payload(request, 16384))


@router.post('/knowledge/collaborate')
async def knowledge_collaborate(request: Request):
    from department_assistant import owner
    return await invoke('knowledge', 'collaborate', await payload(request, 16384), owner(request))


@router.get('/knowledge/collaborations/{identity}')
async def knowledge_collaboration(identity: str, request: Request):
    from department_assistant import owner
    return await invoke('knowledge', 'collaboration', identity, owner(request))


@router.get('/knowledge/expert-history')
async def knowledge_expert_history(request: Request):
    from department_assistant import owner
    return await invoke('knowledge', 'collaboration_history', owner(request))


@router.get('/knowledge/expert-history/{identity}')
async def knowledge_expert_history_record(identity: str, request: Request):
    from department_assistant import owner
    return await invoke('knowledge', 'collaboration_history', owner(request), identity)


@router.post('/knowledge/collaborations/{identity}/cancel')
async def cancel_knowledge_collaboration(identity: str, request: Request):
    from department_assistant import owner
    if await payload(request, 1024) != {}:
        raise HTTPException(422, 'Empty object required')
    return await invoke('knowledge', 'cancel_collaboration', identity, owner(request))


@router.get('/knowledge/page/{chunk_id}')
async def knowledge_page(chunk_id: str):
    content, media_type = await invoke('knowledge', 'page', chunk_id)
    return Response(content, media_type=media_type)


@router.get('/knowledge/section/{chunk_id}')
async def knowledge_section(chunk_id: str):
    content, media_type = await invoke('knowledge', 'section', chunk_id)
    return Response(content, media_type=media_type)


@router.get('/analysis/example')
async def analysis_example():
    return await invoke('mingyirx', 'example')


@router.post('/analysis/recognize')
async def analysis_recognize(request: Request):
    return await invoke('mingyirx', 'recognize', await payload(request, 262144))


@router.post('/analysis/preview')
async def analysis_preview(request: Request):
    return await invoke('mingyirx', 'preview', await payload(request, 262144))


def full_workspace(request):
    """Keep saved collections under the authenticated account, never a client actor."""
    from department_rx_workspace import FullError, FullWorkspace
    user = getattr(request.state, 'user', None)
    if not user or not isinstance(user.get('id'), str):
        raise FullError(401, 'AUTHENTICATION_REQUIRED')
    root = source_root('mingyirx')
    site = os.environ.get('DEPARTMENT_MINGYIRX_SITE', '')
    states = os.environ.get('DEPARTMENT_MINGYIRX_STATE_ROOT', '')
    if root is None or not site or not states:
        raise FullError(503, 'WORKSPACE_NOT_CONFIGURED')
    identity = hashlib.sha256(user['id'].encode('utf-8')).hexdigest()
    key = (str(root.resolve()), str(pathlib.Path(site).resolve()),
           str(pathlib.Path(states).resolve()), identity)
    with _lock:
        if key not in _workspaces:
            _workspaces[key] = FullWorkspace(root, pathlib.Path(site), pathlib.Path(states) / identity)
        return _workspaces[key]


def full_failure(exc):
    from department_rx_workspace import FullError
    if isinstance(exc, FullError):
        return JSONResponse({'error': exc.detail}, status_code=exc.status)
    if isinstance(exc, HTTPException):
        code = {413: 'REQUEST_TOO_LARGE', 415: 'JSON_REQUIRED', 422: 'INVALID_JSON'}.get(exc.status_code, 'INVALID_REQUEST')
        return JSONResponse({'error': code}, status_code=exc.status_code)
    return JSONResponse({'error': 'WORKSPACE_UNAVAILABLE'}, status_code=503)


@router.get('/mingyirx/status')
async def full_status(request: Request):
    try:
        workspace = await run_in_threadpool(full_workspace, request)
        result = await run_in_threadpool(workspace.status)
        result['collection_scope'] = 'local_single_operator' if request.state.user['id'] == 'demo' else 'authenticated_account'
        return result
    except Exception as exc:
        return full_failure(exc)


@router.get('/mingyirx/api/state')
async def full_state(request: Request):
    try:
        workspace = await run_in_threadpool(full_workspace, request)
        return await run_in_threadpool(workspace.snapshot)
    except Exception as exc:
        return full_failure(exc)


@router.post('/mingyirx/api/{operation}')
async def full_operation(request: Request, operation: str):
    try:
        if operation not in {'recognize', 'preview', 'commit'}:
            return JSONResponse({'error': 'NOT_FOUND'}, status_code=404)
        workspace = await run_in_threadpool(full_workspace, request)
        if not workspace.valid_nonce(request.headers.get('x-mingyirx-nonce', '')):
            return JSONResponse({'error': 'NONCE_REQUIRED'}, status_code=403)
        body = await payload(request, 12 * 1024 * 1024)
        return await run_in_threadpool(getattr(workspace, operation), body)
    except Exception as exc:
        return full_failure(exc)


async def full_asset(request, name, revision=None):
    try:
        workspace = await run_in_threadpool(full_workspace, request)
        body, media_type, csp = await run_in_threadpool(workspace.asset, name, revision)
        return Response(body, media_type=media_type, headers={
            'Content-Security-Policy': csp, 'X-Frame-Options': 'SAMEORIGIN',
            'Referrer-Policy': 'no-referrer'})
    except Exception as exc:
        return full_failure(exc)


@router.get('/mingyirx/imported.html')
async def full_imported(request: Request):
    return await full_asset(request, 'imported.html', request.query_params.get('revision'))


@router.get('/mingyirx/site/{name}')
async def full_static(request: Request, name: str):
    return await full_asset(request, name)
