"""Aim 2 rule studio: extraction boundary, execution semantics, versions, recovery."""

import asyncio
import copy
from pathlib import Path

import httpx
import pytest

from app.rule_contract import load_json
from app.rule_studio import (
    compile_draft,
    diff_drafts,
    draft_digest,
    evaluate,
    extract_draft,
    normalize_coverage,
    semantic_score,
)
from app.rule_studio_service import RuleStudioError, RuleStudioService
from app.store.rule_studio import RuleStudioRepository

ROOT = Path(__file__).resolve().parents[2]
CASES = load_json((ROOT / "examples" / "rule-contract" / "cases.json").read_bytes())


def case(index):
    return copy.deepcopy(CASES[index])


def outcome(draft=None, ok=True, error=None, raw="{}"):
    return {"ok": ok, "draft": draft, "contract": {"contract_valid": True} if ok else None,
            "raw": raw, "error": error, "model": "test", "prompt_version": "rules-v1",
            "elapsed_ms": 1}


def make_service(tmp_path, outcomes):
    queue = list(outcomes)

    async def extractor(source):
        value = queue.pop(0)
        if isinstance(value, Exception):
            raise value
        return value

    async def presence(material):
        if "PRESENCE_FAIL" in material:
            raise RuntimeError("model down")
        return {"has_name": "申请人" in material, "has_email": "a@b.c" in material}

    repo = RuleStudioRepository(tmp_path / "rule-studio.db")
    return RuleStudioService(repo, extractor=extractor, presence_reader=presence)


def test_extraction_parses_fenced_json_and_validates():
    draft = case(0)["draft"]
    body = {"done": True, "message": {"content": "```json\n" + __import__("json").dumps(draft, ensure_ascii=False) + "\n```"}}
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=body))
    result = asyncio.run(extract_draft(case(0)["source"], client=httpx.AsyncClient(transport=transport)))
    assert result["ok"] is True
    assert result["contract"]["contract_valid"] is True
    assert result["contract"]["semantic_review"] == "not_performed"


def test_extraction_keeps_failure_without_repair():
    body = {"done": True, "message": {"content": "这不是 JSON"}}
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=body))
    result = asyncio.run(extract_draft("申请人姓名必填。", client=httpx.AsyncClient(transport=transport)))
    assert result["ok"] is False
    assert result["error"] == "invalid_json"
    assert result["raw"] == "这不是 JSON"


def test_extraction_contract_failure_is_reported_not_fixed():
    draft = case(0)["draft"]
    draft["rules"][0]["evidence"] = ["P99"]
    body = {"done": True, "message": {"content": __import__("json").dumps(draft, ensure_ascii=False)}}
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=body))
    result = asyncio.run(extract_draft(case(0)["source"], client=httpx.AsyncClient(transport=transport)))
    assert result["ok"] is False
    assert result["error"] == "unknown_paragraph"


def test_truncated_output_is_failure():
    body = {"done": True, "done_reason": "length", "message": {"content": "{"}}
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=body))
    result = asyncio.run(extract_draft("申请人姓名必填。", client=httpx.AsyncClient(transport=transport)))
    assert result["ok"] is False
    assert result["error"] == "truncated"
    assert result["raw"] == "{"


def test_normalize_coverage_rebuilds_bookkeeping_only():
    draft = {
        "rules": [
            {"id": "R1", "field": "申请人姓名", "scope": "all", "requirement": "required", "exception_of": None, "evidence": ["P1"]},
            {"id": "R2", "field": "联系人邮箱", "scope": "all", "requirement": "required", "exception_of": None, "evidence": ["P2"]},
        ],
        "issues": [{"id": "Q1", "kind": "ambiguity", "question": "条件不清", "evidence": ["P2"], "related_rules": ["R2"]}],
        "coverage": [
            {"paragraph_id": "P1", "kind": "rule", "target_ids": ["R1", "R2"], "reason": ""},
            {"paragraph_id": "P2", "kind": "rule", "target_ids": ["R1", "R2"], "reason": ""},
        ],
    }
    source = "所有报名人必须填写申请人姓名。\n联系人邮箱必填。\n这是背景说明。"
    fixed, changed, ops = normalize_coverage(source, draft)
    assert changed is True and ops
    assert fixed["rules"] == draft["rules"] and fixed["issues"] == draft["issues"]
    assert fixed["coverage"][0] == {"paragraph_id": "P1", "kind": "rule", "target_ids": ["R1"], "reason": ""}
    assert fixed["coverage"][1] == {"paragraph_id": "P2", "kind": "mixed", "target_ids": ["R2", "Q1"], "reason": ""}
    assert fixed["coverage"][2]["kind"] == "background" and fixed["coverage"][2]["target_ids"] == []


