"""Retrieve grounded evidence for a question from the knowledge-base index.

The retriever answers one question only: "which passages are similar enough to count as
evidence?" It does not write answers. If nothing passes the threshold, ``grounded`` is False
and the caller must say the information is not available.
"""

from dataclasses import dataclass

from chromadb.api.models.Collection import Collection

from app.config import resolve_repo_path, settings
from app.services.rag.embeddings import embed_texts
from app.services.rag.vector_store import get_existing_collection, open_client


class KnowledgeBaseUnavailableError(Exception):
    """The index has not been built, so no retrieval is possible."""


@dataclass(frozen=True)
class EvidenceChunk:
    source: str
    section: str
    text: str
    score: float  # cosine similarity in [-1, 1]; higher is more similar


@dataclass(frozen=True)
class RetrievalResult:
    query: str
    chunks: list[EvidenceChunk]  # only chunks at or above the threshold, best first

    @property
    def grounded(self) -> bool:
        return bool(self.chunks)


def _collection() -> Collection:
    # Not cached: a rebuild replaces the collection, and a cached handle would point at the old one.
    client = open_client(resolve_repo_path(settings.chroma_path))
    collection = get_existing_collection(client)
    if collection is None:
        raise KnowledgeBaseUnavailableError(
            "Knowledge base index is not built. Run: python -m app.services.rag.ingest"
        )
    return collection


def retrieve(
    query: str,
    *,
    top_k: int | None = None,
    min_score: float | None = None,
) -> RetrievalResult:
    query = query.strip()
    if not query:
        return RetrievalResult(query="", chunks=[])

    k = top_k if top_k is not None else settings.rag_top_k
    threshold = min_score if min_score is not None else settings.rag_min_score

    collection = _collection()
    response = collection.query(
        query_embeddings=embed_texts([query]),
        n_results=k,
        include=["documents", "metadatas", "distances"],
    )

    evidence: list[EvidenceChunk] = []
    for text, meta, distance in zip(
        response["documents"][0],
        response["metadatas"][0],
        response["distances"][0],
    ):
        score = 1.0 - float(distance)  # Chroma cosine distance = 1 - similarity
        if score >= threshold:
            evidence.append(
                EvidenceChunk(
                    source=str(meta["source"]),
                    section=str(meta["section"]),
                    text=text,
                    score=round(score, 4),
                )
            )
    return RetrievalResult(query=query, chunks=evidence)
