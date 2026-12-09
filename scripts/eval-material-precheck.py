#!/usr/bin/env python3
"""Week-one material precheck baseline. No external services or dependencies."""

import argparse
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / 'examples/material-precheck/cases.json'
BASE = 'http://127.0.0.1:11434'
FIELDS = ('申请人姓名', '联系人邮箱')
STATES = ('齐全', '缺项', '无依据', '规则冲突')
OPTIONS = {'temperature': 0, 'seed': 42, 'num_ctx': 4096, 'num_predict': 512}
PROMPT = '''你是活动报名材料预审助手。仅依据给定规则检查输入中的两项，不得用常识补规则。
字段恰好为“申请人姓名”“联系人邮箱”，材料中的空值视为未填。
同一字段的适用规则一条要求必填、另一条明确可选：规则冲突，返回双方规则编号。
没有该字段的规则：无依据，规则编号为空数组，即使原材料填写了该字段。
有明确必填规则且没有冲突：有值为齐全，无值为缺项，返回对应规则编号。
仅返回 JSON，不要 Markdown 或解释。结构：{"items":[{"field":"字段名","status":"齐全/缺项/无依据/规则冲突中的一个","rule_ids":["规则编号"]}]}。
两个字段分别输出一次；不得引用没有给出的编号。'''


def request(path, payload=None, timeout=120):
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode()
    req = Request(BASE + path, data=data, headers={'Content-Type': 'application/json'})
    with build_opener(ProxyHandler({})).open(req, timeout=timeout) as response:
        return json.load(response)


def unique_keys(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('duplicate JSON key')
    return obj


def evaluate(raw, allowed, expected):
    try:
        output = json.loads(raw, object_pairs_hook=unique_keys)
        if type(output) is not dict or set(output) != {'items'}:
            raise ValueError('expected only items at root')
        rows = output['items']
        if type(rows) is not list or len(rows) != len(FIELDS):
            raise ValueError('expected one row per field')
        actual = {}
        for row in rows:
            if type(row) is not dict or set(row) != {'field', 'status', 'rule_ids'}:
                raise ValueError('unexpected or missing item keys')
            field, status, ids = row['field'], row['status'], row['rule_ids']
            if field not in FIELDS or field in actual or status not in STATES:
                raise ValueError('invalid or duplicate field, or invalid status')
            if type(ids) is not list or any(type(x) is not str for x in ids):
                raise ValueError('rule_ids must be a string array')
            actual[field] = [status, ids]
    except (TypeError, ValueError) as exc:
        return {'actual': None, 'issues': [{'type': 'format', 'detail': str(exc)}]}
    issues = []
    for field in FIELDS:
        status, ids = actual[field]
        want_status, want_ids = expected[field]
        if status != want_status:
            issues.append({'type': 'status', 'field': field})
        if set(ids) - allowed:
            issues.append({'type': 'unknown_citation', 'field': field})
        if sorted(ids) != sorted(want_ids):
            issues.append({'type': 'citation', 'field': field})
    return {'actual': actual, 'issues': issues}


def self_test():
    expected = {FIELDS[0]: ['齐全', ['R1']], FIELDS[1]: ['无依据', []]}
    def raw(status='无依据', ids=()):
        return json.dumps({'items': [{'field': FIELDS[0], 'status': '齐全', 'rule_ids': ['R1']},
                                     {'field': FIELDS[1], 'status': status, 'rule_ids': list(ids)}]})
    assert not evaluate(raw(), {'R1'}, expected)['issues']
    assert [x['type'] for x in evaluate(raw('缺项', ('R99',)), {'R1'}, expected)['issues']] == ['status', 'unknown_citation', 'citation']
    assert evaluate('{"items":[],"items":[]}', {'R1'}, expected)['issues'][0]['type'] == 'format'
    assert evaluate('not JSON', {'R1'}, expected)['issues'][0]['type'] == 'format'
    assert evaluate(raw(ids=('R1', 'R1')), {'R1'}, expected)['issues'][0]['type'] == 'citation'
    print('Scorer self-test: 5 checks passed')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', default='qwen3:14b')
    parser.add_argument('--case', action='append', help='Run only specified case IDs; repeat flag for more')
    parser.add_argument('--output', type=Path, help='New JSON report path; must not already exist')
    parser.add_argument('--self-test', action='store_true')
    parser.add_argument('--json-format', action='store_true', help='Ask Ollama to constrain generation to JSON')
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    if args.output is None or args.output.exists():
        parser.error('--output must name a new file')
    case_bytes = CASES.read_bytes()
    suite = json.loads(case_bytes)
    cases = suite['cases']
    if args.case:
        by_id = {case['id']: case for case in cases}
        if set(args.case) - by_id.keys():
            parser.error('unknown case ID')
        cases = [by_id[key] for key in args.case]
    try:
        models = request('/api/tags', timeout=5)['models']
        installed = next((m for m in models if m['name'] == args.model), None)
        if installed is None:
            parser.error('model not installed locally; this script never downloads models')
        version = request('/api/version', timeout=5)['version']
    except (URLError, TimeoutError, ValueError, KeyError) as exc:
        parser.exit(2, f'Ollama preflight failed: {exc}\n')
    report = {'started_utc': datetime.now(timezone.utc).isoformat(), 'model': args.model,
              'model_digest': installed['digest'], 'ollama_version': version,
              'cases_sha256': hashlib.sha256(case_bytes).hexdigest(),
              'prompt': PROMPT, 'options': OPTIONS, 'stream': False, 'think': False, 'cases': []}
    if args.json_format:
        report['format'] = 'json'
    for case in cases:
        rules = {key: suite['rules'][key] for key in case['rules']}
        start = perf_counter()
        row = {'id': case['id'], 'group': case['group'], 'material': case['material'],
               'rules': rules, 'expected': case['expected'], 'raw_response': None}
        try:
            payload = {'model': args.model, 'stream': False, 'think': False,
                       'options': OPTIONS, 'messages': [{'role': 'system', 'content': PROMPT},
                       {'role': 'user', 'content': json.dumps({'材料': case['material'], '规则': rules}, ensure_ascii=False)}]}
            if args.json_format:
                payload['format'] = 'json'
            result = request('/api/chat', payload)
            row['raw_response'] = result
            if result.get('done') is not True or result.get('done_reason') == 'length':
                row['issues'] = [{'type': 'incomplete', 'detail': result.get('done_reason')}]
            else:
                row.update(evaluate(result['message']['content'], set(rules), case['expected']))
        except (URLError, TimeoutError, ValueError, KeyError, TypeError) as exc:
            row['issues'] = [{'type': 'execution', 'detail': str(exc)}]
        row['elapsed_seconds'] = round(perf_counter() - start, 3)
        report['cases'].append(row)
        print(f"{row['id']} {row['group']}: {'PASS' if not row['issues'] else row['issues']} ({row['elapsed_seconds']:.2f}s)", flush=True)
    counts = Counter(issue['type'] for row in report['cases'] for issue in row['issues'])
    report['summary'] = {'total': len(cases), 'passed': sum(not row['issues'] for row in report['cases']),
                         'issue_counts': dict(counts)}
    with args.output.open('x', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write('\n')
    print(json.dumps(report['summary'], ensure_ascii=False), flush=True)
    return int(bool(counts))


if __name__ == '__main__':
    raise SystemExit(main())
