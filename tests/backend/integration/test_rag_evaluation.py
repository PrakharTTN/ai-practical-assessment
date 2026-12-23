"""Independent retrieval evaluation (see tests/backend/eval/rag_eval_dataset.json).

The retrieval threshold was calibrated on the pack's own 12 evaluation questions, so those cannot
measure it fairly. This dataset was written afterwards and retrieval was not tuned against it.

The numeric bounds below are REGRESSION GUARDS, set after the first measurement with about one
question of slack. They are not targets that were fixed in advance. Measured on first run
(24 answerable questions): dense-only hit@1 0.75 / hit@4 0.96 / MRR 0.85; hybrid 0.88 / 0.96 / 0.91.
"""

import re

import pytest

from app.config import resolve_repo_path, settings
from app.services.rag.ingest import load_documents
from tests.backend.rag_eval import CATEGORIES, load_dataset, run, summarize

CALIBRATION_FILE = "10_rag_evaluation_questions.md"


@pytest.fixture(scope="module")
def cases():
    return load_dataset()


@pytest.fixture(scope="module")
def hybrid_results(kb_index, cases):
    return run(cases, hybrid=True)


@pytest.fixture(scope="module")
def dense_results(kb_index, cases):
    return run(cases, hybrid=False)


# --- The dataset itself -----------------------------------------------------


def test_dataset_ids_are_unique_and_categories_valid(cases):
    ids = [c.id for c in cases]
    assert len(ids) == len(set(ids))
    assert {c.category for c in cases} <= set(CATEGORIES)


def test_dataset_covers_every_category(cases):
    assert {c.category for c in cases} == set(CATEGORIES)
    assert sum(c.category == "answerable" for c in cases) >= 20


def test_only_answerable_cases_have_expected_sources(cases):
    for case in cases:
        if case.category == "answerable":
            assert case.expected_sources, case.id
        else:
            assert case.expected_sources == (), case.id


def test_expected_sources_are_indexed_documents(cases):
    indexed = {d.name for d in load_documents(resolve_repo_path(settings.knowledge_base_dir))}
    for case in cases:
        assert set(case.expected_sources) <= indexed, case.id


def _normalize(question: str) -> str:
    question = re.sub(r"^\d+\.\s*", "", question.strip())  # leading "3. "
    question = re.sub(r"\s*\([^)]*\)\s*$", "", question)  # trailing "(Ticket Lifecycle)"
    return re.sub(r"\W+", " ", question).strip().lower()


def test_dataset_is_independent_of_the_calibration_questions(cases):
    path = resolve_repo_path(settings.knowledge_base_dir) / CALIBRATION_FILE
    calibration = {_normalize(line) for line in path.read_text().splitlines() if line.strip()}
    overlap = [c.id for c in cases if _normalize(c.question) in calibration]
    assert overlap == []


# --- Retrieval quality (regression guards) ----------------------------------


def test_hybrid_retrieval_finds_an_acceptable_source_for_most_answerable_questions(hybrid_results):
    stats = summarize(hybrid_results)["answerable"]
    assert stats["hit_at_k"] >= 0.90, stats


def test_hybrid_ranks_an_acceptable_source_first_most_of_the_time(hybrid_results):
    stats = summarize(hybrid_results)["answerable"]
    assert stats["hit_at_1"] >= 0.80, stats
    assert stats["mrr"] >= 0.85, stats


def test_hybrid_is_not_worse_than_dense_only(hybrid_results, dense_results):
    hybrid = summarize(hybrid_results)["answerable"]["mrr"]
    dense = summarize(dense_results)["answerable"]["mrr"]
    assert hybrid >= dense, (hybrid, dense)


def test_retrieval_alone_cannot_abstain_on_related_but_unanswerable_questions(hybrid_results):
    """Documents the known limit: abstention must be decided when the answer is generated.

    If this ever fails because retrieval starts abstaining on these, that is good news; update
    the test and the design notes. It exists so nobody mistakes the noise floor for an
    answerability check.
    """
    related = [r for r in hybrid_results if r.case.category == "unanswerable_related"]
    assert related
    assert all(r.grounded for r in related)