def test_normalize_keeps_explicit_background_reason_and_is_idempotent():
    draft = case(0)["draft"]
    fixed, changed, ops = normalize_coverage(case(0)["source"], draft)
    assert changed is False and ops == []
    assert fixed["coverage"] == draft["coverage"]
    again, changed_again, _ = normalize_coverage(case(0)["source"], fixed)
    assert changed_again is False and again == fixed


def test_extraction_reports_normalization_without_semantic_change():
    draft = {
        "rules": [
            {"id": "R1", "field": "申请人姓名", "scope": "all", "requirement": "required", "exception_of": None, "evidence": ["P1"]},
            {"id": "R2", "field": "联系人邮箱", "scope": "all", "requirement": "optional", "exception_of": None, "evidence": ["P2"]},
        ],
        "issues": [],
        "coverage": [
            {"paragraph_id": "P1", "kind": "rule", "target_ids": ["R1", "R2"], "reason": ""},
            {"paragraph_id": "P2", "kind": "rule", "target_ids": ["R1", "R2"], "reason": ""},
        ],
    }
    source = "所有报名人必须填写申请人姓名。\n联系人邮箱为选填。"
    body = {"done": True, "message": {"content": __import__("json").dumps(draft, ensure_ascii=False)}}
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=body))
    result = asyncio.run(extract_draft(source, client=httpx.AsyncClient(transport=transport)))
    assert result["ok"] is True
    assert result["normalization"]["changed"] is True
    assert result["draft"]["rules"] == draft["rules"]


def test_evaluate_required_optional_exception_conflict():
    a01 = compile_draft(case(0)["draft"])
    assert [i["status"] for i in evaluate(a01, {"has_name": True, "has_email": True}, "student")["items"]] == ["齐全", "齐全"]
    assert [i["status"] for i in evaluate(a01, {"has_name": False, "has_email": True}, "student")["items"]] == ["缺项", "齐全"]
    assert [i["status"] for i in evaluate(a01, {"has_name": True, "has_email": True}, "staff")["items"]] == ["齐全", "选填"]
    a03 = compile_draft(case(2)["draft"])
    staff = evaluate(a03, {"has_name": True, "has_email": False}, "staff")
    assert staff["items"][1]["status"] == "选填"
    assert staff["items"][1]["rule_ids"] == ["R2", "R1"]
    a04 = compile_draft(case(3)["draft"])
    conflict = evaluate(a04, {"has_name": True, "has_email": True}, "student")
    assert conflict["items"][1]["status"] == "规则冲突"
    assert conflict["overall"] == "无法判定"


def test_evaluate_ambiguity_blocks_instead_of_guessing():
    draft = case(0)["draft"]
    draft["issues"] = [{"id": "Q1", "kind": "ambiguity", "question": "姓名是否指法定姓名？",
                        "evidence": ["P2"], "related_rules": ["R1"]}]
    draft["coverage"][1] = {"paragraph_id": "P2", "kind": "mixed", "target_ids": ["R1", "Q1"], "reason": ""}
    result = evaluate(compile_draft(draft), {"has_name": True, "has_email": True}, "student")
    assert result["items"][0]["status"] == "待确认"


def test_diff_reports_added_removed_changed():
    old = case(0)["draft"]
    new = copy.deepcopy(old)
    new["rules"].pop(2)
    new["rules"][1]["requirement"] = "optional"
    diff = diff_drafts(old, new)
    assert diff["rules_removed"] == ["R3"]
    assert diff["rules_changed"] == ["R2"]
    assert diff["coverage_changed"] is False
    new["coverage"][0]["reason"] = "补充说明"
    assert diff_drafts(old, new)["coverage_changed"] is True


def test_semantic_score_is_itemized():
    expected = case(0)["draft"]
    actual = copy.deepcopy(expected)
    actual["rules"][1]["scope"] = "all"
    score = semantic_score(expected, actual)
    assert score["recall"] < 1
    assert score["extra"] == [["联系人邮箱", "all", "required"]]
    assert semantic_score(expected, None)["recall"] == 0.0


def test_service_create_revise_confirm_execute(tmp_path):
    source = case(0)["source"]
    service = make_service(tmp_path, [outcome(case(0)["draft"]), outcome(case(0)["draft"])])
    session = asyncio.run(service.create(source))
    assert session["latest_revision"] == 1 and session["confirmed_version"] is None
    assert session["needs_confirmation"] is True
    with pytest.raises(RuleStudioError) as stale:
        service.confirm(session["id"], 1, "0" * 64)
    assert stale.value.status == 409
    confirmed = service.confirm(session["id"], 1, draft_digest(case(0)["draft"]))
    assert confirmed["confirmed_version"] == 1
    assert service.confirm(session["id"], 1, draft_digest(case(0)["draft"]))["versions"][-1]["version"] == 1
    run = asyncio.run(service.execute(session["id"], 1, "申请人：小林\n邮箱：a@b.c", "student"))
    assert run["result"]["overall"] == "通过"
    assert run["presence"] == {"has_name": True, "has_email": True}
    stored = service.view(session["id"])
    assert stored["executions"][0]["version"] == 1


