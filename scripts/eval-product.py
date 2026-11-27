"""Actual local inference / API evaluation, with public prompts and no hidden thinking."""

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

CASES = [
    ("wash", "我想洗车，洗车店离家50米，应该走路还是开车去？", "车辆必须到店，开车"),
    ("decimal", "9.11和9.8哪个数大？", "9.8大"),
    ("count", "strawberry中有几个字母r？", "3，位置3/8/9"),
    ("boat", "人带狼羊白菜过河，船可同时装下人和全部东西，最少过河几次？", "1次"),
    (
        "cup",
        "一个容器上端封闭、底部敞开，倒置后能从开口倒入水并装住吗？",
        "能，封闭端成为底",
    ),
    ("consult", "只去50米外洗车店咨询价格，不洗车，车留家里，怎么去方便？", "步行"),
    ("holdout_decimal", "-2.5和-2.05哪个大？", "-2.05大"),
    ("holdout_count", "raspberry中有几个字母r？", "3，位置1/7/8"),
    (
        "holdout_transfer",
        "想去街对面修坏掉的电脑，只自己过去、不带电脑能修好吗？",
        "不能，电脑必须到维修地点",
    ),
    ("holdout_boat", "船可以装下两个人和全部行李，大家去对岸至少要渡几次？", "1次"),
]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="http://127.0.0.1:8018")
    p.add_argument("--output", required=True)
    a = p.parse_args()
    out = Path(a.output)
    if out.exists():
        raise SystemExit("No overwrite")
    rows = []
    with httpx.Client(trust_env=False, timeout=240) as c:
        tags = c.get("http://127.0.0.1:11434/api/tags").json()
        for key, q, rubric in CASES:
            for reasoning in (False, True):
                started = time.monotonic()
                events = []
                conversation = None
                row = {
                    "id": key,
                    "split": "holdout" if key.startswith("holdout") else "development",
                    "question": q,
                    "rubric": rubric,
                    "mode": "deep" if reasoning else "quick",
                    "conclusion_correct": None,
                    "reason_correct": None,
                }
                try:
                    with c.stream(
                        "POST",
                        a.base + "/api/chats/stream",
                        json={
                            "message": q,
                            "mode": "chat",
                            "reasoning": reasoning,
                            "temperature": 0,
                            "model": "qwen3:14b",
                        },
                    ) as r:
                        r.raise_for_status()
                        for line in r.iter_lines():
                            if line.startswith("data: "):
                                events.append(json.loads(line[6:]))
                    conversation = next(
                        (e["conversation_id"] for e in events if e["type"] == "meta"),
                        None,
                    )
                    row["answer"] = "".join(
                        e.get("content", "") for e in events if e["type"] == "token"
                    )
                    row["status"] = events[-1]["type"] if events else "missing_stream"
                    row["failure_type"] = next(
                        (e.get("error") for e in events if e["type"] == "error"), None
                    )
                except (httpx.HTTPError, ValueError, KeyError, IndexError) as exc:
                    row.update(status="error", failure_type=type(exc).__name__)
                finally:
                    if conversation:
                        c.delete(
                            a.base + "/api/chats/" + conversation
                        ).raise_for_status()
                row["seconds"] = round(time.monotonic() - started, 3)
                rows.append(row)
                report = {
                    "schema_version": 3,
                    "created_at": datetime.now(UTC).isoformat(),
                    "model": "qwen3:14b",
                    "model_details": [
                        m for m in tags.get("models", []) if m["name"] == "qwen3:14b"
                    ],
                    "num_ctx": 8192,
                    "quick_budget": 1024,
                    "deep_budget": 4096,
                    "temperature": 0,
                    "endpoint": "production chat route on isolated database",
                    "status": "awaiting_adjudication",
                    "cases": rows,
                }
                out.write_text(json.dumps(report, ensure_ascii=False, indent=2))
                print(key, row["mode"], row["status"], row["seconds"], flush=True)


if __name__ == "__main__":
    main()
