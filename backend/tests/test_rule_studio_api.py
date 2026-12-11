"""HTTP contract for the rule studio: status codes, payload shape, no state leaks."""

import copy
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routes.rule_studio import make_router
from app.rule_studio import draft_digest
from app.rule_studio_service import RuleStudioService
from app.store.rule_studio import RuleStudioRepository

ROOT = Path(__file__).resolve().parents[2]
CASES = json.loads((ROOT / "examples" / "rule-contract" / "cases.json").read_text(encoding="utf-8"))


def outcome(draft, ok=True, error=None):
    return {"ok": ok, "draft": draft, "contract": {"contract_valid": ok}, "raw": "{}",
            "error": error, "model": "test", "prompt_version": "rules-v1", "elapsed_ms": 2}


@pytest.fixture()
def client(tmp_path):
    changed = copy.deepcopy(CASES[0]["draft"])
    changed["rules"][2]["requirement"] = "required"
    changed["coverage"].append({"paragraph_id": "P5", "kind": "background",
                                "target_ids": [], "reason": "新增要求，未进入必填性规则"})
    responses = [outcome(CASES[0]["draft"]), outcome(changed)] + [outcome(CASES[0]["draft"]) for _ in range(3)]

    async def extractor(source):
        return responses.pop(0) if responses else outcome(CASES[0]["draft"])

    async def presence(material):
        return {"has_name": "申请人" in material, "has_email": "a@b.c" in material}

    service = RuleStudioService(RuleStudioRepository(tmp_path / "rs.db"),
                                extractor=extractor, presence_reader=presence)
    app = FastAPI()
    app.include_router(make_router(lambda: service))
    with TestClient(app) as test_client:
        test_client.service = service
        yield test_client


def create(client):
    response = client.post("/api/rule-studio/sessions", json={"source": CASES[0]["source"]})
    assert response.status_code == 201, response.text
    return response.json()


def test_create_read_and_unknown(client):
    session = create(client)
    assert session["latest_revision"] == 1
    assert session["latest_draft_sha"] == draft_digest(CASES[0]["draft"])
    assert session["revisions"][0]["extraction"]["prompt_version"] == "rules-v1"
    assert client.get("/api/rule-studio/sessions").json()["sessions"][0]["id"] == session["id"]
    missing = client.get("/api/rule-studio/sessions/nope")
    assert missing.status_code == 404
    assert missing.json()["message"] == "没有找到这次规则任务"
    assert missing.headers["cache-control"] == "no-store"


def test_revision_confirm_execute_flow(client):
    session = create(client)
    draft = copy.deepcopy(CASES[0]["draft"])
    draft["rules"][2]["requirement"] = "required"
    response = client.post(f"/api/rule-studio/sessions/{session['id']}/revisions",
                           json={"base_revision": 1, "draft": draft, "note": "工作人员也必填"})
    assert response.status_code == 201, response.text
    assert response.json()["latest_revision"] == 2

    stale = client.post(f"/api/rule-studio/sessions/{session['id']}/revisions",
                        json={"base_revision": 1, "draft": CASES[0]["draft"]})
    assert stale.status_code == 409 and stale.json()["code"] == "stale_revision"

    sha = client.get(f"/api/rule-studio/sessions/{session['id']}").json()["latest_draft_sha"]
    wrong = client.post(f"/api/rule-studio/sessions/{session['id']}/confirm",
                        json={"revision": 2, "draft_sha": "0" * 64})
    assert wrong.status_code == 409 and wrong.json()["code"] == "digest_mismatch"
    confirmed = client.post(f"/api/rule-studio/sessions/{session['id']}/confirm",
                            json={"revision": 2, "draft_sha": sha})
    assert confirmed.status_code == 200
    assert confirmed.json()["confirmed_version"] == 1
    again = client.post(f"/api/rule-studio/sessions/{session['id']}/confirm",
                        json={"revision": 2, "draft_sha": sha})
    assert again.json()["versions"][-1]["version"] == 1

    run = client.post(f"/api/rule-studio/sessions/{session['id']}/execute",
                      json={"version": 1, "material": "申请人：小林", "applicant": "student"})
    assert run.status_code == 200, run.text
    body = run.json()
    assert body["result"]["overall"] in {"缺项", "通过"}
    assert body["presence"]["has_name"] is True
    stored = client.get(f"/api/rule-studio/sessions/{session['id']}").json()
    assert stored["executions"][0]["version"] == 1


def test_validation_errors_are_structured(client):
    session = create(client)
    broken = copy.deepcopy(CASES[0]["draft"])
    broken["rules"][0]["evidence"] = ["P99"]
    response = client.post(f"/api/rule-studio/sessions/{session['id']}/revisions",
                           json={"base_revision": 1, "draft": broken})
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_draft"
    assert response.json()["detail"]["path"] == "draft.rules[0].evidence"

    extra = client.post(f"/api/rule-studio/sessions/{session['id']}/revisions",
                        json={"base_revision": 1, "draft": CASES[0]["draft"], "confirmed": True})
    assert extra.status_code == 422

    long_source = client.post("/api/rule-studio/sessions", json={"source": "字" * 4001})
    assert long_source.status_code == 422

    bad_applicant = client.post(f"/api/rule-studio/sessions/{session['id']}/execute",
                                json={"version": 1, "material": "申请人：小林", "applicant": "guest"})
    assert bad_applicant.status_code in {409, 422}


def test_source_change_requires_new_confirmation(client):
    session = create(client)
    sha = session["latest_draft_sha"]
    client.post(f"/api/rule-studio/sessions/{session['id']}/confirm",
                json={"revision": 1, "draft_sha": sha})
    same = client.post(f"/api/rule-studio/sessions/{session['id']}/source",
                       json={"source": CASES[0]["source"]})
    assert same.status_code == 409 and same.json()["code"] == "unchanged"
    changed = client.post(f"/api/rule-studio/sessions/{session['id']}/source",
                          json={"source": CASES[0]["source"] + "\n所有报名人必须填写联系人邮箱。"})
    assert changed.status_code == 200, changed.text
    body = changed.json()
    assert body["latest_revision"] == 2
    assert body["needs_confirmation"] is True
    assert body["versions"][0]["version"] == 1
    assert body["diff"]["rules_changed"] == ["R3"]


def test_extraction_failure_is_visible_and_not_confirmable(tmp_path):
    async def extractor(source):
        return outcome(None, ok=False, error="invalid_json")

    service = RuleStudioService(RuleStudioRepository(tmp_path / "rs.db"), extractor=extractor)
    app = FastAPI()
    app.include_router(make_router(lambda: service))
    with TestClient(app) as test_client:
        session = test_client.post("/api/rule-studio/sessions", json={"source": "申请人姓名必填。"}).json()
        assert session["status"] == "failed"
        assert session["revisions"][0]["ok"] is False
        refused = test_client.post(f"/api/rule-studio/sessions/{session['id']}/confirm",
                                   json={"revision": 1, "draft_sha": "0" * 64})
        assert refused.status_code == 409
        assert refused.json()["code"] == "invalid_draft"
