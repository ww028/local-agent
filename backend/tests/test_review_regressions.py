"""Regressions involving persisted state, tool evidence and original source text."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.agent import diagnostics
from app.agent.toolbox import Tools
from app.ingest.chunker import chunk_markdown
from app.main import create_app
from tests.test_chat_api import FakeModel, events
from tests.test_jobs import config, wait


def test_project_recall_and_source_deletion(tmp_path):
    app = create_app(config(tmp_path), FakeModel())
    with TestClient(app, base_url="http://127.0.0.1") as c:
        def turn(**options):
            return events(c.post("/api/chats/stream", json={"message": "palette", **options}))[0]

        a, b = [c.post("/api/memory/projects", json={"name": n}).json()["project_id"] for n in "AB"]
        first, second = turn(project_id=a), turn(project_id=a)
        data = dict(scope="project", project_id=a, kind="rule", topic="palette",
                    content="blue", source_message=first["message_id"], quote="hello")
        old = c.post("/api/memory/items", json=data).json()["memory_id"]
        proposal = app.state.memories.create({**data, "content": "green",
                                              "source_message": second["message_id"]}, "candidate")
        new = proposal["memory_id"]
        assert c.post(f"/api/memory/items/{new}/confirm",
                      json={"expected_revision": 1, "replace_id": old}).is_success
        path = "/api/chats/" + first["conversation_id"]
        preview = c.delete(path)
        assert preview.status_code == 409 and "1条" in preview.json()["detail"]
        assert c.delete(path + "?delete_memories=true").is_success
        assert app.state.memories.references([old, new])[0]["available"] is False
        assert turn(conversation_id=second["conversation_id"])["memory_ids"] == [new]
        assert turn(project_id=a)["memory_ids"] == [new]
        assert turn(project_id=b)["memory_ids"] == []
        assert turn()["memory_ids"] == []


@pytest.mark.asyncio
@pytest.mark.parametrize("length", [700, 6000, 6001])
async def test_whole_document_reads_original_source(length):
    marker = "payment: 42"
    text = "a"*510 + marker + "b"*(length-510-len(marker))
    chunks = chunk_markdown(text, chunk_size=600, overlap=120, document_id="a"*32)
    assert sum(marker in ch.text for ch in chunks) == 2
    doc = dict(document={"title":"receipt"}, content=text, chunks=[vars(ch) for ch in chunks])
    tool = Tools(SimpleNamespace(preview=lambda _: doc))
    args = {"document_id":"a"*32}
    whole = await tool.run("read_document", args)
    assert whole["content"] == text[:6000] and whole["truncated"] == (length > 6000)
    part = await tool.run("read_document", {**args, "chunk_id":chunks[1].chunk_id})
    assert part["content"] == chunks[1].text


@pytest.mark.parametrize(("lookups","status"), [([8092],"failed"), ([8091],"failed"),
                                                ([8092,8091,8093],"completed")])
def test_job_requires_evidence_for_each_requested_port(tmp_path, monkeypatch, lookups, status):
    async def lookup(port):
        return {"port": port, "listening": False}

    class Model(FakeModel):
        async def tool_chat(self, messages, **kwargs):
            if not any(m["role"] == "tool" for m in messages):
                return {"content":"","tool_calls":[{"function":{"name":"check_port",
                        "arguments":{"port":p}}} for p in lookups]}
            return {"content":"done"}

    monkeypatch.setattr(diagnostics, "check_port", lookup)
    with TestClient(create_app(config(tmp_path), Model()), base_url="http://127.0.0.1") as c:
        key = c.post("/api/jobs", json={"instruction":"检查端口8091、8093，限时5秒",
                                       "allow_diagnostics":True}).json()["job_id"]
        job = wait(c, key)
        assert job["status"] == status
        if status == "failed":
            assert "8093" in job["error"] and not job["result"]
