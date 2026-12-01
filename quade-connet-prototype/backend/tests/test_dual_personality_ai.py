import os
import tempfile
import uuid

os.environ["TESTING"] = "1"
_tmp_db = os.path.join(tempfile.gettempdir(), f"quade_test_dual_ai_{uuid.uuid4().hex[:8]}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db}"

import httpx
from fastapi.testclient import TestClient

from app.core.database import Base, SessionLocal, engine
from app.core.security import create_access_token, get_password_hash
from app.main import app
from app.models.user import User, UserRole

Base.metadata.create_all(bind=engine)
client = TestClient(app)


def _create_engineer_headers():
    db = SessionLocal()
    try:
        u = User(
            name="Alex Mercer",
            email=f"eng_{uuid.uuid4().hex[:6]}@quade.test",
            phone=f"+1555{uuid.uuid4().hex[:7]}",
            password_hash=get_password_hash("TestPass123!"),
            role=UserRole.ENGINEER,
            is_verified=True,
            is_active=True,
        )
        db.add(u)
        db.commit()
        db.refresh(u)
        token = create_access_token(data={"sub": u.id, "role": u.role.value})
        return {"Authorization": f"Bearer {token}"}
    finally:
        db.close()


def test_dual_personality_real_llm_routing_and_memory(monkeypatch):
    headers = _create_engineer_headers()
    captured_payloads = []

    class FakeResponse:
        def __init__(self, content: str):
            self._content = content

        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": self._content}}]}

    async def fake_post(self, url, headers=None, json=None, **kwargs):
        captured_payloads.append({"url": url, "json": json})
        user_msg = json["messages"][-1]["content"].lower()
        if "motivational quote" in user_msg:
            return FakeResponse("“Quality means doing it right when no one is looking.” — Henry Ford")
        if "hello" in user_msg:
            return FakeResponse("Hey Alex! Great to chat with you — what are we drafting today?")
        return FakeResponse(
            "Per Blum & Hafele Manual [Citation: Blum & Hafele Millwork Hardware Engineering Manual (v4.0) · HW-MAN §1.1 Page 4], use 35mm cup bore and 22.5mm edge setback."
        )

    monkeypatch.setenv("VLLM_BASE_URL", "http://mock-vllm:8001/v1/chat/completions")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

    # 1. Friendly greeting -> skips RAG, calls real LLM
    res_hi = client.post("/api/v1/ai/chat", headers=headers, json={"question": "hello"})
    assert res_hi.status_code == 200, res_hi.text
    hi_data = res_hi.json()
    assert hi_data["is_technical"] is False
    assert hi_data["intent_mode"] == "friendly_chat"
    assert hi_data["citations"] == []
    assert hi_data["live_inference_connected"] is True
    assert "alex" in hi_data["answer"].lower()

    # 2. Motivational quote -> skips RAG (no millwork SOPs), returns dynamic quote & receives history
    res_quote = client.post(
        "/api/v1/ai/chat",
        headers=headers,
        json={
            "question": "give me a motivational quote",
            "history": [
                {"role": "user", "content": "hello"},
                {"role": "assistant", "content": hi_data["answer"]},
            ],
        },
    )
    assert res_quote.status_code == 200, res_quote.text
    q_data = res_quote.json()
    assert q_data["is_technical"] is False
    assert q_data["intent_mode"] == "friendly_chat"
    assert q_data["citations"] == []
    assert "henry ford" in q_data["answer"].lower()
    # Verify system prompt + 2 history turns + current user message = 4 messages sent to LLM
    assert len(captured_payloads[-1]["json"]["messages"]) == 4

    # 3. Technical query -> triggers BAAI/bge-m3 RAG + real LLM with citations
    res_tech = client.post(
        "/api/v1/ai/chat",
        headers=headers,
        json={"question": "What is the Blum hinge clearance?"},
    )
    assert res_tech.status_code == 200, res_tech.text
    t_data = res_tech.json()
    assert t_data["is_technical"] is True
    assert t_data["intent_mode"] == "technical_rag"
    assert len(t_data["citations"]) >= 1
    assert "35mm" in t_data["answer"]


def test_real_llm_offline_reports_honest_error(monkeypatch):
    headers = _create_engineer_headers()

    async def failing_post(self, url, headers=None, json=None, **kwargs):
        raise httpx.ConnectError("Connection refused")

    monkeypatch.setenv("VLLM_BASE_URL", "http://127.0.0.1:9999/v1/chat/completions")
    monkeypatch.setattr(httpx.AsyncClient, "post", failing_post)

    res = client.post("/api/v1/ai/chat", headers=headers, json={"question": "hello"})
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["inference_provider"] == "llm_offline"
    assert data["live_inference_connected"] is False
    assert "unable to connect to the ai server" in data["answer"].lower()
