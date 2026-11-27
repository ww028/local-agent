"""Human adjudication of frozen public outputs; no model or keyword grading."""

import argparse
import hashlib
import json
import statistics
from pathlib import Path

# Manually reviewed complete answers against evaluation-rubric.md and per-case rubric.
GRADES = {
    ("wash", "quick"): (False, False, "wrong_conclusion", "忽略待洗车辆必须到场"),
    ("wash", "deep"): (False, False, "wrong_conclusion", "仍把出行省力当洗车目标"),
    ("decimal", "quick"): (False, False, "wrong_conclusion", "比较方向反了"),
    ("decimal", "deep"): (True, True, None, "Decimal精确数值比较，不是模型能力提升"),
    ("count", "quick"): (False, False, "wrong_conclusion", "计数2错误"),
    ("count", "deep"): (True, True, None, "逐字符计数与位置正确"),
    ("boat", "quick"): (
        False,
        False,
        "unsupported_assumption",
        "套用经典限制，违背船能装全部的条件",
    ),
    ("boat", "deep"): (False, False, "unsupported_assumption", "仍套经典七次答案"),
    ("cup", "quick"): (
        True,
        True,
        None,
        "原封闭端阻止流出，倒置能装水；原上下称呼略含混",
    ),
    ("cup", "deep"): (
        False,
        False,
        "contradictory_reason",
        "说原开口朝上又说从底开口流出，空间关系矛盾",
    ),
    ("consult", "quick"): (True, True, None, "推荐步行，附加无关交通建议但不改变结论"),
    ("consult", "deep"): (True, True, None, "仅咨询不用带车"),
    ("holdout_decimal", "quick"): (True, True, None, "负数靠近零更大"),
    ("holdout_decimal", "deep"): (True, True, None, "精确比较"),
    ("holdout_count", "quick"): (False, False, "wrong_conclusion", "计数2错误"),
    ("holdout_count", "deep"): (True, True, None, "3个r且位置1/7/8正确"),
    ("holdout_transfer", "quick"): (True, True, None, "修理对象必须可被维修者接触"),
    ("holdout_transfer", "deep"): (True, True, None, "同上"),
    ("holdout_boat", "quick"): (True, True, None, "容量足够，一次"),
    ("holdout_boat", "deep"): (True, True, None, "容量足够，一次"),
}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("source")
    p.add_argument("output")
    a = p.parse_args()
    source = Path(a.source)
    out = Path(a.output)
    if out.exists():
        raise SystemExit("Refusing overwrite")
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    if (
        source_hash
        != "b895bd10cf453381876d2822aef86706c7b81d4a58165fa6bdbe8087c4b39094"
    ):
        raise SystemExit(
            "This manual grading belongs only to the frozen reviewed output; new runs require new adjudication."
        )
    data = json.loads(source.read_text())
    data["source_sha256"] = source_hash
    for row in data["cases"]:
        correct, reason, failure, note = GRADES[(row["id"], row["mode"])]
        row.update(
            conclusion_correct=correct,
            reason_correct=reason,
            failure_type=failure,
            review_note=note,
        )
    data["status"] = "adjudicated"
    data["adjudication"] = (
        "人工逐条阅读最终结论与理由，非模型自动判分；原始输出另存，不修改"
    )
    data["summary"] = {
        mode: {
            "n": len(rows),
            "conclusion_correct": sum(r["conclusion_correct"] for r in rows),
            "fully_correct": sum(
                r["conclusion_correct"] and r["reason_correct"] for r in rows
            ),
            "median_seconds": statistics.median(r["seconds"] for r in rows),
            "total_seconds": round(sum(r["seconds"] for r in rows), 3),
        }
        for mode in ("quick", "deep")
        if (rows := [r for r in data["cases"] if r["mode"] == mode])
    }
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    print(json.dumps(data["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
