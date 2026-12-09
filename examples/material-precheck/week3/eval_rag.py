"""Week 3 development regression. Never load the frozen holdout here."""
import argparse
import hashlib
import json
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

HERE = Path(__file__).resolve().parent
FIELDS = ('申请人姓名', '联系人邮箱')
PRESENCE = ('has_name', 'has_email')


def run(base, output):
    samples = (HERE / 'dev.json').read_bytes()
    cases = json.loads(samples)
    assert len(cases) == 18 and len({case['id'] for case in cases}) == 18
    http = build_opener(ProxyHandler({}))
    results = []
    with output.open('x', encoding='utf-8') as file:
        for case in cases:
            request = Request(base + '/api/precheck', json.dumps({**case['input'], 'rules': []}).encode(),
                              {'Content-Type': 'application/json'})
            with http.open(request, timeout=50) as response:
                result = json.load(response)
            retrieval = result['retrieval']
            expected = case['expected']
            actual = {row['field']: [row['status'], row['rule_ids']] for row in result['draft']}
            evidence = sorted(row['id'] for row in retrieval['evidence'])
            wanted = sorted(key for _, keys in expected.values() for key in keys)
            presence = json.loads(result['model_output'])
            embedding_ok = evidence == wanted and not retrieval['incomplete_fields']
            extract_ok = [presence[k] for k in PRESENCE] == case['presence']
            record = {'id': case['id'], 'expected': expected, 'actual': actual, 'retrieval': retrieval,
                      'raw_extraction': result['model_output'], 'expected_presence': case['presence'],
                      'retrieval_pass': embedding_ok, 'extraction_pass': extract_ok, 'draft_pass': actual == expected}
            results.append(record)
            print(case['id'], *(record[k] for k in ('retrieval_pass', 'extraction_pass', 'draft_pass')), flush=True)
        counts = {k: sum(row[k] for row in results) for k in ('retrieval_pass', 'extraction_pass', 'draft_pass')}
        json.dump({'dev_sha256': hashlib.sha256(samples).hexdigest(), 'counts': counts, 'cases': results},
                  file, ensure_ascii=False, indent=2)
    print(counts)
    return int(not all(value == len(cases) for value in counts.values()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', choices=['http://127.0.0.1:8000'], default='http://127.0.0.1:8000')
    parser.add_argument('--output', type=Path, required=True)
    options = parser.parse_args()
    raise SystemExit(run(options.base, options.output))
