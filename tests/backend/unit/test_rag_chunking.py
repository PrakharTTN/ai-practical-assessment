"""RAG chunking and document loading. No embedding model or database needed."""

from pathlib import Path

import pytest

from app.services.rag.chunking import MAX_CHUNK_CHARS, chunk_document
from app.services.rag.ingest import (
    EXCLUDED_FILES,
    KnowledgeBaseError,
    compute_fingerprint,
    load_documents,
)

KB_DIR = Path(__file__).resolve().parents[3] / "data" / "support_assistant_rag_knowledge_base"

PRIORITY_DOC = """# Priority and Illustrative SLA Policy
These are fictional assessment values.
| Priority | Meaning | Initial response target |
|---|---|---|
| P1 Critical | Major outage | 30 minutes |
| P2 High | Key feature unavailable | 2 business hours |
"""

TWO_SECTIONS = """# Doc Title
## Section A
Alpha policy sentence.
## Section B
Beta policy sentence.
"""


def test_title_and_section_are_recorded():
    chunks = chunk_document("doc.md", TWO_SECTIONS)
    assert [(c.title, c.section) for c in chunks] == [
        ("Doc Title", "Section A"),
        ("Doc Title", "Section B"),
    ]


def test_markdown_table_is_never_split():
    chunks = chunk_document("02.md", PRIORITY_DOC)
    table_chunks = [c for c in chunks if "| Priority |" in c.text]
    assert len(table_chunks) == 1
    assert "| P1 Critical | Major outage | 30 minutes |" in table_chunks[0].text
    assert "| P2 High | Key feature unavailable | 2 business hours |" in table_chunks[0].text


def test_chunks_never_straddle_headings():
    chunks = chunk_document("doc.md", TWO_SECTIONS)
    for chunk in chunks:
        assert not ("Alpha" in chunk.text and "Beta" in chunk.text)


def test_chunks_respect_size_limit_when_packing_blocks():
    lines = "\n".join(f"- item {i} " + "x" * 90 for i in range(40))
    chunks = chunk_document("long.md", f"# Long\n{lines}\n", max_chars=MAX_CHUNK_CHARS)
    assert len(chunks) > 1
    assert all(len(c.text) <= MAX_CHUNK_CHARS for c in chunks)
    # Packing must not drop or duplicate content.
    rejoined = "\n".join(c.text for c in chunks)
    assert rejoined.count("- item") == 40


def test_embedding_text_carries_title_and_section():
    chunk = chunk_document("doc.md", TWO_SECTIONS)[0]
    assert chunk.embedding_text().startswith("Doc Title > Section A\n")
    assert "Alpha policy sentence." in chunk.embedding_text()


def test_hashtag_without_space_is_not_a_heading():
    chunks = chunk_document("doc.md", "# Title\n#hashtag is body text\n")
    assert len(chunks) == 1
    assert "#hashtag is body text" in chunks[0].text
    assert chunks[0].section == "Title"


def test_chunk_indexes_are_per_document_and_sequential():
    chunks = chunk_document("doc.md", TWO_SECTIONS)
    assert [c.index for c in chunks] == list(range(len(chunks)))


def test_pack_loader_excludes_readme_and_evaluation_questions():
    names = {d.name for d in load_documents(KB_DIR)}
    assert EXCLUDED_FILES.isdisjoint(names)
    assert "01_ticket_lifecycle.md" in names
    assert len(names) == 9


def test_loader_rejects_missing_directory(tmp_path):
    with pytest.raises(KnowledgeBaseError):
        load_documents(tmp_path / "does-not-exist")


def test_loader_rejects_empty_directory(tmp_path):
    (tmp_path / "README.md").write_text("# Only excluded files here\n")
    with pytest.raises(KnowledgeBaseError):
        load_documents(tmp_path)


def test_fingerprint_changes_when_content_or_model_changes(tmp_path):
    (tmp_path / "a.md").write_text("# A\nfirst version\n")
    before = compute_fingerprint(load_documents(tmp_path), "model-x")

    (tmp_path / "a.md").write_text("# A\nsecond version\n")
    after_edit = compute_fingerprint(load_documents(tmp_path), "model-x")
    after_model_change = compute_fingerprint(load_documents(tmp_path), "model-y")

    assert before != after_edit
    assert after_edit != after_model_change


def test_fingerprint_is_stable_for_unchanged_content(tmp_path):
    (tmp_path / "a.md").write_text("# A\nsame\n")
    first = compute_fingerprint(load_documents(tmp_path), "model-x")
    second = compute_fingerprint(load_documents(tmp_path), "model-x")
    assert first == second
