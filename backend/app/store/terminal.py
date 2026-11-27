"""Durable immutable plans and one-shot confirmation."""

import json
import uuid
from datetime import datetime, timedelta, timezone

from app.store.chats import now
from app.terminal.catalog import digest

TERMINAL = {"completed", "failed", "cancelled", "interrupted", "expired"}
ACTIVE_TERMINAL = {"planning", "awaiting_confirmation", "queued", "running", "cancelling"}


class TerminalRepository:
    def __init__(self, conn):
        self.conn = conn

    def new_conversation(self, title=""):
        key = uuid.uuid4().hex
        with self.conn:
            self.conn.execute(
                "INSERT INTO terminal_conversations (conversation_id,title,created_at) VALUES (?,?,?)",
                (key, title, now()),
            )
        return key

    def current_conversation(self):
        row = self.conn.execute(
            "SELECT conversation_id FROM terminal_conversations ORDER BY created_at DESC, rowid DESC LIMIT 1"
        ).fetchone()
        return row[0] if row else self.new_conversation()

    def conversations(self, limit=30):
        """Conversation list for the sidebar: custom title or first request, newest first."""
        rows = self.conn.execute(
            """
            SELECT c.conversation_id, c.title, c.created_at,
                   (SELECT count(*) FROM terminal_tasks t
                    WHERE t.conversation_id = c.conversation_id) AS task_count,
                   (SELECT max(t.updated_at) FROM terminal_tasks t
                    WHERE t.conversation_id = c.conversation_id) AS updated_at,
                   (SELECT t.instruction FROM terminal_tasks t
                    WHERE t.conversation_id = c.conversation_id
                    ORDER BY t.created_at LIMIT 1) AS first_instruction
            FROM terminal_conversations c
            ORDER BY coalesce(updated_at, c.created_at) DESC, c.rowid DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        items = []
        for row in rows:
            text = (row["first_instruction"] or "").strip().replace("\n", " ")
            derived = text[:24] + ("…" if len(text) > 24 else "") if text else "新对话"
            items.append(
                {
                    "conversation_id": row["conversation_id"],
                    "title": (row["title"] or "").strip() or derived,
                    "task_count": row["task_count"],
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"] or row["created_at"],
                }
            )
        return items

    def has_conversation(self, key):
        return (
            self.conn.execute(
                "SELECT 1 FROM terminal_conversations WHERE conversation_id=?", (key,)
            ).fetchone()
            is not None
        )

    def rename_conversation(self, key, title):
        if not self.has_conversation(key):
            raise KeyError(key)
        with self.conn:
            self.conn.execute(
                "UPDATE terminal_conversations SET title=? WHERE conversation_id=?",
                (title, key),
            )

    def delete_conversation(self, key):
        if not self.has_conversation(key):
            raise KeyError(key)
        active = self.conn.execute(
            "SELECT count(*) FROM terminal_tasks WHERE conversation_id=? AND status IN (?,?,?,?,?)",
            (key, *ACTIVE_TERMINAL),
        ).fetchone()[0]
        if active:
            raise ValueError("有待处理或执行中的任务，请先取消后再删除")
        with self.conn:
            task_ids = [
                row[0]
                for row in self.conn.execute(
                    "SELECT task_id FROM terminal_tasks WHERE conversation_id=?", (key,)
                )
            ]
            if task_ids:
                self.conn.executemany(
                    "DELETE FROM terminal_steps WHERE task_id=?",
                    [(task_id,) for task_id in task_ids],
                )
                self.conn.execute("DELETE FROM terminal_tasks WHERE conversation_id=?", (key,))
            self.conn.execute("DELETE FROM terminal_conversations WHERE conversation_id=?", (key,))

    def create(self, instruction, model, relative, conversation_id=None):
        key = uuid.uuid4().hex
        with self.conn:
            count = self.conn.execute(
                "SELECT count(*) FROM terminal_tasks WHERE status NOT IN ('completed','failed','cancelled','interrupted','expired')"
            ).fetchone()[0]
            if count >= 16:
                raise ValueError("AI终端任务已达16个，请取消等待任务")
            self.conn.execute(
                "INSERT INTO terminal_tasks (task_id,instruction,model,relative_dir,status,created_at,updated_at,conversation_id) VALUES (?,?,?,?,?,?,?,?)",
                (key, instruction, model, relative, "planning", now(), now(), conversation_id),
            )
        return self.get(key)

    def expire(self):
        with self.conn:
            self.conn.execute(
                "UPDATE terminal_tasks SET status='expired',error='确认已过期，请重新规划',updated_at=? WHERE status='awaiting_confirmation' AND expires_at<=?",
                (now(), now()),
            )

    def get(self, key):
        self.expire()
        row = self.conn.execute("SELECT * FROM terminal_tasks WHERE task_id=?", (key,)).fetchone()
        if not row:
            return None
        task = dict(row)
        task["plan"] = json.loads(task["plan"]) if task["plan"] else None
        task["steps"] = [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM terminal_steps WHERE task_id=? ORDER BY step_index", (key,)
            )
        ]
        for step in task["steps"]:
            step["facts"] = json.loads(step["facts"]) if step.get("facts") else None
        from app.terminal.results import result_contract

        task["result"] = result_contract(task)
        return task

    def list(self, limit, offset):
        self.expire()
        return [
            dict(r)
            for r in self.conn.execute(
                "SELECT task_id,instruction,status,error,created_at FROM terminal_tasks ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (limit, offset),
            )
        ]

    def transcript(self, limit, conversation_id=None):
        """Chronological recent tasks for a single console transcript view."""
        self.expire()
        if conversation_id:
            keys = [
                row[0]
                for row in self.conn.execute(
                    "SELECT task_id FROM terminal_tasks WHERE conversation_id=? "
                    "ORDER BY created_at DESC, rowid DESC LIMIT ?",
                    (conversation_id, limit),
                )
            ]
        else:
            keys = [
                row[0]
                for row in self.conn.execute(
                    "SELECT task_id FROM terminal_tasks ORDER BY created_at DESC, rowid DESC LIMIT ?",
                    (limit,),
                )
            ]
        return [self.get(key) for key in reversed(keys)]

    def next(self, status):
        self.expire()
        row = self.conn.execute(
            "SELECT task_id FROM terminal_tasks WHERE status=? ORDER BY created_at LIMIT 1",
            (status,),
        ).fetchone()
        return self.get(row[0]) if row else None

    def save_plan(self, key, plan):
        expiry = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()
        with self.conn:
            self.conn.execute(
                "UPDATE terminal_tasks SET plan=?,plan_hash=?,expires_at=?,status='awaiting_confirmation',updated_at=? WHERE task_id=? AND status='planning'",
                (json.dumps(plan, ensure_ascii=False), digest(plan), expiry, now(), key),
            )

    def confirm(self, key, expected_hash, approval=None):
        task = self.get(key)
        if task is None:
            raise KeyError(key)
        if not task["plan_hash"] or expected_hash != task["plan_hash"]:
            raise ValueError("确认不对应当前计划")
        if (
            task["status"]
            in {
                "queued",
                "running",
                "completed",
                "failed",
                "cancelling",
                "interrupted",
                "cancelled",
            }
            and task["confirmed_at"]
        ):
            return task
        if task["status"] != "awaiting_confirmation":
            raise ValueError("计划不能确认或已过期")
        with self.conn:
            self.conn.execute(
                "UPDATE terminal_tasks SET status='queued',confirmed_at=?,updated_at=?,approval=? WHERE task_id=? AND status='awaiting_confirmation'",
                (now(), now(), json.dumps(approval or {}), key),
            )
        return self.get(key)

    def auto_confirm(self, key, approval=None):
        """Read-only plans may run without a click; recorded for audit."""
        with self.conn:
            self.conn.execute(
                "UPDATE terminal_tasks SET status='queued',confirmed_at=?,updated_at=?,approval=? WHERE task_id=? AND status='awaiting_confirmation'",
                (now(), now(), json.dumps(approval or {"auto_readonly": True}), key),
            )
        return self.get(key)

    def claim(self, key):
        with self.conn:
            r = self.conn.execute(
                "UPDATE terminal_tasks SET status='running',started_at=?,updated_at=? WHERE task_id=? AND status='queued'",
                (now(), now(), key),
            )
        return r.rowcount == 1

    def finish(self, key, status, error=None, summary="", digest=None, outcome=None):
        assert status in TERMINAL
        with self.conn:
            self.conn.execute(
                "UPDATE terminal_tasks SET status=?,error=?,summary=?,digest=?,outcome=?,finished_at=?,updated_at=? WHERE status NOT IN ('completed','failed','cancelled','interrupted','expired') AND task_id=?",
                (status, error, summary, digest, outcome, now(), now(), key),
            )

    def cancel(self, key):
        task = self.get(key)
        if task is None:
            raise KeyError(key)
        if task["status"] == "running":
            with self.conn:
                self.conn.execute(
                    "UPDATE terminal_tasks SET status='cancelling',updated_at=? WHERE task_id=?",
                    (now(), key),
                )
        elif task["status"] not in TERMINAL:
            self.finish(key, "cancelled")
        return self.get(key)

    def start_step(self, key, index):
        with self.conn:
            self.conn.execute(
                "INSERT INTO terminal_steps (task_id,step_index,status,started_at) VALUES (?,?,'running',?)",
                (key, index, now()),
            )

    def output(self, key, index, stdout, stderr):
        with self.conn:
            self.conn.execute(
                "UPDATE terminal_steps SET stdout=?,stderr=? WHERE task_id=? AND step_index=? AND status='running'",
                (stdout, stderr, key, index),
            )

    def save_facts(self, key, index, facts):
        with self.conn:
            self.conn.execute(
                "UPDATE terminal_steps SET facts=? WHERE task_id=? AND step_index=? AND status='running'",
                (json.dumps(facts, ensure_ascii=False), key, index),
            )

    def finish_step(self, key, index, status, exit_code=None, error=None):
        with self.conn:
            self.conn.execute(
                "UPDATE terminal_steps SET status=?,exit_code=?,error=?,finished_at=? WHERE task_id=? AND step_index=? AND status='running'",
                (status, exit_code, error, now(), key, index),
            )
