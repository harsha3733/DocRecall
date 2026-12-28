"""Turns a PDF into a searchable document: text per page -> chunks -> embeddings -> FAISS index."""

import io
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from functools import cache
from pathlib import Path

import faiss
import numpy as np
from fastembed import TextEmbedding
from pypdf import PdfReader

CHUNK_SIZE = 500
CHUNK_OVERLAP = 75
PASSAGES_PER_SEARCH = 8
MAX_UPLOAD_MB = 10
MAX_UPLOAD_PAGES = 20
MAX_UPLOAD_CHARACTERS = 80_000  # a few pages can hold a whole book's text
MIN_CHARACTERS_PER_PAGE = 50
EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
# This model was trained to find passages for questions that start with these words. fastembed does not add them.
QUESTION_PREFIX = "Represent this sentence for searching relevant passages: "


class PdfError(ValueError):
    """A problem with the visitor's PDF. The message is shown to them."""


@dataclass
class Chunk:
    text: str
    page: str  # the page number printed in the PDF, such as "iv" or "55"


@dataclass
class Document:
    title: str
    chunks: list[Chunk]
    index: faiss.Index  # row N of the index is the embedding of chunks[N]


def open_pdf(data: bytes) -> PdfReader:
    try:
        reader = PdfReader(io.BytesIO(data))
        locked = reader.is_encrypted and not reader.decrypt("")
    except Exception as error:  # pypdf raises many different types on damaged files
        raise PdfError("This file could not be read as a PDF.") from error
    if locked:
        raise PdfError("This PDF needs a password. Please upload one without a password.")
    return reader


def read_pages(data: bytes, max_pages: int | None = None) -> list[tuple[str, str]]:
    """Returns (printed page number, text) for every page."""
    reader = open_pdf(data)
    try:
        if max_pages and len(reader.pages) > max_pages:
            raise PdfError(f"This PDF has more than {max_pages} pages.")
        return [(label, page.extract_text()) for label, page in zip(reader.page_labels, reader.pages)]
    except PdfError:
        raise
    except Exception as error:
        raise PdfError("This file could not be read as a PDF.") from error


def check_upload(data: bytes) -> list[tuple[str, str]]:
    """Reads a visitor's PDF, or raises PdfError if it is too big or has no text."""
    if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
        raise PdfError(f"This PDF is larger than {MAX_UPLOAD_MB} MB.")
    pages = read_pages(data, max_pages=MAX_UPLOAD_PAGES)
    characters = sum(len(text.strip()) for _, text in pages)
    if characters < MIN_CHARACTERS_PER_PAGE * max(len(pages), 1):
        raise PdfError("This PDF looks scanned: it has almost no text to search.")
    if characters > MAX_UPLOAD_CHARACTERS:
        raise PdfError("This PDF has too much text for this free demo.")
    return pages


def chunk_pages(pages: list[tuple[str, str]]) -> list[Chunk]:
    """Splits each page on its own, so every chunk has exactly one page number."""
    chunks = []
    for page, text in pages:
        text = text.strip()
        start = 0
        while start < len(text):
            chunks.append(Chunk(text[start : start + CHUNK_SIZE], page))
            if start + CHUNK_SIZE >= len(text):
                break
            start += CHUNK_SIZE - CHUNK_OVERLAP
    return chunks


@cache
def embedding_model() -> TextEmbedding:
    return TextEmbedding(EMBEDDING_MODEL)


def build_document(
    title: str, pages: list[tuple[str, str]], on_progress: Callable[[int, int], None] = lambda done, total: None
) -> Document:
    chunks = chunk_pages(pages)
    vectors = []
    # One at a time was as fast as batches and used 35 MB less memory
    for vector in embedding_model().embed([c.text for c in chunks], batch_size=1):
        vectors.append(vector)
        on_progress(len(vectors), len(chunks))
    vectors = np.array(vectors, dtype="float32")
    # The vectors have length 1, so the inner product is the cosine similarity
    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(vectors)
    return Document(title, chunks, index)


def search(doc: Document, query: str, k: int = PASSAGES_PER_SEARCH) -> list[Chunk]:
    """Returns the k chunks closest in meaning to the query, best first."""
    vector = np.array(list(embedding_model().embed([QUESTION_PREFIX + query])), dtype="float32")
    _, rows = doc.index.search(vector, min(k, len(doc.chunks)))
    return [doc.chunks[row] for row in rows[0]]


def save_document(doc: Document, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    data = {"title": doc.title, "chunks": [asdict(c) for c in doc.chunks]}
    (folder / "chunks.json").write_text(json.dumps(data, ensure_ascii=False, indent=0), encoding="utf-8")
    faiss.write_index(doc.index, str(folder / "index.faiss"))


def load_document(folder: Path) -> Document:
    data = json.loads((folder / "chunks.json").read_text(encoding="utf-8"))
    index = faiss.read_index(str(folder / "index.faiss"))
    return Document(data["title"], [Chunk(**c) for c in data["chunks"]], index)
