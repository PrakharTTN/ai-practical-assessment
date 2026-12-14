"""Retrieve grounded evidence for a question from the knowledge-base index.

Two signals, with different jobs:

- Dense similarity (embeddings) decides what counts as evidence. A chunk below the noise floor
  (``rag_min_score``) is never returned, however many keywords it shares with the question.
- Keyword ranking (BM25) only changes the order of chunks that already passed the dense gate.
  This keeps generic words such as "what" or "the" from creating evidence on their own.

The order is Reciprocal Rank Fusion of the two rankings. Set ``rag_hybrid_enabled=False`` to
use dense ranking alone, which is useful for comparing the two modes.

The retriever does not write answers. If nothing passes the gate, ``grounded`` is False and the
caller must say the information is not available.
"""

from dataclasses import dataclass

from chromadb.api.models.Collection import Collection

from app.config import resolve_repo_path, settings
from app.services.rag.embeddings import embed_texts
from app.services.rag.keyword_search import Bm25Index, reciprocal_rank_fusion
from app.services.rag.vector_store import get_existing_collection, open_client


class KnowledgeBaseUnavailableError(Exception):
    """The index has not been built (or is empty), so no retrieval is possible."""


@dataclass(frozen=True)
class EvidenceChunk:
    chunk_id: str  # "<source>:<chunk index>", the identifier the generator must cite
    source: str
    section: str
    text: str
    score: float  # dense cosine similarity in [-1, 1]; this is what the noise floor tests
    keyword_score: float  # BM25 score for the query; 0.0 means no shared terms


@dataclass(frozen=True)
class RetrievalResult:
    query: str
    chunks: list[EvidenceChunk]  # only chunks that pass the dense gate, best-ranked first

    @property
    def grounded(self) -> bool:
        return bool(self.chunks)


def _collection() -> Collection:
    # Not cached: a rebuild replaces the collection, and a cached handle would point at the old one.
    client = open_client(resolve_repo_path(settings.chroma_path))
    collection = get_existing_collection(client)
    if collection is None or collection.count() == 0:
        raise KnowledgeBaseUnavailableError(
            "Knowledge base index is not built. Run: python -m app.services.rag.ingest"
        )
    return collection


def retrieve(
    query: str,
    *,
    top_k: int | None = None,
    min_score: float | None = None,
    hybrid: bool | None = None,
) -> RetrievalResult:
    query = query.strip()
    if not query:
        return RetrievalResult(query="", chunks=[])

    k = top_k if top_k is not None else settings.rag_top_k
    threshold = min_score if min_score is not None else settings.rag_min_score
    use_hybrid = hybrid if hybrid is not None else settings.rag_hybrid_enabled

    collection = _collection()
    # The corpus is small, so every chunk is scored densely. Ranks over the whole corpus are
    # needed for fusion, and the dense gate needs each chunk's similarity.
    response = collection.query(
        query_embeddings=embed_texts([query]),
        n_results=collection.count(),
        include=["documents", "metadatas", "distances"],
    )
    ids = response["ids"][0]
    texts = response["documents"][0]
    metas = response["metadatas"][0]
    dense_scores = [1.0 - float(d) for d in response["distances"][0]]  # Chroma cosine distance
    # Chroma returns results ordered by distance, so position i has dense rank i + 1.
    dense_ranking = list(range(len(texts)))

    # Keyword scores over title, section and body, the same text a reader would see.
    search_texts = [
        f"{meta['title']} {meta['section']} {text}" for text, meta in zip(texts, metas)
    ]
    keyword_scores = Bm25Index(search_texts).scores(query)

    admitted = [i for i in dense_ranking if dense_scores[i] >= threshold]
    if use_hybrid:
        keyword_ranking = sorted(
            (i for i in range(len(texts)) if keyword_scores[i] > 0),
            key=lambda i: keyword_scores[i],
            reverse=True,
        )
        fused = reciprocal_rank_fusion([dense_ranking, keyword_ranking])
        admitted.sort(key=lambda i: fused.get(i, 0.0), reverse=True)

    evidence = [
        EvidenceChunk(
            chunk_id=str(ids[i]),
            source=str(metas[i]["source"]),
            section=str(metas[i]["section"]),
            text=texts[i],
            score=round(dense_scores[i], 4),
            keyword_score=round(keyword_scores[i], 4),
        )
        for i in admitted[:k]
    ]
    return RetrievalResult(query=query, chunks=evidence)
