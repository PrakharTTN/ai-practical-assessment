"""RAG ingestion and retrieval against the real knowledge pack.

Uses the real local embedding model and a temporary Chroma index, so the developer's
``data/chroma`` index is never touched. The first run downloads the model (network needed).
"""

import pytest

from app.config import settings
from app.services.rag.ingest import ingest
from app.services.rag.retriever import KnowledgeBaseUnavailableError, retrieve


@pytest.fixture(scope="module")
def kb_index(tmp_path_factory):
    """Build the index once per module in a temp directory and point settings at it."""
    index_dir = tmp_path_factory.mktemp("chroma")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(settings, "chroma_path", str(index_dir))
        ingest(chroma_path=index_dir)
        yield index_dir


def _sources(result) -> set[str]:
    return {c.source for c in result.chunks}


# --- Ingestion --------------------------------------------------------------


def test_ingest_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "chroma_path", str(tmp_path))
    first = ingest(chroma_path=tmp_path)
    second = ingest(chroma_path=tmp_path)
    assert first.rebuilt is True
    assert second.rebuilt is False
    assert second.fingerprint == first.fingerprint
    assert first.document_count == 9
    assert first.chunk_count == second.chunk_count == 12


def test_ingest_force_rebuilds(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "chroma_path", str(tmp_path))
    ingest(chroma_path=tmp_path)
    forced = ingest(chroma_path=tmp_path, force=True)
    assert forced.rebuilt is True


def test_retrieval_without_index_is_reported_not_faked(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "chroma_path", str(tmp_path / "empty"))
    with pytest.raises(KnowledgeBaseUnavailableError):
        retrieve("What is the P1 response target?")


# --- Successful retrieval ---------------------------------------------------


@pytest.mark.parametrize(
    ("question", "expected_source"),
    [
        ("What is the illustrative P1 response target?", "02_priority_and_sla.md"),
        ("What is the difference between a public comment and an internal note?", "04_comments_and_handover.md"),
        ("Which fictional plan includes advanced access controls?", "09_fictional_products.md"),
        ("What should happen before creating a possible duplicate?", "05_ticket_creation_and_triage.md"),
        ("What should the assistant do if a tool times out?", "06_troubleshooting.md"),
    ],
)
def test_policy_questions_retrieve_their_source(kb_index, question, expected_source):
    result = retrieve(question)
    assert result.grounded, f"no evidence above threshold for: {question}"
    assert expected_source in _sources(result), _sources(result)


def test_results_are_ordered_best_first_and_capped_by_top_k(kb_index):
    result = retrieve("What is the illustrative P1 response target?", top_k=3, min_score=-1.0)
    scores = [c.score for c in result.chunks]
    assert len(scores) == 3
    assert scores == sorted(scores, reverse=True)


def test_evidence_carries_source_and_section(kb_index):
    result = retrieve("What is the illustrative P1 response target?")
    top = result.chunks[0]
    assert top.source == "02_priority_and_sla.md"
    assert top.section == "Priority and Illustrative SLA Policy"
    assert "P1 Critical" in top.text


# --- Unsuccessful retrieval -------------------------------------------------


def test_off_topic_question_is_not_grounded(kb_index):
    result = retrieve("What is the weather in Paris?")
    assert result.grounded is False
    assert result.chunks == []


def test_threshold_removes_weak_matches(kb_index):
    result = retrieve("What is the illustrative P1 response target?", min_score=0.99)
    assert result.grounded is False


def test_empty_query_is_not_grounded(kb_index):
    result = retrieve("   ")
    assert result.grounded is False
    assert result.chunks == []
