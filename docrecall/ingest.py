"""Turns a PDF into a searchable document: text per page -> chunks -> embeddings -> FAISS index."""

import io
import json
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

import faiss
from pypdf import PdfReader, apply_configuration

from docrecall.embeddings import embedder

CHUNK_SIZE = 500
CHUNK_OVERLAP = 75
PASSAGES_PER_SEARCH = 8
MAX_UPLOAD_MB = 10
MIN_CHARACTERS_PER_PAGE = 50
MAX_READING_SECONDS = 60
# A tiny file can unpack into more memory than Render's server has, so an upload gets lower limits than pypdf's own.
# Bytes for each part of the PDF, and drawing steps for each page
UPLOAD_LIMITS = {
    "zlib_maximum_output_length": 10_000_000,
    "lzw_maximum_output_length": 10_000_000,
    "run_length_maximum_output_length": 10_000_000,
    "array_based_stream_maximum_output_length": 10_000_000,
    "stream_parsing_work_maximum_count": 100_000,
}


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


def read_pages(data: bytes, max_pages: int | None = None, max_characters: int | None = None) -> list[tuple[str, str]]:
    """Returns (printed page number, text) for every page. Stops as soon as a limit is passed, if there are limits."""
    reader = open_pdf(data)
    pages, characters, started = [], 0, time.monotonic()
    try:
        if max_pages and len(reader.pages) > max_pages:
            raise PdfError(f"This PDF has more than {max_pages} pages.")
        for label, page in zip(reader.page_labels, reader.pages):
            text = page.extract_text()
            pages.append((label, text))
            characters += len(text.strip())
            if max_characters and characters > max_characters:  # a few pages can hold a whole book's text
                raise PdfError("This PDF has too much text for this free demo.")
            if max_pages and time.monotonic() - started > MAX_READING_SECONDS:
                raise PdfError("This PDF takes too long to read. Please try a simpler one.")
        return pages
    except PdfError:
        raise
    except Exception as error:
        raise PdfError("This file could not be read as a PDF.") from error


def check_upload(data: bytes) -> list[tuple[str, str]]:
    """Reads a visitor's PDF, or raises PdfError if it is too big or has no text."""
    if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
        raise PdfError(f"This PDF is larger than {MAX_UPLOAD_MB} MB.")
    with apply_configuration(**UPLOAD_LIMITS):
        pages = read_pages(data, embedder().max_pages, embedder().max_characters)
    characters = sum(len(text.strip()) for _, text in pages)
    if characters < MIN_CHARACTERS_PER_PAGE * max(len(pages), 1):
        raise PdfError("This PDF looks scanned: it has almost no text to search.")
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


def build_document(
    title: str, pages: list[tuple[str, str]], on_progress: Callable[[int, int], None] = lambda done, total: None
) -> Document:
    chunks = chunk_pages(pages)
    # The embeddings have length 1, so the inner product is the cosine similarity
    index = faiss.IndexFlatIP(embedder().length)
    for vectors in embedder().embed([c.text for c in chunks]):
        index.add(vectors)
        on_progress(index.ntotal, len(chunks))
    return Document(title, chunks, index)


def search(doc: Document, query: str, k: int = PASSAGES_PER_SEARCH) -> list[Chunk]:
    """Returns the k chunks closest in meaning to the query, best first."""
    [vector] = embedder().embed([embedder().question_prefix + query])
    _, rows = doc.index.search(vector, min(k, len(doc.chunks)))
    return [doc.chunks[row] for row in rows[0]]


def index_file(folder: Path) -> Path:
    return folder / f"index-{embedder().name}.faiss"


def save_document(doc: Document, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    data = {"title": doc.title, "chunks": [asdict(c) for c in doc.chunks]}
    (folder / "chunks.json").write_text(json.dumps(data, ensure_ascii=False, indent=0), encoding="utf-8")
    faiss.write_index(doc.index, str(index_file(folder)))


def load_document(folder: Path) -> Document:
    data = json.loads((folder / "chunks.json").read_text(encoding="utf-8"))
    index = faiss.read_index(str(index_file(folder)))
    return Document(data["title"], [Chunk(**c) for c in data["chunks"]], index)
