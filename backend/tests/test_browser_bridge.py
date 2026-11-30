import pytest
from fastapi.testclient import TestClient

from app.browser_bridge import BrowserBridge, Snapshot, target_url
from app.config import Settings
from app.main import create_app
from tests.test_chat_api import FakeModel

ORIGIN = "chrome-extension://" + "a" * 32


def client(tmp_path):
    return TestClient(
        create_app(
            Settings(
                _env_file=None,
                data_dir=tmp_path,
                db_path=tmp_path / "test.db",
                lancedb_dir=tmp_path / "lance",
                llm_model="test:local",
            ),
            FakeModel(),
        ),
        base_url="http://127.0.0.1",
        headers={"Origin": "http://127.0.0.1:8000"},
    )


def pair(c):
    code = c.post("/api/browser/pairing").json()["code"]
    res = c.post("/api/browser/bridge/pair", headers={"Origin": ORIGIN}, json={"code": code})
    assert res.status_code == 200
    return {"Origin": ORIGIN, "Authorization": "Bearer " + res.json()["token"]}


@pytest.mark.parametrize(
    "url",
    [
        "file:///tmp/test",
        "javascript:alert(1)",
        "https://name:password@example.com",
        "https://example.com/?access_token=x",
        "https://example.com/#token=x",
        "https://example.com/logout",
        "https://example.com:bad/",
        "https://example.com\\@evil.com/",
    ],
)
def test_bad_urls(url):
    with pytest.raises(ValueError):
        target_url(url)


def test_ephemeral_pairing_and_ttl():
    now = [100]
    b = BrowserBridge(clock=lambda: now[0])
    code = b.pairing()["code"]
    now[0] += 301
    with pytest.raises(PermissionError):
        b.pair(ORIGIN, code)
    code = b.pairing()["code"]
    for _ in range(5):
        with pytest.raises(PermissionError):
            b.pair(ORIGIN, "00000000")
    with pytest.raises(PermissionError):
        b.pair(ORIGIN, code)
    code = b.pairing()["code"]
    token = b.pair(ORIGIN, code)["token"]
    b.authorize(ORIGIN, "Bearer " + token)
    j = b.create("https://example.com/a?x=1")
    b.claim(j["id"])
    with pytest.raises(ValueError):
        b.claim(j["id"])
    now[0] += 121
    assert b.get(j["id"])["status"] == "expired"
    now[0] += 500
    b.prune()
    assert not b.jobs
    b.reset()
    with pytest.raises(PermissionError):
        b.authorize(ORIGIN, "Bearer " + token)


def test_capacity_and_disconnect():
    b = BrowserBridge()
    b.pair(ORIGIN, b.pairing()["code"])
    for _ in range(20):
        b.create("http://localhost:5173/")
    with pytest.raises(ValueError):
        b.create("https://example.com/")
    b.reset()
    assert not b.jobs and not b.status()["connected"]
    with pytest.raises(ValueError):
        b.create("https://example.com/")


def test_api_pair_scoped_cors_and_auth(tmp_path):
    with client(tmp_path) as c:
        assert c.post("/api/browser/jobs", json={"url": "https://example.com"}).status_code == 409
        assert c.post("/api/browser/pairing", headers={"Origin": ORIGIN}).status_code == 403
        assert c.get("/api/chats", headers={"Origin": ORIGIN}).status_code == 403
        assert (
            c.post(
                "/api/browser/bridge/pair",
                headers={"Origin": "https://evil.test"},
                json={"code": "00000000"},
            ).status_code
            == 403
        )
        assert (
            c.options(
                "/api/browser/bridge/next",
                headers={"Origin": ORIGIN, "Access-Control-Request-Headers": "Authorization"},
            ).status_code
            == 204
        )
        headers = pair(c)
        assert c.get("/api/browser/status").json()["connected"]
        assert "token" not in c.get("/api/browser/status").json()
        assert c.get("/api/browser/bridge/next", headers={"Origin": ""}).status_code == 401
        assert (
            c.get(
                "/api/browser/bridge/next",
                headers={**headers, "Origin": "chrome-extension://" + "b" * 32},
            ).status_code
            == 401
        )
        c.delete("/api/browser/session")
        assert c.get("/api/browser/bridge/next", headers=headers).status_code == 401


