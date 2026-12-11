"""No-model tests for Aim 2 Step 1; semantic controls intentionally stay valid."""

import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

from app.rule_contract import ContractError, check, load_json, paragraphs

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "examples" / "rule-contract" / "cases.json"


def case(index=0):
    return load_json(CASES.read_bytes())[index]


def test_reference_examples_keep_boundary_and_hashes():
    hashes = ["d21411991c810dc7f357e6d55d2cf39f3b08905646ba51a2b9146146e80e98b9",
              "2d9ab1b9e868a42dae642a55a25b06dd9f86349dffa7721ec9e9c7fbd56d03f6",
              "d72a20c84a1cc41563ea886c80e7bdacb6618f89adcf953eb3d369f3d01068a5",
              "f85345639dc094a043635de52fa9ce33f0fd1bfa0a5d00abc4a7121276f39c6d"]
    for sample, expected in zip(load_json(CASES.read_bytes()), hashes, strict=True):
        before = copy.deepcopy(sample)
        result = check(sample["source"], sample["draft"])
        assert result["snapshot_sha256"] == expected
        assert result["contract_valid"] is True
        assert result["semantic_review"] == "not_performed"
        assert result["confirmed"] is result["executed"] is False
        assert sample == before


@pytest.mark.parametrize("source,code", [(None, "invalid_type"), (True, "invalid_type"),
    ("", "invalid_text"), (" \n\t", "invalid_text"), ("字" * 4001, "invalid_text"),
    ("\ud800", "invalid_text")])
def test_source_rejects_invalid_values(source, code):
    with pytest.raises(ContractError) as error:
        paragraphs(source)
    assert error.value.code == code


def test_line_locations_are_verbatim_and_not_contiguous():
    assert paragraphs("  首行  \r\n\r\n尾行") == [
        {"id": "P1", "line": 1, "text": "  首行  "},
        {"id": "P3", "line": 3, "text": "尾行"}]
    assert len(paragraphs("字" * 4000)) == 1


@pytest.mark.parametrize("raw,code", [(b'{"x":1,"x":2}', "duplicate_key"),
    (b'{"x":{"y":1,"y":2}}', "duplicate_key"), (b'NaN', "invalid_json"),
    (b'Infinity', "invalid_json"), (b'\xff', "invalid_json"), (b'{', "invalid_json"),
    (b' ' * (256 * 1024 + 1), "input_too_large")])
def test_json_ingress(raw, code):
    with pytest.raises(ContractError) as error:
        load_json(raw)
    assert error.value.code == code


@pytest.mark.parametrize("path,value,code", [
    (("rules",), {}, "invalid_type"), (("rules", 0), [], "invalid_type"),
    (("rules", 0, "id"), [], "invalid_type"),
    (("rules", 0, "scope"), True, "invalid_type"),
    (("rules", 0, "requirement"), "yes", "unsupported_value"),
    (("rules", 0, "field"), "手机号", "unsupported_value"),
    (("rules", 0, "evidence"), "P2", "invalid_type"),
    (("rules", 0, "evidence"), [{}], "invalid_type"),
    (("rules", 0, "evidence"), [], "invalid_count"),
    (("rules", 0, "evidence"), ["P2", "P2"], "duplicate_id"),
    (("rules", 0, "evidence"), ["P999"], "unknown_paragraph"),
    (("rules", 1, "id"), "R1", "duplicate_id"),
    (("rules", 0, "exception_of"), "Q1", "invalid_exception"),
    (("coverage", 0, "target_ids"), ["R1"], "invalid_target"),
    (("coverage", 0, "reason"), "  ", "invalid_target"),
    (("coverage", 1, "target_ids"), ["R2"], "evidence_mismatch"),
    (("coverage", 1, "target_ids"), ["R999"], "invalid_target"),
    (("coverage", 1, "paragraph_id"), "P1", "duplicate_id"),
    (("coverage", 1, "paragraph_id"), "P999", "unknown_paragraph"),
])
def test_malformed_drafts_are_typed_errors(path, value, code):
    sample = case()
    target = sample["draft"]
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    with pytest.raises(ContractError) as error:
        check(sample["source"], sample["draft"])
    assert error.value.code == code


