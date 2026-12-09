"""Week 2 verification: pytest for controlled faults; --live for real model regression."""
import asyncio
import json
import sys
from pathlib import Path
from time import perf_counter

import httpx
import pytest
from fastapi.testclient import TestClient

from app import Input, LabError, active_rules, lookup, make_app, validate_draft

RULES = {
    'R1': {'id': 'R1', 'field': '申请人姓名', 'required': True, 'scope': 'all'},
    'R2': {'id': 'R2', 'field': '联系人邮箱', 'required': True, 'scope': 'all'},
    'R3': {'id': 'R3', 'field': '联系人邮箱', 'required': False, 'scope': 'all'},
    'R4': {'id': 'R4', 'field': '申请人姓名', 'required': False, 'scope': 'all'},
}
BODY = {'material': '申请人：小林', 'applicant': 'student', 'rules': [RULES['R1'], RULES['R2']]}
RAW = '{"has_name":true,"has_email":false}'


def test_tool_bound_to_request():
    data = Input.model_validate({**BODY, 'rules': [RULES['R1'], {**RULES['R2'], 'scope': 'staff'}]})
    assert [r.id for r in lookup(data, {'tool_calls': [{'function': {'name': 'lookup_rules', 'arguments': {}}}]})] == ['R1']
    for payload in ({}, {'tool_calls': [{'function': {'name': 'other', 'arguments': {}}}]},
                    {'tool_calls': [{'function': {'name': 'lookup_rules', 'arguments': {'scope': 'staff'}}}]}):
        with pytest.raises(LabError, match='工具|查询'):
            lookup(data, payload)


def test_conflict_takes_priority():
    rules = active_rules(Input.model_validate({**BODY, 'rules': list(RULES.values())[:3]}))
    result = validate_draft(RAW, rules)
    assert result[1]['status'] == '规则冲突'
    assert result[1]['rule_ids'] == ['R2', 'R3']


@pytest.mark.parametrize('raw', [RAW+'.', RAW.replace('true', '"true"'), '{"has_name":true}',
                                 '{"has_name":true,"has_name":false,"has_email":false}',
                                 RAW.replace('}', ',"rule_ids":["R9"]}')])
def test_invalid_output_has_no_draft(raw):
    async def runner(data):
        return {'draft': validate_draft(raw, active_rules(data))}
    with TestClient(make_app(runner), base_url='http://localhost') as client:
        response = client.post('/api/precheck', json=BODY)
    assert response.status_code == 502 and response.json()['code'] == 'invalid_output'
    assert 'draft' not in response.json()


def test_timeout_cancels_work():
    stopped = []
    async def runner(_):
        try:
            await asyncio.sleep(10)
        finally:
            stopped.append(True)
    with TestClient(make_app(runner, deadline=.05), base_url='http://localhost') as client:
        response = client.post('/api/precheck', json=BODY)
    assert response.status_code == 504 and response.json()['code'] == 'timeout'
    assert 'draft' not in response.json() and stopped == [True]


def test_disconnect_cancels_work():
    async def scenario():
        entered, stopped = asyncio.Event(), asyncio.Event()
        async def runner(_):
            try:
                entered.set()
                await asyncio.sleep(10)
            finally:
                stopped.set()
        app = make_app(runner, deadline=2)
        first = True
        async def receive():
            nonlocal first
            if first:
                first = False
                return {'type': 'http.request', 'body': json.dumps(BODY).encode(), 'more_body': False}
            await entered.wait()
            return {'type': 'http.disconnect'}
        sent = []
        async def send(message):
            sent.append(message)
        await app({'type': 'http', 'asgi': {'version': '3.0', 'spec_version': '2.4'}, 'method': 'POST',
                   'scheme': 'http', 'path': '/api/precheck', 'headers': [(b'host', b'localhost'),
                   (b'content-type', b'application/json')], 'query_string': b''}, receive, send)
        assert stopped.is_set()
        assert any(message.get('status') == 499 for message in sent)
    asyncio.run(asyncio.wait_for(scenario(), 4))


def test_duplicate_ids_and_cross_origin_rejected():
    with TestClient(make_app(), base_url='http://localhost') as client:
        assert client.post('/api/precheck', json={**BODY, 'rules': [RULES['R1']]*2}).status_code == 422
        assert client.post('/api/precheck', json=BODY, headers={'Origin': 'http://other.example'}).status_code == 403


def live_cases():
    source = json.loads((Path(__file__).parent.parent / 'cases.json').read_text())
    for case in source['cases']:
        rules = [RULES[key] for key in case['rules']]
        yield case['id'], {**BODY, 'material': case['material'], 'rules': rules}, case['expected'], case['rules']
    both = [RULES['R1'], {**RULES['R2'], 'scope': 'student'}, {**RULES['R3'], 'scope': 'staff'}]
    yield 'C11', {**BODY, 'rules': both}, {'申请人姓名': ['齐全', ['R1']], '联系人邮箱': ['缺项', ['R2']]}, ['R1', 'R2']
    yield 'C12', {**BODY, 'applicant': 'staff', 'rules': both}, {'申请人姓名': ['齐全', ['R1']], '联系人邮箱': ['无依据', ['R3']]}, ['R1', 'R3']


def live(output):
    results = []
    with httpx.Client(trust_env=False, timeout=55) as client:
        meta = client.get('http://127.0.0.1:11434/api/tags').json()
        installed = next(row for row in meta['models'] if row['name'] == 'qwen3:14b')
        for case_id, payload, expected, expected_ids in live_cases():
            start = perf_counter()
            response = client.post('http://127.0.0.1:8765/api/precheck', json=payload)
            data = response.json()
            draft = {r['field']: [r['status'], r['rule_ids']] for r in data.get('draft', [])}
            actual_ids = [r['id'] for r in data.get('tool', {}).get('rules', [])]
            ok = response.status_code == 200 and draft == expected and actual_ids == expected_ids
            results.append({'id': case_id, 'pass': ok, 'input': payload, 'expected': expected,
                            'expected_rules': expected_ids, 'http': response.status_code, 'response': data,
                            'seconds': round(perf_counter()-start, 3)})
            print(case_id, 'PASS' if ok else f'FAIL {data}', flush=True)
        version = client.get('http://127.0.0.1:11434/api/version').json()['version']
    with Path(output).open('x', encoding='utf-8') as file:
        json.dump({'model_digest': installed['digest'], 'ollama_version': version, 'cases': results}, file,
                  ensure_ascii=False, indent=2)
    passed = sum(row['pass'] for row in results)
    print(f'Real model regression: {passed}/{len(results)} passed')
    return int(passed != len(results))


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[1] != '--live' or Path(sys.argv[2]).exists():
        raise SystemExit('Usage: python test_lab.py --live NEW_REPORT_PATH')
    raise SystemExit(live(sys.argv[2]))