def test_open_claim_snapshot_analyze_revoke(tmp_path):
    with client(tmp_path) as c:
        h = pair(c)
        key = c.post("/api/browser/jobs", json={"url": "https://example.com/page?x=1"}).json()["id"]
        assert c.get("/api/browser/bridge/next", headers=h).json()["job"]["id"] == key
        assert c.post("/api/browser/bridge/jobs/" + key + "/claim", headers=h).status_code == 200
        assert c.post("/api/browser/bridge/jobs/" + key + "/claim", headers=h).status_code == 409
        snap = {
            "title": "Test",
            "url": "https://example.com/page?token=private#secret",
            "text": "Contact user@example.com token=secret-value",
            "captured_at": "2026-11-30T00:00:00Z",
            "elements": [{"role": "link", "name": "hello", "href": "https://example.com/?token=x"}],
        }
        res = c.post(
            "/api/browser/bridge/jobs/" + key + "/result",
            headers=h,
            json={"status": "completed", "snapshot": {**snap, "url": "https://evil.test"}},
        )
        assert res.status_code == 409
        result = c.post(
            "/api/browser/bridge/jobs/" + key + "/result",
            headers=h,
            json={"status": "completed", "snapshot": snap},
        ).json()
        assert result["snapshot"]["url"] == "https://example.com/page"
        assert "secret-value" not in result["snapshot"]["text"]
        assert result["snapshot"]["elements"][0]["href"] == "https://example.com/"
        assert "private" not in c.get("/api/browser/jobs").text
        analyzed = c.post("/api/browser/jobs/" + key + "/analyze")
        assert analyzed.status_code == 200
        assert c.get("/api/chats").json()["conversations"] == []
        assert c.get("/api/browser/jobs").headers["Cache-Control"] == "no-store"
        c.delete("/api/browser/session")
        assert c.get("/api/browser/jobs").json()["jobs"] == []
        assert c.post("/api/browser/jobs/" + key + "/analyze").status_code == 404


def test_empty_payload_and_retry_after_auth(tmp_path):
    with client(tmp_path) as c:
        h = pair(c)
        key = c.post("/api/browser/jobs", json={"url": "http://localhost:5173/"}).json()["id"]
        c.post("/api/browser/bridge/jobs/" + key + "/claim", headers=h)
        path = "/api/browser/bridge/jobs/" + key + "/result"
        assert c.post(path, headers=h, json={"status": "completed"}).status_code == 409
        assert (
            c.post(path, headers=h, json={"status": "awaiting_user", "error": "private"}).json()[
                "status"
            ]
            == "awaiting_user"
        )
        snap = {
            "title": "ok",
            "url": "http://localhost:5173/",
            "text": "loaded",
            "captured_at": "now",
        }
        assert (
            c.post(path, headers=h, json={"status": "completed", "snapshot": snap}).json()["status"]
            == "completed"
        )
        assert (
            c.post(path, headers=h, json={"status": "completed", "snapshot": snap}).status_code
            == 409
        )


def test_pairing_survives_service_restart_not_jobs(tmp_path):
    with client(tmp_path) as c:
        h = pair(c)
        key = c.post("/api/browser/jobs", json={"url": "https://example.com"}).json()["id"]
    with client(tmp_path) as c:
        assert c.get("/api/browser/status").json()["paired"]
        assert not c.get("/api/browser/status").json()["connected"]
        assert c.get("/api/browser/bridge/next", headers=h).status_code == 200
        assert c.get("/api/browser/jobs").json()["jobs"] == []
        assert c.post("/api/browser/bridge/jobs/" + key + "/claim", headers=h).status_code == 404
        saved = c.app.state.browser.store.load()
        assert h["Authorization"].split()[1] not in str(saved)
        c.delete("/api/browser/session")
    with client(tmp_path) as c:
        assert c.get("/api/browser/bridge/next", headers=h).status_code == 401


def test_permission_wait_then_claim(tmp_path):
    with client(tmp_path) as c:
        h = pair(c)
        key = c.post("/api/browser/jobs", json={"url": "https://example.com"}).json()["id"]
        assert (
            c.post("/api/browser/bridge/jobs/" + key + "/permission", headers=h).status_code == 200
        )
        next = c.get("/api/browser/bridge/next", headers=h).json()
        assert next["job"] is None and next["waiting"][0]["status"] == "awaiting_permission"
        assert c.post("/api/browser/bridge/jobs/" + key + "/claim", headers=h).status_code == 200
        assert c.post("/api/browser/bridge/jobs/" + key + "/claim", headers=h).status_code == 409


def test_websocket_auth_no_token_query_and_revoke(tmp_path):
    with client(tmp_path) as c:
        h = pair(c)
        with c.websocket_connect("ws://127.0.0.1/api/browser/bridge/socket", headers={"Origin": ORIGIN}) as ws:
            ws.send_json({"token": h["Authorization"].split()[1]})
            assert ws.receive_json()["job"] is None
            key = c.post("/api/browser/jobs", json={"url": "https://example.com"}).json()["id"]
            ws.send_text("ping")
            assert ws.receive_json()["job"]["id"] == key
        c.delete("/api/browser/session")
        from starlette.websockets import WebSocketDisconnect

        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect("ws://127.0.0.1/api/browser/bridge/socket", headers={"Origin": ORIGIN}):
                pass


def test_limits_validation():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Snapshot(title="x", url="https://example.com", text="x" * 20001, captured_at="now")