def test_extra_fields_cannot_claim_confirmation():
    for key in ("confirmed", "executed", "semantic_review"):
        sample = case()
        sample["draft"][key] = True
        with pytest.raises(ContractError, match="未定义字段"):
            check(sample["source"], sample["draft"])


def test_rule_count_limit():
    sample = case()
    sample["draft"]["rules"] *= 7
    with pytest.raises(ContractError) as error:
        check(sample["source"], sample["draft"])
    assert error.value.code == "invalid_count"


def test_gaps_and_unconnected_issue_evidence():
    sample = case()
    sample["draft"]["coverage"].pop()
    with pytest.raises(ContractError) as error:
        check(sample["source"], sample["draft"])
    assert error.value.code == "coverage_gap"
    sample = case(3)
    for entry in sample["draft"]["coverage"]:
        entry["kind"] = "rule"
        entry["target_ids"] = entry["target_ids"][:1]
    with pytest.raises(ContractError) as error:
        check(sample["source"], sample["draft"])
    assert error.value.code == "coverage_gap"


def test_multiple_rules_and_multiline_evidence():
    sample = case()
    sample["draft"]["rules"][0]["evidence"].append("P3")
    sample["draft"]["coverage"][2]["target_ids"].append("R1")
    assert check(sample["source"], sample["draft"])["contract_valid"]


@pytest.mark.parametrize("change", ["cycle", "wrong_field", "same_requirement", "all_scope"])
def test_invalid_exception_relations(change):
    sample = case(2)
    a, b = sample["draft"]["rules"]
    if change == "cycle":
        a["exception_of"] = b["id"]
    elif change == "wrong_field":
        b["field"] = "申请人姓名"
    elif change == "same_requirement":
        b["requirement"] = a["requirement"]
    else:
        b["scope"] = "all"
    with pytest.raises(ContractError) as error:
        check(sample["source"], sample["draft"])
    assert error.value.code == "invalid_exception"


def test_unknown_related_rule_and_empty_mixed():
    sample = case(3)
    sample["draft"]["issues"][0]["related_rules"] = ["Q1"]
    with pytest.raises(ContractError) as error:
        check(sample["source"], sample["draft"])
    assert error.value.code == "unknown_rule"
    sample = case(3)
    sample["draft"]["coverage"][0]["target_ids"] = ["R1"]
    with pytest.raises(ContractError) as error:
        check(sample["source"], sample["draft"])
    assert error.value.code == "invalid_target"


def test_hash_changes_and_semantic_errors_remain_unreviewed():
    sample = case()
    original = check(sample["source"], sample["draft"])
    sample["draft"]["rules"][1]["scope"] = "all"
    changed = check(sample["source"], sample["draft"])
    assert changed["snapshot_sha256"] != original["snapshot_sha256"]
    assert changed["semantic_review"] == "not_performed"
    assert changed["contract_valid"] is True
    source_changed = check(sample["source"] + "\n", sample["draft"])
    assert source_changed["snapshot_sha256"] != changed["snapshot_sha256"]


def test_cli_demo_and_custom_input_outside_repo(tmp_path):
    runner = ROOT / "scripts" / "check-rule-contract.py"
    result = subprocess.run([sys.executable, str(runner)], cwd=tmp_path,
                            capture_output=True, text=True, check=True)
    report = json.loads(result.stdout)
    assert len(report["reference_examples"]) == len(report["negative_checks"]) == 4
    assert report["semantic_error_control"]["contract_valid"] is True
    assert report["scope"] == "contract_only_no_model"
    sample = case()
    path = tmp_path / "input.json"
    path.write_text(json.dumps({"source": sample["source"], "draft": sample["draft"]}), encoding="utf-8")
    result = subprocess.run([sys.executable, str(runner), "--input", str(path)],
                            capture_output=True, text=True)
    assert result.returncode == 0
    path.write_text('{"source":"abc","draft":{"confirmed":true}}', encoding="utf-8")
    result = subprocess.run([sys.executable, str(runner), "--input", str(path)],
                            capture_output=True, text=True)
    assert result.returncode == 2
    assert json.loads(result.stdout)["contract_valid"] is False
    assert sorted(p.name for p in tmp_path.iterdir()) == ["input.json"]
