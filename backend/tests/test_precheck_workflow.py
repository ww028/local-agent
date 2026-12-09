import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.precheck_workflow import Workflow, make_workflow_router

BODY = {'material': '申请人：小林\n联系人邮箱：', 'event': 'community', 'applicant': 'student'}
BASE = '/api/precheck/workflows'


def client(flow):
    app = FastAPI()
    app.include_router(make_workflow_router(flow))
    return TestClient(app)


async def fixed_extract(_):
    return {'has_name': True, 'has_email': False}


def attempts(state):
    return [state['steps'][key]['attempts'] for key in ('extract', 'lookup', 'validate', 'draft')]


def test_resume_after_timeout_and_reopen(tmp_path):
    db = tmp_path / 'flow.db'
    with client(Workflow(db, extractor=fixed_extract)) as c:
        new = c.post(BASE, json={**BODY, 'simulate_lookup_timeout': True})
        assert new.status_code == 201
        key = new.json()['id']
        failed = c.post(f'{BASE}/{key}/run').json()
        assert failed['status'] == 'failed' and failed['draft'] is None
        assert failed['steps']['lookup']['error'] == 'timeout' and attempts(failed) == [1, 1, 0, 0]

    async def must_not_extract(_):
        pytest.fail('checkpointed extraction should not run again')

    with client(Workflow(db, extractor=must_not_extract)) as c:
        assert c.get(f'{BASE}/{key}').json() == failed
        done = c.post(f'{BASE}/{key}/run').json()
        assert done['status'] == 'draft_ready' and attempts(done) == [1, 2, 1, 1]
        assert done['steps']['extract'] == failed['steps']['extract']
        assert done['draft']['items'][1] == {'field': '联系人邮箱', 'status': '规则冲突', 'rule_ids': ['R202', 'R203']}
        assert c.post(f'{BASE}/{key}/run').json() == done


def test_recover_interrupted_lookup(tmp_path):
    db = tmp_path / 'flow.db'
    flow = Workflow(db, extractor=fixed_extract)
    state = flow.create({**BODY, 'simulate_lookup_timeout': False})
    state['steps']['extract'].update(status='succeeded', attempts=1, output=asyncio.run(fixed_extract(None)))
    state['steps']['lookup'].update(status='running', attempts=1)
    state['status'] = 'running'
    flow.save(state)
    with client(Workflow(db, extractor=fixed_extract)) as c:
        path = f'{BASE}/{state["id"]}'
        assert c.get(path).json()['steps']['lookup']['error'] == 'interrupted'
        assert attempts(c.post(path + '/run').json()) == [1, 2, 1, 1]


def test_invalid_extraction_does_not_advance(tmp_path):
    async def bad(_):
        return {'has_name': 'true', 'has_email': False}

    with client(Workflow(tmp_path / 'flow.db', extractor=bad)) as c:
        key = c.post(BASE, json=BODY).json()['id']
        state = c.post(f'{BASE}/{key}/run').json()
        assert state['status'] == 'failed' and state['draft'] is None
        assert attempts(state) == [1, 0, 0, 0]
        assert state['steps']['extract']['error'] == 'step_failed'
        assert c.post(BASE, json={**BODY, 'material': '   '}).status_code == 422
        assert c.post(BASE, json={**BODY, 'event': 'unknown'}).status_code == 422


@pytest.mark.asyncio
async def test_concurrent_run_of_same_id_does_not_repeat(tmp_path):
    entered, release = asyncio.Event(), asyncio.Event()

    async def wait(_):
        entered.set()
        await release.wait()
        return {'has_name': True, 'has_email': False}

    flow = Workflow(tmp_path / 'flow.db', extractor=wait)
    key = flow.create({**BODY, 'simulate_lookup_timeout': False})['id']
    running = asyncio.create_task(flow.run(key))
    try:
        await asyncio.wait_for(entered.wait(), 2)
        duplicate = await flow.run(key)
        assert duplicate['status'] == 'running' and attempts(duplicate) == [1, 0, 0, 0]
    finally:
        release.set()
        done = await running
    assert attempts(done) == [1, 1, 1, 1]
