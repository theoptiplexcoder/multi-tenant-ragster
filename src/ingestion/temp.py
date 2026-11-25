"""Load documents from disk and split them into retrievable chunks.

This module is the single place that knows how a file becomes chunks. Keeping
the loader libraries behind this boundary means swapping one (langchain-
community is being sunset) touches only this file.
"""

import unicodedata
from pathlib import Path

from langchain_community.document_loaders import (
    Docx2txtLoader,
    PyPDFLoader,
    TextLoader,
)
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

# Chunk size is a ceiling, not a target: the splitter backs off to the nearest
# natural boundary. 1000 chars is small enough to stay specific in embedding
# space, large enough to keep a claim and its context together.
#
# Overlap is applied in whole separator-delimited units, not characters. PDF
# text extraction wraps at ~95 chars per line, so an overlap below ~100 would
# silently collapse to zero. 200 buys roughly two lines of real overlap.
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 200

SUPPORTED_SUFFIXES = {".pdf", ".docx", ".txt", ".md"}


def _load_pages(path: Path) -> list[Document]:
    """Load a file into per-page (or whole-file) Documents.

    Only PDFs have real pages. DOCX and TXT are loaded as a single Document,
    which then splits into chunks that all report page 1. That is honest: there
    is no page to cite in a plain text file, and inventing one would make the
    citation a lie.
    """
    suffix = path.suffix.lower()

    if suffix == ".pdf":
        return PyPDFLoader(str(path)).load()

    if suffix == ".docx":
        return Docx2txtLoader(str(path)).load()

    if suffix in {".txt", ".md"}:
        # autodetect_encoding matters for Arabic: a file written as UTF-16 or
        # windows-1256 would otherwise raise or, worse, decode to mojibake.
        return TextLoader(str(path), autodetect_encoding=True).load()

    raise ValueError(
        f"Unsupported file type {suffix or '(none)'}. "
        f"Supported: {', '.join(sorted(SUPPORTED_SUFFIXES))}"
    )


def _normalise(text: str) -> str:
    """Apply Unicode NFC normalisation.

    Arabic text can encode the same visible character in more than one way --
    a letter plus a combining mark, or a single precomposed codepoint. They look
    identical and compare unequal, which quietly breaks keyword matching (Part 7
    depends on this) and splits identical text across different embeddings. NFC
    picks the composed form consistently.
    """
    return unicodedata.normalize("NFC", text)


def _page_number(metadata: dict) -> int:
    """Return the human-facing 1-based page number.

    PyPDFLoader reports `page` 0-based, so page one arrives as 0. It also
    reports `page_label`, the label printed on the page, which is what a reader
    would actually look for -- but labels are not always numeric ('iv', 'A-1'),
    so fall back to the 0-based index plus one. Loaders with no page concept
    supply neither, and land on 1.
    """
    label = metadata.get("page_label")
    if label is not None and str(label).isdigit():
        return int(label)
    if "page" in metadata:
        return int(metadata["page"]) + 1
    return 1


def load_and_chunk(path: str | Path) -> list[Document]:
    """Load a document and split it into chunks carrying citation metadata.

    Each returned chunk has exactly two metadata keys: `source` (the filename)
    and `page` (1-based). Loader noise (producer, trapped, creationdate...) is
    dropped so it never reaches the vector store.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"No such document: {path}")

    pages = _load_pages(path)

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
    )
    # split_documents propagates each page's metadata onto its child chunks.
    # That propagation is what makes citation possible downstream.
    chunks = splitter.split_documents(pages)

    cleaned: list[Document] = []
    for chunk in chunks:
        text = _normalise(chunk.page_content)
        if not text.strip():
            continue
        cleaned.append(
            Document(
                page_content=text,
                metadata={
                    "source": path.name,
                    "page": _page_number(chunk.metadata),
                },
            )
        )
    return cleaned
