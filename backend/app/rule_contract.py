"""Aim 2 Step 1: bounded structural validation, not semantic judgement.

Pure standard library; never imports the application, model client or storage.
References locate source lines. A valid contract is neither approved nor executed.
"""

import hashlib
import json
from typing import Any

MAX_SOURCE_CHARS = 4000
MAX_ITEMS = 20
MAX_JSON_BYTES = 256 * 1024


class ContractError(ValueError):
    def __init__(self, code: str, path: str, message: str):
        self.code, self.path, self.message = code, path, message
        super().__init__(f"{path}: {message}")

    def as_dict(self) -> dict:
        return {"code": self.code, "path": self.path, "message": self.message}


def _require(ok: bool, code: str, path: str, message: str) -> None:
    if not ok:
        raise ContractError(code, path, message)


def _text(value: Any, path: str, limit: int = MAX_SOURCE_CHARS, blank: bool = False) -> str:
    _require(type(value) is str, "invalid_type", path, "必须为字符串")
    _require(len(value) <= limit and (blank or bool(value.strip())),
             "invalid_text", path, "文本为空或超过长度上限")
    _require(not any(0xD800 <= ord(c) <= 0xDFFF for c in value),
             "invalid_text", path, "包含无效 Unicode 字符")
    return value


def _object(value: Any, keys: set[str], path: str) -> dict:
    _require(type(value) is dict, "invalid_type", path, "必须为对象")
    _require(set(value) == keys, "invalid_keys", path, "字段缺失或包含未定义字段")
    return value


def _list(value: Any, path: str, limit: int, nonempty: bool = False) -> list:
    _require(type(value) is list, "invalid_type", path, "必须为数组")
    _require(len(value) <= limit and (not nonempty or bool(value)),
             "invalid_count", path, "数组为空或超过数量上限")
    return value


def _ids(value: Any, path: str, limit: int, nonempty: bool = False) -> list[str]:
    rows = _list(value, path, limit, nonempty)
    for i, row in enumerate(rows):
        _text(row, f"{path}[{i}]", 64)
    _require(len(set(rows)) == len(rows), "duplicate_id", path, "编号重复")
    return rows


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ContractError("duplicate_key", "$", "JSON 对象包含重复字段")
        result[key] = value
    return result


def _invalid_constant(_):
    raise ContractError("invalid_json", "$", "JSON 不允许 NaN 或 Infinity")


def load_json(raw: str | bytes) -> Any:
    """Strict JSON ingress with a byte limit and duplicate-key rejection."""
    try:
        data = raw.encode("utf-8") if isinstance(raw, str) else raw
        _require(type(data) is bytes, "invalid_type", "$", "JSON 输入必须为文本或字节")
        _require(len(data) <= MAX_JSON_BYTES, "input_too_large", "$", "JSON 超过256 KiB")
        return json.loads(data.decode("utf-8"), object_pairs_hook=_unique_pairs,
                          parse_constant=_invalid_constant)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ContractError("invalid_json", "$", "JSON 编码、语法或嵌套无效") from exc


def paragraphs(source: str) -> list[dict]:
    """Preserve nonblank source lines verbatim, using original one-based line IDs."""
    _text(source, "source")
    return [{"id": f"P{i}", "line": i, "text": text}
            for i, text in enumerate(source.splitlines(), 1) if text.strip()]