def test_service_revision_validation_and_stale_guard(tmp_path):
    service = make_service(tmp_path, [outcome(case(0)["draft"])])
    session = asyncio.run(service.create(case(0)["source"]))
    broken = copy.deepcopy(case(0)["draft"])
    broken["rules"][0]["evidence"] = ["P9"]
    with pytest.raises(RuleStudioError) as bad:
        service.revise(session["id"], 1, broken, "改错")
    assert bad.value.status == 422 and bad.value.code == "invalid_draft"
    assert len(service.view(session["id"])["revisions"]) == 1
    with pytest.raises(RuleStudioError) as stale:
        service.revise(session["id"], 0, case(0)["draft"], None)
    assert stale.value.code == "stale_revision"
    changed = copy.deepcopy(case(0)["draft"])
    changed["rules"][2]["requirement"] = "required"
    updated = service.revise(session["id"], 1, changed, "工作人员也必填")
    assert updated["latest_revision"] == 2
    assert updated["revisions"][1]["kind"] == "human"
    assert "R3" in updated["diff"]["rules_changed"]


def test_service_confirm_requires_latest_and_valid(tmp_path):
    service = make_service(tmp_path, [outcome(None, ok=False, error="invalid_json")])
    session = asyncio.run(service.create(case(0)["source"]))
    assert session["status"] == "failed"
    assert session["revisions"][0]["ok"] is False
    with pytest.raises(RuleStudioError) as error:
        service.confirm(session["id"], 1, "0" * 64)
    assert error.value.code == "invalid_draft"


def test_service_source_change_keeps_old_version_executable(tmp_path):
    service = make_service(tmp_path, [outcome(case(0)["draft"]), outcome(case(0)["draft"])])
    session = asyncio.run(service.create(case(0)["source"]))
    service.confirm(session["id"], 1, draft_digest(case(0)["draft"]))
    changed = asyncio.run(service.change_source(session["id"], case(0)["source"] + "\n所有报名人必须填写联系人邮箱。"))
    assert changed["latest_revision"] == 2
    assert changed["revisions"][-1]["kind"] == "source_change"
    assert changed["needs_confirmation"] is True
    assert changed["versions"][0]["version"] == 1
    run = asyncio.run(service.execute(session["id"], 1, "申请人：小林\n邮箱：", "student"))
    assert run["result"]["overall"] == "缺项"


def test_service_rejects_limits_and_unknown(tmp_path):
    service = make_service(tmp_path, [outcome(case(0)["draft"])])
    with pytest.raises(RuleStudioError) as too_long:
        asyncio.run(service.create("字" * 4001))
    assert too_long.value.code == "invalid_input"
    with pytest.raises(RuleStudioError) as missing:
        service.view("nope")
    assert missing.value.status == 404
    session = asyncio.run(service.create(case(0)["source"]))
    with pytest.raises(RuleStudioError) as exec_error:
        asyncio.run(service.execute(session["id"], 9, "申请人：小林", "student"))
    assert exec_error.value.code == "no_version"


def test_service_records_presence_failure_without_result(tmp_path):
    service = make_service(tmp_path, [outcome(case(0)["draft"])])
    session = asyncio.run(service.create(case(0)["source"]))
    service.confirm(session["id"], 1, draft_digest(case(0)["draft"]))
    with pytest.raises(RuleStudioError) as error:
        asyncio.run(service.execute(session["id"], 1, "PRESENCE_FAIL", "student"))
    assert error.value.code == "presence_failed"
    assert service.view(session["id"])["executions"][0]["status"] == "failed"
    assert service.view(session["id"])["executions"][0]["result"] is None


def test_cancelled_extraction_is_marked_interrupted(tmp_path):
    async def extractor(source):
        raise asyncio.CancelledError()

    service = RuleStudioService(RuleStudioRepository(tmp_path / "rs.db"), extractor=extractor)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(service.create(case(0)["source"]))
    sessions = service.repo.sessions()
    assert sessions[0]["status"] == "failed"
    assert sessions[0]["error"] == "interrupted"


def test_recovery_marks_interrupted_extraction(tmp_path):
    repo = RuleStudioRepository(tmp_path / "rule-studio.db")
    repo.create_session("dead", "原文", "sha", "qwen3:14b")
    assert repo.recover() == 1
    assert repo.session("dead")["status"] == "failed"
    assert repo.session("dead")["error"] == "interrupted"
    assert repo.recover() == 0
