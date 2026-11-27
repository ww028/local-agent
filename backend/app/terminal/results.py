"""One factual result contract for terminal tasks; model text is interpretation only."""


def result_contract(task, outcome=None):
    status = task["status"]
    records = task.get("steps") or []
    plan = task.get("plan")
    successful = sum(r["status"] == "completed" for r in records)
    failed = any(r["status"] == "failed" for r in records)
    execution = (
        "failed"
        if failed
        else "interrupted"
        if status in {"cancelled", "interrupted"} and records
        else "succeeded"
        if records and successful == len(records) and plan and len(records) == len(plan["steps"])
        else "running"
        if status in {"running", "cancelling"}
        else "not_started"
    )
    stage = (
        "planning"
        if not plan
        else "confirmation"
        if status in {"awaiting_confirmation", "expired"}
        else "execution"
        if execution != "not_started"
        else "ready"
    )
    value = outcome or task.get("outcome")
    if not value:
        value = (
            "planning_failed"
            if status == "failed" and not records
            else "execution_failed"
            if status == "failed"
            else status
            if status in {"cancelled", "interrupted", "expired"}
            else "command_succeeded"
            if status == "completed"
            else "pending"
        )
    verification = (
        "passed"
        if value in {"target_verified", "observation_verified"}
        else "failed"
        if value == "verification_failed"
        else "not_performed"
    )
    # Never present a model summary as evidence of successful execution or verification.
    if status in {"failed", "cancelled", "interrupted", "expired"}:
        text = task.get("error") or {
            "cancelled": "任务已取消。",
            "interrupted": "服务中断，未自动重放。",
            "expired": "确认已过期。",
        }.get(status, "任务失败。")
        if value == "verification_failed" and task.get("digest"):
            text = task["digest"]
    elif status == "completed":
        text = (
            task.get("digest") or "命令已正常返回；未配置目标效果验证，不能据此保证业务目标完成。"
        )
    else:
        text = {
            "planning": "正在生成计划，尚未执行。",
            "awaiting_confirmation": "计划已生成，等待确认，尚未执行。",
            "queued": "计划已确认，等待执行。",
            "running": "正在执行。",
            "cancelling": "正在停止任务。",
        }.get(status, status)
    return {
        "schema_version": 1,
        "stage": stage,
        "planning": "succeeded" if plan else "failed" if status == "failed" else "pending",
        "execution": execution,
        "verification": verification,
        "outcome": value,
        "message": text,
        "completed_steps": successful,
        "planned_steps": len(plan["steps"]) if plan else 0,
        "interpretation": task.get("summary")
        if status == "completed" and not task.get("digest")
        else None,
    }
