"""Real subprocess + public API lifecycle acceptance on an isolated running backend."""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

import httpx


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="http://127.0.0.1:8019")
    p.add_argument("--output", required=True)
    a = p.parse_args()
    report = []
    with httpx.Client(trust_env=False, timeout=120) as c:

        def wait(key, wanted):
            start = time.monotonic()
            while time.monotonic() - start < 100:
                r = c.get(a.base + "/api/terminal/" + key)
                r.raise_for_status()
                t = r.json()
                if t["status"] in wanted:
                    return t
                time.sleep(0.15)
            raise RuntimeError("task timeout")

        def submit(text, conv):
            r = c.post(
                a.base + "/api/terminal",
                json={"instruction": text, "conversation_id": conv},
            )
            r.raise_for_status()
            return r.json()["task_id"]

        def confirm(t):
            r = c.post(
                a.base + "/api/terminal/" + t["task_id"] + "/confirm",
                json={
                    "plan_hash": t["plan_hash"],
                    "risk_acknowledged": True,
                    "high_risk_acknowledged": True,
                    "network_acknowledged": True,
                },
            )
            r.raise_for_status()

        conv = c.post(a.base + "/api/terminal/conversation").json()["conversation_id"]
        child = subprocess.Popen(
            [
                sys.executable,
                "-u",
                "-c",
                "import socket,time,signal; signal.signal(signal.SIGTERM,signal.SIG_DFL); signal.pthread_sigmask(signal.SIG_UNBLOCK,{signal.SIGTERM}); s=socket.socket();s.bind(('127.0.0.1',0));s.listen();print(s.getsockname()[1],flush=True);time.sleep(180)",
            ],
            stdout=subprocess.PIPE,
            text=True,
        )
        try:
            port = int(child.stdout.readline())
            freechild = subprocess.Popen(
                [
                    sys.executable,
                    "-u",
                    "-c",
                    "import socket; s=socket.socket();s.bind(('127.0.0.1',0));print(s.getsockname()[1],flush=True)",
                ],
                stdout=subprocess.PIPE,
                text=True,
            )
            free = int(freechild.communicate()[0])
            key = submit(f"检查{free}和{port}端口是否占用", conv)
            t = wait(key, {"completed", "failed"})
            assert t["status"] == "completed", t
            assert (
                len(t["steps"]) == 2
                and t["steps"][0]["facts"]["listening"] is False
                and t["steps"][1]["facts"]["listening"] is True
            )
            assert t["result"]["verification"] == "passed"
            report.append(
                {"case": "mixed ports via real API/worker/subprocess", "passed": True}
            )
            key = submit(f"把{port}端口kill掉", conv)
            t = wait(key, {"awaiting_confirmation", "failed"})
            assert t["status"] == "awaiting_confirmation", t
            assert child.poll() is None and t["steps"] == []
            c.post(a.base + "/api/terminal/" + key + "/cancel").raise_for_status()
            assert wait(key, {"cancelled"})["status"] == "cancelled"
            assert child.poll() is None
            report.append(
                {"case": "cancel before confirm produces no signal", "passed": True}
            )
            key = submit(f"终止{port}端口服务", conv)
            t = wait(key, {"awaiting_confirmation", "failed"})
            assert t["status"] == "awaiting_confirmation", t
            confirm(t)
            t = wait(key, {"completed", "failed"})
            assert t["status"] == "completed", t
            child.wait(timeout=3)
            assert (
                t["result"]["execution"] == "succeeded"
                and t["result"]["verification"] == "passed"
            )
            report.append(
                {"case": "confirm TERM then verify listener removed", "passed": True}
            )
            key = submit(f"终止{port}端口服务", conv)
            t = wait(key, {"completed", "failed"})
            assert (
                t["status"] == "completed" and t["result"]["verification"] == "passed"
            )
            assert all(s["facts"]["listening"] is False for s in t["steps"])
            report.append(
                {"case": "no-target stop performs query only", "passed": True}
            )
            c.delete(a.base + "/api/terminal/conversations/" + conv).raise_for_status()
            assert all(
                x["conversation_id"] != conv
                for x in c.get(a.base + "/api/terminal/conversations").json()[
                    "conversations"
                ]
            )
            report.append(
                {
                    "case": "delete removes API conversation without replacement",
                    "passed": True,
                }
            )
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=3)
    Path(a.output).write_text(
        json.dumps(
            {
                "kind": "real isolated API/worker/subprocess, not browser",
                "cases": report,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    print(report)


if __name__ == "__main__":
    main()
