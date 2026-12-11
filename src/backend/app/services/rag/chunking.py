"""Structure-aware chunking for Markdown knowledge-base documents.

Splitting is done on document structure, not at fixed character offsets, so that:
- a Markdown table is never cut in half (a row without its header is meaningless),
- chunks never straddle two headings (a policy from one section is not glued to another),
- each chunk carries its document title and section when embedded, so short passages
  still embed with enough context to be retrieved,
- independent items in a labelled list (FAQ entries, troubleshooting issues) become separate
  chunks, so one question's embedding is not diluted by unrelated neighbours.

Item lists: a line starting with a bold label (``**Login:** ...`` or ``**How do I ...?** ...``)
begins an item; following lines that are not themselves labelled (steps, sub-bullets) stay with
that item. A section is only treated this way when it has two or more labelled lines, so a lone
``**Note:**`` paragraph is chunked as ordinary text. Plain bullet lists are not item lists.
"""

import re
from dataclasses import dataclass

MAX_CHUNK_CHARS = 700
# An item is kept whole up to roughly the embedding model's 256-token window; beyond that the
# model would silently truncate it, so it falls back to ordinary block splitting.
MAX_ITEM_CHARS = 1000

# Markdown ATX heading: 1-6 hashes followed by a space ("#hashtag" is not a heading).
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
# A bold label at the start of a line: "**Login:**" or "**How do I create a ticket?**".
_ITEM_START = re.compile(r"^\*\*[^*\n]+\*\*")


@dataclass(frozen=True)
class Chunk:
    source: str  # file name, e.g. "02_priority_and_sla.md"
    title: str  # the document's first H1
    section: str  # nearest heading above this chunk ("" if none)
    index: int  # position of the chunk within its document
    text: str  # body text as written in the document

    def embedding_text(self) -> str:
        """What the embedding model sees: title and section, then the body."""
        if self.section and self.section != self.title:
            header = f"{self.title} > {self.section}"
        else:
            header = self.title
        return f"{header}\n{self.text}"


def _sections(markdown: str) -> list[tuple[str, str, list[str]]]:
    """Return (title, section, body_lines) for each run of body lines under a heading."""
    title = ""
    section = ""
    collected: list[str] = []
    out: list[tuple[str, str, list[str]]] = []

    for raw in markdown.splitlines():
        line = raw.rstrip()
        match = _HEADING.match(line)
        if match:
            if collected:
                out.append((title, section, collected))
                collected = []
            level, heading = match.group(1), match.group(2).strip()
            if not title and level == "#":
                title = heading
            section = heading
        else:
            collected.append(line)
    if collected:
        out.append((title, section, collected))
    return out


def _blocks(lines: list[str]) -> list[str]:
    """Group body lines into atomic blocks: each table is one block, every other line is one."""
    blocks: list[str] = []
    table: list[str] = []
    for line in lines:
        if not line.strip():
            continue
        if line.lstrip().startswith("|"):
            table.append(line)
            continue
        if table:
            blocks.append("\n".join(table))
            table = []
        blocks.append(line)
    if table:
        blocks.append("\n".join(table))
    return blocks


def _pack(blocks: list[str], max_chars: int) -> list[str]:
    """Greedily join blocks into chunks of at most max_chars (a single oversize block stays whole)."""
    chunks: list[str] = []
    current: list[str] = []
    size = 0
    for block in blocks:
        added = len(block) + (1 if current else 0)
        if current and size + added > max_chars:
            chunks.append("\n".join(current))
            current, size = [], 0
            added = len(block)
        current.append(block)
        size += added
    if current:
        chunks.append("\n".join(current))
    return chunks


def _is_item_start(line: str) -> bool:
    return bool(_ITEM_START.match(line.lstrip()))


def _item_texts(lines: list[str], max_chars: int) -> list[str]:
    """Chunk a labelled list: any intro text first, then one chunk per item."""
    intro: list[str] = []
    items: list[list[str]] = []
    for line in lines:
        if _is_item_start(line):
            items.append([line])
        elif items:
            items[-1].append(line)  # steps / continuation lines stay with their item
        else:
            intro.append(line)

    texts = _pack(_blocks(intro), max_chars)
    for item in items:
        body = [line for line in item if line.strip()]
        text = "\n".join(body)
        if len(text) <= MAX_ITEM_CHARS:
            texts.append(text)
        else:
            texts.extend(_pack(_blocks(item), max_chars))
    return texts


def _section_texts(lines: list[str], max_chars: int) -> list[str]:
    """Chunk texts for one section: item list if it has 2+ labelled lines, otherwise packed blocks."""
    if sum(_is_item_start(line) for line in lines) >= 2:
        return _item_texts(lines, max_chars)
    return _pack(_blocks(lines), max_chars)


def chunk_document(source: str, markdown: str, max_chars: int = MAX_CHUNK_CHARS) -> list[Chunk]:
    chunks: list[Chunk] = []
    for title, section, lines in _sections(markdown):
        for text in _section_texts(lines, max_chars):
            chunks.append(
                Chunk(
                    source=source,
                    title=title,
                    section=section,
                    index=len(chunks),
                    text=text,
                )
            )
    return chunks
