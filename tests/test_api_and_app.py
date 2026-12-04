from pathlib import Path

from fastapi.testclient import TestClient

from email_agent.api import app, get_llm
from tests.fakes import POINTS, BrokenLLM, FakeLLM


def client_with(llm) -> TestClient:
    app.dependency_overrides[get_llm] = lambda: llm
    return TestClient(app)


def test_health():
    assert client_with(FakeLLM()).get("/health").json()["status"] == "ok"


def test_generate_returns_emails_with_reports():
    response = client_with(FakeLLM()).post("/generate", json={
        "purpose": "Ask Sarah for a budget meeting", "points": POINTS,
        "recipient_name": "Sarah", "variations": 2})
    assert response.status_code == 200
    data = response.json()
    assert len(data["emails"]) == 2
    first = data["emails"][0]
    assert first["report"]["passed"] and first["subject"] and first["mailto"]
    assert {"status", "points"} <= set(first["report"]["checks"][0])


def test_invalid_request_is_rejected():
    response = client_with(FakeLLM()).post("/generate", json={"purpose": "x", "tone": "angry"})
    assert response.status_code == 422


def test_provider_failure_is_a_502():
    response = client_with(BrokenLLM("writer")).post("/generate",
                                                     json={"purpose": "Ask for a meeting"})
    assert response.status_code == 502
    app.dependency_overrides.clear()


def test_ui_renders_results_without_errors(monkeypatch):
    from streamlit.testing.v1 import AppTest

    from email_agent.agent import EmailAgent
    from email_agent.models import EmailRequest

    monkeypatch.setenv("OLLAMA_MODEL", "fake")
    app_file = Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py"
    at = AppTest.from_file(str(app_file), default_timeout=60)
    at.run()
    assert not at.exception
    at.session_state["result"] = EmailAgent(FakeLLM()).run(EmailRequest(
        purpose="Ask Sarah for a budget meeting", points=POINTS, recipient_name="Sarah"))
    at.run()
    assert not at.exception
    rendered = " ".join(m.value for m in at.markdown)
    assert "mail-card" in rendered and "Score:" in rendered
    assert len(at.code) == 4  # subject + message for each of the 2 variations
