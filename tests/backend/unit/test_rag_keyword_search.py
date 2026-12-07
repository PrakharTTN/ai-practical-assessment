"""Keyword ranking (BM25) and rank fusion. Pure Python, no model or database."""

from app.services.rag.keyword_search import Bm25Index, reciprocal_rank_fusion, tokenize


def test_tokenizer_keeps_codes_and_splits_on_punctuation():
    assert tokenize("TCK-1001 and P2?") == ["tck", "1001", "p2"]


def test_tokenizer_drops_stopwords_but_keeps_policy_words():
    assert tokenize("What is the P2 target") == ["p2", "target"]
    assert "can" in tokenize("Can AI change status?")


def test_bm25_ranks_exact_code_match_first():
    docs = [
        "Priority P1 critical outage 30 minutes",
        "Priority P2 high key feature 2 business hours",
        "General notes about dashboards",
    ]
    scores = Bm25Index(docs).scores("P2 response target")
    assert scores[1] > 0
    assert scores[0] == 0.0
    assert scores[2] == 0.0


def test_bm25_zero_when_no_terms_overlap():
    scores = Bm25Index(["alpha beta", "gamma delta"]).scores("epsilon zeta")
    assert scores == [0.0, 0.0]


def test_bm25_rare_term_outweighs_common_term():
    docs = [
        "ticket ticket ticket common words here",
        "ticket with the unique marker zyxwv",
        "ticket plain text",
    ]
    scores = Bm25Index(docs).scores("ticket zyxwv")
    assert scores[1] == max(scores)


def test_bm25_handles_empty_corpus():
    assert Bm25Index([]).scores("anything") == []


def test_rrf_prefers_documents_ranked_high_by_several_rankings():
    fused = reciprocal_rank_fusion([[0, 1, 2], [1, 0, 3], [1, 2, 0]])
    assert max(fused, key=fused.get) == 1


def test_rrf_includes_documents_from_any_ranking():
    fused = reciprocal_rank_fusion([[0], [5]])
    assert set(fused) == {0, 5}
