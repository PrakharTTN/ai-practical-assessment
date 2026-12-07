import pytest

from app.config import settings
from app.services.rag.ingest import ingest


@pytest.fixture(scope="module")
def kb_index(tmp_path_factory):
    """Build the knowledge-base index once per module in a temp directory and point settings at it.

    Real embedding model, real Chroma, but never the developer's ``data/chroma`` index.
    """
    index_dir = tmp_path_factory.mktemp("chroma")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(settings, "chroma_path", str(index_dir))
        ingest(chroma_path=index_dir)
        yield index_dir
