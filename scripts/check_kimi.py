"""Manage local provider bindings and run the public all-Kimi 3.1 workbench check."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import time

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'clinical'))
from kimi_binding import API_PROVIDERS, BindingError, MODEL, bind_current, binding_status, check_access


ROLES = ('tcm', 'evidence', 'pharmacy', 'synthesis')
API = '/api/department/knowledge'


CheckError = BindingError


def bind_interactive(reuse_current, provider='kimi'):
    """Open the local Windows dialog even when the caller has no console."""
    if os.name != 'nt':
        raise BindingError('native_dialog_unavailable')
    try:
        from kimi_binding_dialog import run_dialog
    except ImportError:
        raise BindingError('native_dialog_unavailable') from None
    return run_dialog(reuse_current, provider=provider)


def verify_result(result, index_sha):
    assignments = result['role_models']
    if (result['execution'] != 'all_kimi' or result['provider'] != 'kimi' or result['model'] != MODEL
            or result['index_sha256'] != index_sha or set(assignments) != set(ROLES)
            or any(assignments[r]['provider'] != 'kimi' or assignments[r]['model'] != MODEL for r in ROLES)):
        raise CheckError('unexpected_model_assignment')
    calls = result['model_calls']
    if len(calls) > 4 or len({call['role'] for call in calls}) != len(calls):
        raise CheckError('invalid_role_receipts')
    counts = {}
    for call in calls:
        role = call['role']
        if role not in ROLES or call['provider'] != 'kimi' or call['model'] != MODEL:
            raise CheckError('unexpected_model_assignment')
        if call.get('provider_error') == 'api_authentication_failed':
            raise CheckError('kimi_authentication_failed')
        if call.get('status') != 'completed' or call.get('attempted') is not True or call.get('reported_model') != MODEL:
            raise CheckError('incomplete_or_unverified_kimi_call')
        count = call['sent_passage_count']
        expected_scope = 'public_question_only' if role == 'tcm' else 'public_question_selected_passages_and_reports'
        if (call['sent_scope'] != expected_scope or type(count) is not int or not 0 <= count <= 3
                or (role in ('tcm', 'synthesis') and count)):
            raise CheckError('invalid_evidence_scope')
        counts[role] = count
    if result['status'] != 'completed' or set(counts) != set(ROLES) or any(
            result['roles'].get(r) not in ('completed', 'insufficient') for r in ROLES):
        raise CheckError('incomplete_role_run')
    if (counts['evidence'] != counts['pharmacy'] or counts['evidence'] != result['retrieval_budget']['included']
            or result['sent_scope'] != 'public_question_selected_passages_and_reports'):
        raise CheckError('invalid_evidence_scope')
    return {'status':'passed', 'provider':'kimi', 'model':MODEL, 'execution':'all_kimi',
            'verified_calls':len(counts), 'roles':{r:result['roles'][r] for r in ROLES},
            'selected_public_passages':counts['evidence']}


def check(port, *, transport=None, poll_interval=1, timeout_seconds=480):
    if type(port) is not int or not 1024 <= port <= 65535:
        raise CheckError('invalid_loopback_port')
    base = f'http://127.0.0.1:{port}'
    with httpx.Client(base_url=base, headers={'origin':base}, transport=transport,
                      trust_env=False, follow_redirects=False, timeout=30) as client:
        def request(method, path, **kwargs):
            response = client.request(method, path, **kwargs)
            if response.status_code in (401, 403):
                raise CheckError('workbench_authentication_or_access_failed')
            if not response.is_success:
                raise CheckError('workbench_request_failed')
            return response

        request('GET', '/')
        catalog = request('GET', API + '/catalog').json()
        index_sha = catalog['index_sha256']
        info = catalog['collaboration']
        providers = [p for p in catalog['consultation']['providers'] if p['provider'] == 'kimi']
        if (not re.fullmatch('[a-f0-9]{64}', index_sha) or info['enabled'] is not True
                or 'all_kimi' not in info['modes'] or 'kimi' not in info['providers']
                or len(providers) != 1 or providers[0]['configured'] is not True
                or providers[0]['enabled'] is not True or providers[0]['model'] != MODEL):
            raise CheckError('all_kimi_31_not_configured')
        body = {'kind':'formula', 'subject':'Four Gentlemen Decoction',
                'question':'Summarize the selected public evidence and distinguish component mentions from formula outcomes.',
                'provider':'kimi', 'expert_mode':'all_kimi', 'public_topic_confirmed':True,
                'public_evidence_confirmed':True, 'disease':'all', 'source_id':'all', 'index_sha256':index_sha}
        job = request('POST', API + '/collaborate', json=body).json()
        if not re.fullmatch('[a-f0-9]{32}', job.get('job_id', '')):
            raise CheckError('kimi_authentication_failed' if job.get('error') == 'api_authentication_failed'
                             else 'job_rejected')
        path = API + '/collaborations/' + job['job_id']
        deadline = time.monotonic() + timeout_seconds
        while job['status'] in ('queued', 'running', 'cancel_requested'):
            if time.monotonic() >= deadline:
                request('POST', path + '/cancel', json={})
                raise CheckError('job_timeout')
            time.sleep(poll_interval)
            job = request('GET', path).json()
        return verify_result(job['result'], index_sha)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--port', type=int, help='Loopback workbench port for the all-Kimi inference check')
    mode.add_argument('--check-access', nargs='?', const='', metavar='MODEL',
                      help='Check model visibility for the selected provider without inference')
    mode.add_argument('--binding-status', action='store_true', help='Report only bound or unbound')
    mode.add_argument('--bind-current', action='store_true', help='Validate and bind the process credential once')
    mode.add_argument('--bind-interactive', action='store_true', help='Bind or replace access in a local Windows dialog')
    parser.add_argument('--reuse-current', action='store_true', help='Offer to reuse the current process configuration')
    parser.add_argument('--provider', choices=tuple(API_PROVIDERS), default='kimi', help='Provider for access and binding')
    args = parser.parse_args()
    if args.reuse_current and not args.bind_interactive:
        parser.error('--reuse-current requires --bind-interactive')
    if args.port is not None and args.provider != 'kimi':
        parser.error('--port runs the Kimi-only inference check')
    try:
        if args.binding_status:
            result = {'status': binding_status(args.provider)}
        elif args.bind_current:
            result = bind_current(args.provider)
        elif args.bind_interactive:
            result = bind_interactive(args.reuse_current, args.provider)
        elif args.check_access is not None:
            result = check_access(args.check_access or None, provider=args.provider)
        else:
            result = check(args.port)
        print(json.dumps(result))
        return 0
    except CheckError as exc:
        reason = exc.code
    except (KeyboardInterrupt, EOFError):
        reason = 'binding_cancelled'
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        reason = 'api_request_failed' if args.check_access is not None else 'workbench_unreachable_or_invalid_response'
    print(json.dumps({'status':'failed', 'reason':reason}))
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
