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
    assert len(names) == 11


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


# --- List-aware chunking (FAQ entries, troubleshooting issues) --------------

FAQ = """# Support FAQ
**How do I create a ticket?** Provide a title and description.
**How do I find a ticket?** Search by keyword.
**Can AI change status?** Only after confirmation.
"""

ISSUES_WITH_STEPS = """# Troubleshooting
Intro line that comes before the list.
**Login:** Ask for the exact error.
1. Confirm the account identifier.
2. Never ask for passwords.
   - Not even one-time codes.
**Slow application:** Collect the time and browser.
"""


def test_faq_entries_become_one_chunk_each():
    chunks = chunk_document("faq.md", FAQ)
    assert len(chunks) == 3
    assert chunks[0].text.startswith("**How do I create a ticket?**")
    assert chunks[1].text.startswith("**How do I find a ticket?**")
    assert chunks[2].text.startswith("**Can AI change status?**")
    # An entry's chunk contains only that entry.
    assert "find a ticket" not in chunks[0].text


def test_item_chunks_keep_heading_context_and_source_metadata():
    chunks = chunk_document("faq.md", FAQ)
    assert {(c.source, c.title, c.section) for c in chunks} == {("faq.md", "Support FAQ", "Support FAQ")}
    assert [c.index for c in chunks] == [0, 1, 2]
    assert chunks[1].embedding_text().startswith("Support FAQ\n**How do I find a ticket?**")


def test_steps_stay_with_their_issue_and_intro_is_separate():
    chunks = chunk_document("ts.md", ISSUES_WITH_STEPS)
    assert [c.text.split("\n")[0][:20] for c in chunks] == [
        "Intro line that come",
        "**Login:** Ask for t",
        "**Slow application:*",
    ]
    login = chunks[1].text
    assert "1. Confirm the account identifier." in login
    assert "2. Never ask for passwords." in login
    assert "Not even one-time codes." in login
    assert "Slow application" not in login


def test_single_bold_line_is_not_treated_as_a_list():
    chunks = chunk_document("doc.md", "# Doc\n**Note:** a lone bold label.\nSecond line of the same paragraph.\n")
    assert len(chunks) == 1
    assert "Second line of the same paragraph." in chunks[0].text


def test_plain_bullet_lists_are_not_split_into_items():
    bullets = "# Lifecycle\n- Open: new.\n- In Progress: active.\n- Resolved: fixed.\n"
    chunks = chunk_document("lifecycle.md", bullets)
    assert len(chunks) == 1
    assert chunks[0].text.count("- ") == 3


def test_oversized_item_falls_back_to_block_splitting_without_losing_text():
    steps = "\n".join(f"{i}. " + "step text " * 9 for i in range(1, 25))  # ~2,000 chars
    doc = f"# T\n**Big issue:** start\n{steps}\n**Other:** short\n"
    chunks = chunk_document("t.md", doc)
    big = [c for c in chunks if "Big issue" in c.text or "step text" in c.text]
    assert len(big) > 1
    assert all(len(c.text) <= MAX_CHUNK_CHARS for c in big)
    # No text is lost by the fallback: all 24 step lines (9 occurrences each) survive.
    assert "".join(c.text for c in chunks).count("step text") == 24 * 9
    assert chunks[-1].text.startswith("**Other:**")


def test_real_pack_changes_only_the_two_list_style_documents():
    expected_chunks = {
        "01_ticket_lifecycle.md": 1,
        "02_priority_and_sla.md": 1,
        "03_roles_and_access.md": 1,
        "04_comments_and_handover.md": 1,
        "05_ticket_creation_and_triage.md": 1,
        "06_troubleshooting.md": 6,  # one per issue
        "07_faq.md": 7,  # one per question
        "08_assistant_boundaries.md": 2,
        "09_fictional_products.md": 1,
        "11_notifications_and_hours.md": 4,
        "12_filing_safely.md": 4,
    }
    actual = {d.name: len(chunk_document(d.name, d.text)) for d in load_documents(KB_DIR)}
    assert actual == expected_chunks


def test_troubleshooting_ticket_not_visible_is_its_own_chunk():
    doc = next(d for d in load_documents(KB_DIR) if d.name == "06_troubleshooting.md")
    visible = [c for c in chunk_document(doc.name, doc.text) if "Ticket not visible" in c.text]
    assert len(visible) == 1
    assert "Login" not in visible[0].text
    assert "Attachment" not in visible[0].text


def test_fingerprint_changes_when_chunker_version_changes(tmp_path, monkeypatch):
    from app.services.rag import ingest as ingest_module

    (tmp_path / "a.md").write_text("# A\ntext\n")
    docs = load_documents(tmp_path)
    monkeypatch.setattr(ingest_module, "CHUNKER_VERSION", "1")
    v1 = compute_fingerprint(docs, "model-x")
    monkeypatch.setattr(ingest_module, "CHUNKER_VERSION", "2")
    v2 = compute_fingerprint(docs, "model-x")
    assert v1 != v2
