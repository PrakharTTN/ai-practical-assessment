"""Build the knowledge-base vector index from the Markdown pack.

Run from the repo root or ``src/backend``:

    python -m app.services.rag.ingest          # rebuild only if the pack or model changed
    python -m app.services.rag.ingest --force  # always rebuild

Ingestion is idempotent: the index stores a fingerprint of (file contents, chunker version,
embedding model). If the fingerprint matches, nothing is re-embedded.
"""

import argparse
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from app.config import resolve_repo_path, settings
from app.services.rag.chunking import Chunk, chunk_document
from app.services.rag.embeddings import embed_texts
from app.services.rag.vector_store import (
    FINGERPRINT_KEY,
    get_existing_collection,
    open_client,
    replace_collection,
)

# Bump when chunking rules change, so existing indexes are rebuilt.
# 1: structure-aware blocks packed to 700 chars.
# 2: labelled lists (FAQ entries, troubleshooting issues) become one chunk per item.
CHUNKER_VERSION = "2"

# The pack's own README and its evaluation-question file are not knowledge:
# - README.md describes the pack; it is not policy.
# - 10_rag_evaluation_questions.md contains test prompts (including "what is the admin password?").
#   Indexing them would let the assistant "find" the questions it is meant to refuse.
EXCLUDED_FILES = frozenset({"README.md", "10_rag_evaluation_questions.md"})


class KnowledgeBaseError(Exception):
    """The pack is missing or contains no usable documents."""


@dataclass(frozen=True)
class Document:
    name: str
    sha256: str
    text: str


@dataclass(frozen=True)
class IngestResult:
    rebuilt: bool
    document_count: int
    chunk_count: int
    fingerprint: str


def load_documents(kb_dir: Path) -> list[Document]:
    if not kb_dir.is_dir():
        raise KnowledgeBaseError(f"Knowledge base directory not found: {kb_dir}")
    documents = []
    for path in sorted(kb_dir.glob("*.md")):
        if path.name in EXCLUDED_FILES:
            continue
        raw = path.read_bytes()
        documents.append(
            Document(
                name=path.name,
                sha256=hashlib.sha256(raw).hexdigest(),
                text=raw.decode("utf-8"),
            )
        )
    if not documents:
        raise KnowledgeBaseError(f"No indexable Markdown documents in {kb_dir}")
    return documents


def compute_fingerprint(documents: list[Document], embedding_model: str) -> str:
    payload = {
        "chunker_version": CHUNKER_VERSION,
        "embedding_model": embedding_model,
        "documents": [(d.name, d.sha256) for d in documents],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def build_chunks(documents: list[Document]) -> list[Chunk]:
    chunks: list[Chunk] = []
    for doc in documents:
        chunks.extend(chunk_document(doc.name, doc.text))
    return chunks


def ingest(
    kb_dir: Path | None = None,
    chroma_path: Path | None = None,
    *,
    force: bool = False,
) -> IngestResult:
    kb_dir = kb_dir or resolve_repo_path(settings.knowledge_base_dir)
    chroma_path = chroma_path or resolve_repo_path(settings.chroma_path)

    documents = load_documents(kb_dir)
    fingerprint = compute_fingerprint(documents, settings.embedding_model)

    client = open_client(chroma_path)
    existing = get_existing_collection(client)
    if (
        not force
        and existing is not None
        and existing.metadata
        and existing.metadata.get(FINGERPRINT_KEY) == fingerprint
    ):
        return IngestResult(False, len(documents), existing.count(), fingerprint)

    chunks = build_chunks(documents)
    doc_versions = {d.name: d.sha256[:12] for d in documents}

    collection = replace_collection(client, fingerprint)
    collection.add(
        ids=[f"{c.source}:{c.index}" for c in chunks],
        documents=[c.text for c in chunks],
        embeddings=embed_texts([c.embedding_text() for c in chunks]),
        metadatas=[
            {
                "source": c.source,
                "title": c.title,
                "section": c.section,
                "chunk_index": c.index,
                "doc_version": doc_versions[c.source],
                "synthetic": True,
            }
            for c in chunks
        ],
    )
    return IngestResult(True, len(documents), len(chunks), fingerprint)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Build the support knowledge-base index.")
    parser.add_argument("--force", action="store_true", help="rebuild even if unchanged")
    args = parser.parse_args(argv)

    result = ingest(force=args.force)
    action = "Rebuilt" if result.rebuilt else "Index already up to date:"
    print(
        f"{action} {result.document_count} documents, {result.chunk_count} chunks "
        f"(fingerprint {result.fingerprint[:12]})"
    )


if __name__ == "__main__":
    main()
