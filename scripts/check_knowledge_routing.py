"""Check public knowledge questions on a loopback workbench without model calls."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import httpx


DEFAULT_CASES = Path(__file__).resolve().parents[1] / 'knowledge/data/department_qa_routing_cases.json'
ASK = '/api/department/knowledge/ask'


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def load_cases(raw):
    suite = json.loads(raw)
    if not isinstance(suite, dict):
        raise ValueError('expected a suite object')
    profiles, cases = suite.get('expectations'), suite.get('cases')
    if not isinstance(profiles, dict) or not isinstance(cases, list) or not cases or 'unmatched' in profiles:
        raise ValueError('invalid expectations or cases')
    for profile in profiles.values():
        anchors = profile.get('answer_contains') if isinstance(profile, dict) else None
        sources = profile.get('sources') if isinstance(profile, dict) else None
        if not isinstance(anchors, list) or not anchors or not all(map(nonempty, anchors)):
            raise ValueError('expected nonempty answer anchors')
        if not isinstance(sources, list) or not sources or not all(
            isinstance(s, dict) and nonempty(s.get('url')) and nonempty(s.get('section_contains')) for s in sources
        ):
            raise ValueError('expected publication and section pairs')
    ids = set()
    for case in cases:
        if not isinstance(case, dict) or not all(nonempty(case.get(key)) for key in ('id', 'question', 'expect')):
            raise ValueError('invalid case')
        if case['id'] in ids or len(case['question']) > 1000:
            raise ValueError('duplicate case ID or question too long')
        if case['expect'] != 'unmatched' and case['expect'] not in profiles:
            raise ValueError('unknown expectation')
        ids.add(case['id'])
    return profiles, cases


def evaluate_reply(reply, expected):
    """Return discrepancies without including any response text in the receipt."""
    if not isinstance(reply, dict) or not {'status', 'origin', 'model', 'answer', 'sources'} <= reply.keys():
        return ['incomplete_response']
    if expected is None:
        correct_miss = (reply['status'] == 'public_question_required' and reply.get('reason') == 'public_topic_required'
                        and reply['origin'] is None
                        and reply['model'] is None and reply['answer'] == '' and reply['sources'] == [])
        return [] if correct_miss else ['not_a_permission_gated_miss']
    errors = []
    if (reply['status'], reply['origin'], reply['model']) != ('answered', 'knowledge_base', None):
        errors.append('not_a_local_answer')
    if not nonempty(reply['answer']):
        errors.append('missing_answer')
    else:
        for i, anchor in enumerate(expected['answer_contains'], 1):
            if anchor not in reply['answer']:
                errors.append(f'missing_answer_anchor_{i}')
    sources = reply['sources']
    if not isinstance(sources, list) or not all(
        isinstance(s, dict) and nonempty(s.get('source_url')) and nonempty(s.get('section')) for s in sources
    ):
        return errors + ['invalid_sources']
    # Match pairs on the same citation, with one distinct card per expected section.
    matched = set()
    for i, reference in enumerate(expected['sources'], 1):
        candidates = [n for n, source in enumerate(sources)
                      if source['source_url'] == reference['url'] and reference['section_contains'] in source['section']]
        if len(candidates) != 1 or candidates[0] in matched:
            errors.append(f'missing_or_ambiguous_source_{i}')
        else:
            matched.add(candidates[0])
    if len(matched) != len(sources):
        errors.append('unexpected_sources')
    return errors


def run(port, case_file):
    receipt = {'port': port, 'passed': False, 'errors': [], 'cases': []}
    try:
        raw = case_file.read_bytes()
        receipt['suite_sha256'] = hashlib.sha256(raw).hexdigest()
        profiles, cases = load_cases(raw)
    except (OSError, ValueError):
        receipt['errors'].append('invalid_case_file')
        return receipt
    receipt['planned'] = len(cases)
    base = f'http://127.0.0.1:{port}'
    with httpx.Client(base_url=base, trust_env=False, follow_redirects=False, timeout=15,
                      headers={'Origin': base}) as client:
        try:
            client.get('/').raise_for_status()
        except httpx.HTTPStatusError as exc:
            receipt['errors'].append(f'workbench_http_{exc.response.status_code}')
            return receipt
        except httpx.RequestError:
            receipt['errors'].append('workbench_unreachable')
            return receipt
        for case in cases:
            row = {'id': case['id'], 'expect': case['expect']}
            try:
                response = client.post(ASK, json={'question': case['question'], 'public_question': False})
                row['http'] = response.status_code
                response.raise_for_status()
                errors = evaluate_reply(response.json(), profiles.get(case['expect']))
            except httpx.HTTPStatusError:
                errors = [f"http_{row['http']}"]
            except httpx.RequestError:
                errors = ['request_failed']
            except ValueError:
                errors = ['invalid_json']
            receipt['cases'].append({**row, 'passed': not errors, 'errors': errors})
    receipt['passed'] = len(receipt['cases']) == receipt['planned'] and all(case['passed'] for case in receipt['cases'])
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--cases', type=Path, default=DEFAULT_CASES, help='Public routing cases (JSON)')
    parser.add_argument('--output', type=Path, required=True, help='New receipt file')
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('port must be between 1 and 65535')
    try:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x', encoding='utf-8') as target:
            result = run(args.port, args.cases)
            json.dump(result, target, indent=2)
            target.write('\n')
    except FileExistsError:
        parser.exit(2, 'Receipt already exists. Choose a new output path.\n')
    except OSError:
        parser.exit(2, 'Could not write the receipt.\n')
    print(json.dumps({'passed': result['passed'], 'checked': len(result['cases']),
                      'failed': sum(not case['passed'] for case in result['cases']), 'errors': result['errors']}))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
