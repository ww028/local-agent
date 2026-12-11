#!/usr/bin/env python3
"""Aim 2 Step 7 sealed acceptance against a running local server and real model.

Drives the public HTTP surface only: extract, revise, confirm, execute, change source,
execute old version, confirm new version, execute again. Writes JSON evidence.

Usage: backend/.venv/bin/python scripts/acceptance-rule-studio.py [--base http://127.0.0.1:8000]
Exit code 1 when any asserted fact fails; the report keeps whatever ran.
"""

import argparse
import json
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "aim2" / "step7-acceptance.json"
SOURCE_V1 = "所有报名人必须填写申请人姓名。\n联系人邮箱为选填。"
SOURCE_V2 = "所有报名人必须填写申请人姓名。\n所有报名人必须填写联系人邮箱。\n学生可以不填写联系人邮箱。"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    report = {"scope": "real local server + qwen3:14b through public HTTP only",
              "base": args.base, "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
              "checks": [], "ok": False}
    client = httpx.Client(base_url=args.base, timeout=300, trust_env=False)

    def check(name, condition, detail=None):
        report["checks"].append({"name": name, "ok": bool(condition), "detail": detail})
        print(f'{"PASS" if condition else "FAIL"} {name}', flush=True)
        return bool(condition)

    try:
        health = client.get("/health")
        if not check("server health", health.status_code == 200, health.json()):
            raise SystemExit(1)

        created = client.post("/api/rule-studio/sessions", json={"source": SOURCE_V1})
        session = created.json()
        check("create returns 201", created.status_code == 201, {"status": created.status_code})
        check("extraction produced a revision", session.get("latest_revision") == 1,
              {"status": session.get("status"), "error": session.get("error")})
        check("extraction is structurally valid", bool(session.get("latest_draft_sha")),
              session.get("revisions", [{}])[-1].get("extraction", {}).get("error"))
        if not session.get("latest_draft_sha"):
            raise SystemExit(1)

        run1 = client.post(f'/api/rule-studio/sessions/{session["id"]}/execute',
                           json={"version": 1, "material": "申请人：小林\n联系人邮箱：a@b.c", "applicant": "student"})
        check("execute before confirm is refused", run1.status_code == 409, run1.json())

        draft = session["revisions"][-1]["draft"]
        draft["rules"][1]["requirement"] = "required"
        revised = client.post(f'/api/rule-studio/sessions/{session["id"]}/revisions',
                              json={"base_revision": 1, "draft": draft, "note": "验收：邮箱改为必填"})
        check("human revision accepted", revised.status_code == 201 and revised.json().get("latest_revision") == 2,
              revised.json().get("message"))
        latest = revised.json()

        confirm = client.post(f'/api/rule-studio/sessions/{session["id"]}/confirm',
                              json={"revision": 2, "draft_sha": latest["latest_draft_sha"]})
        check("confirm creates version 1", confirm.status_code == 200 and confirm.json().get("confirmed_version") == 1,
              confirm.json().get("message"))
        again = client.post(f'/api/rule-studio/sessions/{session["id"]}/confirm',
                            json={"revision": 2, "draft_sha": latest["latest_draft_sha"]})
        check("confirm is idempotent", again.json().get("versions", [{}])[-1].get("version") == 1, None)

        missing = client.post(f'/api/rule-studio/sessions/{session["id"]}/execute',
                              json={"version": 1, "material": "申请人：小林\n联系人邮箱：", "applicant": "student"})
        body = missing.json()
        check("missing email is a gap", body.get("result", {}).get("overall") == "缺项", body.get("result"))
        present = client.post(f'/api/rule-studio/sessions/{session["id"]}/execute',
                              json={"version": 1, "material": "申请人：小林\n联系人邮箱：a@b.c", "applicant": "student"})
        check("filled email passes", present.json().get("result", {}).get("overall") == "通过",
              present.json().get("result"))
        staff = client.post(f'/api/rule-studio/sessions/{session["id"]}/execute',
                            json={"version": 1, "material": "申请人：小林\n联系人邮箱：", "applicant": "staff"})
        check("staff gap also reported", staff.json().get("result", {}).get("overall") == "缺项",
              staff.json().get("result", {}).get("items"))

        changed = client.post(f'/api/rule-studio/sessions/{session["id"]}/source', json={"source": SOURCE_V2})
        changed_body = changed.json()
        check("source change adds a revision", changed.status_code == 200 and changed_body.get("latest_revision") == 3,
              changed_body.get("message"))
        check("source change requires re-confirmation", changed_body.get("needs_confirmation") is True, None)
        check("old version survives", changed_body.get("versions", [{}])[-1].get("version") == 1, None)
        old_run = client.post(f'/api/rule-studio/sessions/{session["id"]}/execute',
                              json={"version": 1, "material": "申请人：小林\n联系人邮箱：a@b.c", "applicant": "staff"})
        check("old version still executable", old_run.status_code == 200 and old_run.json().get("version") == 1,
              old_run.json().get("message"))

        latest2 = client.get(f'/api/rule-studio/sessions/{session["id"]}').json()
        if latest2.get("latest_draft_sha"):
            second = client.post(f'/api/rule-studio/sessions/{session["id"]}/confirm',
                                 json={"revision": latest2["latest_revision"], "draft_sha": latest2["latest_draft_sha"]})
            check("new revision confirms as version 2", second.json().get("confirmed_version") == 2,
                  second.json().get("message"))
            run2 = client.post(f'/api/rule-studio/sessions/{session["id"]}/execute',
                               json={"version": 2, "material": "申请人：小林\n联系人邮箱：", "applicant": "student"})
            items = {row["field"]: row["status"] for row in run2.json().get("result", {}).get("items", [])}
            check("v2 applies the student exception", items.get("联系人邮箱") == "选填", items)
            staff2 = client.post(f'/api/rule-studio/sessions/{session["id"]}/execute',
                                 json={"version": 2, "material": "申请人：小林\n联系人邮箱：", "applicant": "staff"})
            staff_items = {row["field"]: row["status"] for row in staff2.json().get("result", {}).get("items", [])}
            check("v2 keeps staff required", staff_items.get("联系人邮箱") == "缺项", staff_items)
        else:
            check("new revision is confirmable", False,
                  latest2.get("revisions", [{}])[-1].get("extraction", {}).get("error"))
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        report["error"] = type(exc).__name__
        print(f"ERROR {type(exc).__name__}", flush=True)
    finally:
        client.close()
    report["ok"] = all(item["ok"] for item in report["checks"]) and bool(report["checks"])
    report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok": report["ok"], "checks": len(report["checks"])}, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