def check(source: str, draft: Any) -> dict:
    rows = paragraphs(source)
    pids = {row["id"] for row in rows}
    _object(draft, {"rules", "issues", "coverage"}, "draft")
    rules = _list(draft["rules"], "draft.rules", MAX_ITEMS)
    issues = _list(draft["issues"], "draft.issues", MAX_ITEMS)
    coverage = _list(draft["coverage"], "draft.coverage", len(rows))
    objects, evidence = {}, {}
    rule_ids, issue_ids = set(), set()
    for kind, entries in (("rules", rules), ("issues", issues)):
        keys = ({"id", "field", "scope", "requirement", "exception_of", "evidence"}
                if kind == "rules" else {"id", "kind", "question", "evidence", "related_rules"})
        for i, item in enumerate(entries):
            path = f"draft.{kind}[{i}]"
            _object(item, keys, path)
            key = _text(item["id"], path + ".id", 64)
            _require(key not in objects, "duplicate_id", path + ".id", "规则和问题编号必须全局唯一")
            refs = _ids(item["evidence"], path + ".evidence", len(rows), True)
            _require(set(refs) <= pids, "unknown_paragraph", path + ".evidence", "引用了不存在的原文段落")
            objects[key], evidence[key] = item, set(refs)
            (rule_ids if kind == "rules" else issue_ids).add(key)
            if kind == "rules":
                for field, allowed in (("field", {"申请人姓名", "联系人邮箱"}),
                                       ("scope", {"all", "student", "staff"}),
                                       ("requirement", {"required", "optional"})):
                    value = _text(item[field], path + "." + field, 64)
                    _require(value in allowed, "unsupported_value", path + "." + field, "不支持此枚举，其他要求应保留为问题")
                if item["exception_of"] is not None:
                    _text(item["exception_of"], path + ".exception_of", 64)
            else:
                value = _text(item["kind"], path + ".kind", 64)
                _require(value in {"ambiguity", "conflict", "unsupported"},
                         "unsupported_value", path + ".kind", "不支持此问题分类")
                _text(item["question"], path + ".question")
                _ids(item["related_rules"], path + ".related_rules", MAX_ITEMS)

    for i, rule in enumerate(rules):
        parent = rule["exception_of"]
        if parent is None:
            continue
        path = f"draft.rules[{i}].exception_of"
        _require(parent in rule_ids and parent != rule["id"],
                 "invalid_exception", path, "例外必须引用另一条现有规则")
        base = objects[parent]
        _require(base["exception_of"] is None and base["scope"] == "all"
                 and rule["scope"] != "all" and base["field"] == rule["field"]
                 and base["requirement"] != rule["requirement"],
                 "invalid_exception", path, "仅支持同字段通用规则的一层人群例外")
    for i, issue in enumerate(issues):
        _require(set(issue["related_rules"]) <= rule_ids,
                 "unknown_rule", f"draft.issues[{i}].related_rules", "关联规则不存在")

    seen, connected = set(), set()
    for i, entry in enumerate(coverage):
        path = f"draft.coverage[{i}]"
        _object(entry, {"paragraph_id", "kind", "target_ids", "reason"}, path)
        pid = _text(entry["paragraph_id"], path + ".paragraph_id", 64)
        _require(pid in pids, "unknown_paragraph", path, "对账段落不存在")
        _require(pid not in seen, "duplicate_id", path, "对账段落重复")
        seen.add(pid)
        kind = _text(entry["kind"], path + ".kind", 64)
        targets = _ids(entry["target_ids"], path + ".target_ids", MAX_ITEMS * 2)
        _text(entry["reason"], path + ".reason", blank=True)
        if kind in {"rule", "issue", "mixed"}:
            allowed = rule_ids if kind == "rule" else issue_ids if kind == "issue" else rule_ids | issue_ids
            _require(bool(targets) and set(targets) <= allowed,
                     "invalid_target", path + ".target_ids", "对账目标为空、不存在或类型不匹配")
            if kind == "mixed":
                _require(bool(set(targets) & rule_ids) and bool(set(targets) & issue_ids),
                         "invalid_target", path, "mixed 必须同时关联规则和问题")
            for target in targets:
                _require(pid in evidence[target], "evidence_mismatch", path, "对账与目标引用不一致")
                connected.add((target, pid))
        else:
            _require(kind in {"background", "excluded"}, "unsupported_value", path + ".kind", "不支持此对账分类")
            _require(not targets and bool(entry["reason"].strip()),
                     "invalid_target", path, "背景或排除项须说明理由且不能关联规则")
    _require(seen == pids, "coverage_gap", "draft.coverage", "原文有未对账段落")
    for key, refs in evidence.items():
        _require(all((key, pid) in connected for pid in refs),
                 "coverage_gap", "draft.coverage", "规则或问题引用未完整进入原文对账")

    encoded = json.dumps({"source": source, "draft": draft}, ensure_ascii=False,
                         sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {"snapshot_sha256": hashlib.sha256(encoded).hexdigest(), "paragraphs": len(rows),
            "rules": len(rules), "issues": len(issues), "contract_valid": True,
            "semantic_review": "not_performed", "confirmed": False, "executed": False}
