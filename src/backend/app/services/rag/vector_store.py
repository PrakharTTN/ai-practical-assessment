"""Thin wrapper around a persistent Chroma collection.

Embeddings are computed by ``embeddings.py`` and passed in explicitly. Chroma's own default
embedding function is disabled, so there is exactly one embedding model in the system.
"""

from pathlib import Path

import chromadb
from chromadb.api import ClientAPI
from chromadb.api.models.Collection import Collection
from chromadb.errors import NotFoundError

COLLECTION_NAME = "support_kb"
FINGERPRINT_KEY = "kb_fingerprint"


def open_client(path: Path) -> ClientAPI:
    path.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(path))


def get_existing_collection(client: ClientAPI) -> Collection | None:
    try:
        return client.get_collection(COLLECTION_NAME, embedding_function=None)
    except NotFoundError:
        return None


def replace_collection(client: ClientAPI, fingerprint: str) -> Collection:
    """Drop any existing collection and create an empty one tagged with the content fingerprint."""
    if get_existing_collection(client) is not None:
        client.delete_collection(COLLECTION_NAME)
    return client.create_collection(
        COLLECTION_NAME,
        embedding_function=None,
        metadata={"hnsw:space": "cosine", FINGERPRINT_KEY: fingerprint},
    )
