from app.terminal.results import result_contract


def task(status="completed", outcome=None, steps=None, digest=None):
    return {
        "status": status,
        "outcome": outcome,
        "steps": steps if steps is not None else [{"status": "completed"}],
        "plan": {"steps": [{}]},
        "digest": digest,
        "summary": "模型声称已成功",
        "error": None,
    }


def test_command_not_business_success():
    r = result_contract(task())
    assert r["execution"] == "succeeded" and r["verification"] == "not_performed"
    assert "模型" not in r["message"] and r["interpretation"] == "模型声称已成功"


def test_verification_failure_separate_from_command():
    r = result_contract(task("failed", "verification_failed", digest="端口仍在监听"))
    assert r["execution"] == "succeeded" and r["verification"] == "failed"
    assert r["message"] == "端口仍在监听"


def test_planning_failure_and_no_magic_success():
    t = task("failed", steps=[])
    t["plan"] = None
    t["error"] = "计划无效"
    r = result_contract(t)
    assert r["planning"] == "failed" and r["execution"] == "not_started"
    assert r["message"] == "计划无效"


def test_observation_exit_one_is_fact_success():
    t = task(outcome="observation_verified")
    t["steps"][0]["exit_code"] = 1
    assert result_contract(t)["verification"] == "passed"
