"""POST /api/assistant/ask: auth, evidence, and each answer outcome. Real index, fake model."""

import uuid

import pytest

from app.config import settings
from app.services.assistant import ask as ask_module
from app.services.assistant import grounded_answer
from app.services.assistant.gemini_client import LLMUnavailableError

URL = "/api/assistant/ask"
VISIBILITY_QUESTION = "A user says they can't see their ticket. What should I check?"
GROUNDED_REPLY = (
    '{"status": "grounded", "answer": "Check account, membership and filters.", '
    '"citations": ["06_troubleshooting.md:1"]}'
)


class FakeLLM:
    def __init__(self, reply=None, error=None):
        self._reply, self._error = reply, error
        self.calls = 0

    def generate(self, *, system_instruction, prompt, response_schema):
        self.calls += 1
        if self._error:
            raise self._error
        return self._reply


@pytest.fixture
def configured_llm(monkeypatch):
    """Pretend a key is configured and let a test choose what the model returns."""
    monkeypatch.setattr(settings, "gemini_api_key", "test-key-not-real")

    def install(llm: FakeLLM) -> FakeLLM:
        monkeypatch.setattr(grounded_answer, "get_default_client", lambda: llm)
        monkeypatch.setattr(ask_module, "get_default_client", lambda: llm)
        return llm

    return install


def ask(client, headers, question):
    return client.post(URL, json={"question": question}, headers=headers)


def test_a_name_lists_matching_people_without_searching(client, admin_headers, monkeypatch):
    def must_not_search(_question):
        raise AssertionError("choosing a person must not search the knowledge base")

    monkeypatch.setattr("app.services.assistant.ask.retrieve", must_not_search)
    token = uuid.uuid4().hex[:8]
    emails = []
    for label in ("adams", "baker", "carter"):
        email = f"{token}.{label}@example.com"
        created = client.post(
            "/api/users",
            headers=admin_headers,
            json={"name": f"John {token}", "email": email, "password": "secure1", "role": "agent"},
        )
        assert created.status_code == 201, created.text
        emails.append(email)

    body = ask(client, admin_headers, f"John {token}").json()
    assert body["evidence"] == []
    assert body["answer"]["status"] == "chat"
    assert body["answer"]["citations"] == []
    assert "3 people" in body["answer"]["answer"]
    assert [person["email"] for person in body["choices"]] == emails

    one = ask(client, admin_headers, emails[0]).json()
    assert [person["email"] for person in one["choices"]] == [emails[0]]


def test_greeting_is_answered_without_searching_or_calling_the_model(client, admin_headers, monkeypatch):
    def must_not_search(_question):
        raise AssertionError("a greeting must not search the knowledge base")

    monkeypatch.setattr("app.services.assistant.ask.retrieve", must_not_search)
    body = ask(client, admin_headers, "Hi").json()

    assert body["evidence"] == []
    assert body["answer_error"] is None
    assert body["answer"]["status"] == "chat"
    assert body["answer"]["citations"] == []
    assert "support desk" in body["answer"]["answer"]
    assert ".md" not in body["answer"]["answer"]


def test_requires_authentication(client, kb_index):
    assert client.post(URL, json={"question": "hello"}).status_code == 401


def test_any_authenticated_user_can_ask(client, agent_headers, kb_index, monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "")
    assert ask(client, agent_headers, VISIBILITY_QUESTION).status_code == 200


@pytest.mark.parametrize("question", ["", "   ", "x" * 1001])
def test_invalid_question_is_rejected(client, admin_headers, kb_index, question):
    response = ask(client, admin_headers, question)
    assert response.status_code == 422
    assert response.json()["error"] == "validation_error"
    assert "question" in response.json()["details"]


def test_without_a_gemini_key_evidence_is_returned_and_answer_is_explained(
    client, admin_headers, kb_index, monkeypatch
):
    monkeypatch.setattr(settings, "gemini_api_key", "")
    body = ask(client, admin_headers, VISIBILITY_QUESTION).json()

    assert body["evidence_found"] is True
    assert body["answer"] is None
    assert body["answer_error"] == "llm_not_configured"
    assert body["retrieval"] == {"mode": "hybrid", "top_k": 6, "min_score": 0.2}
    top = body["evidence"][0]
    assert top["chunk_id"] == "06_troubleshooting.md:1"
    assert set(top) == {"chunk_id", "source", "section", "text", "score", "keyword_score"}


def test_grounded_answer_is_returned_with_validated_citations(
    client, admin_headers, kb_index, configured_llm
):
    configured_llm(FakeLLM(reply=GROUNDED_REPLY))
    body = ask(client, admin_headers, VISIBILITY_QUESTION).json()

    assert body["answer_error"] is None
    assert body["answer"] == {
        "status": "grounded",
        "answer": "Check account, membership and filters.",
        "citations": ["06_troubleshooting.md:1"],
        "reason": None,
    }
    assert "06_troubleshooting.md:1" in [e["chunk_id"] for e in body["evidence"]]


def test_fabricated_citation_is_replaced_by_an_abstention(
    client, admin_headers, kb_index, configured_llm
):
    configured_llm(
        FakeLLM(reply='{"status": "grounded", "answer": "Made up.", "citations": ["99_invented.md:0"]}')
    )
    body = ask(client, admin_headers, VISIBILITY_QUESTION).json()

    assert body["answer"]["status"] == "insufficient"
    assert body["answer"]["reason"] == "invalid_citation"
    assert body["answer"]["citations"] == []
    assert "Made up" not in body["answer"]["answer"]


def test_off_topic_question_returns_no_evidence_and_never_calls_the_model(
    client, admin_headers, kb_index, configured_llm
):
    llm = configured_llm(FakeLLM(reply=GROUNDED_REPLY))
    body = ask(client, admin_headers, "What is the weather in Paris?").json()

    assert llm.calls == 0
    assert body["evidence_found"] is False
    assert body["evidence"] == []
    assert body["answer"]["status"] == "insufficient"
    assert body["answer"]["reason"] == "no_evidence"


def test_off_topic_question_needs_no_gemini_key(client, admin_headers, kb_index, monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "")
    body = ask(client, admin_headers, "What is the weather in Paris?").json()

    assert body["answer_error"] is None
    assert body["answer"]["reason"] == "no_evidence"


def test_model_outage_still_returns_the_evidence(client, admin_headers, kb_index, configured_llm):
    configured_llm(FakeLLM(error=LLMUnavailableError("Gemini API returned HTTP 503")))
    response = ask(client, admin_headers, VISIBILITY_QUESTION)

    assert response.status_code == 200
    body = response.json()
    assert body["answer"] is None
    assert body["answer_error"] == "llm_unavailable"
    assert body["evidence_found"] is True


def test_malformed_model_reply_is_reported_not_shown(client, admin_headers, kb_index, configured_llm):
    configured_llm(FakeLLM(reply="Sure! Here is the answer in prose."))
    body = ask(client, admin_headers, VISIBILITY_QUESTION).json()

    assert body["answer"] is None
    assert body["answer_error"] == "malformed_response"
    assert "Sure!" not in str(body)


def test_missing_index_is_a_503_not_a_crash(client, admin_headers, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "chroma_path", str(tmp_path))
    response = ask(client, admin_headers, VISIBILITY_QUESTION)

    assert response.status_code == 503
    assert response.json()["error"] == "knowledge_base_unavailable"
