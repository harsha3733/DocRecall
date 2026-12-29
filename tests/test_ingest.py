import io
from dataclasses import replace
from pathlib import Path

import pytest
from fpdf import FPDF
from fpdf.enums import EncryptionMethod
from pypdf import PageObject, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from docrecall.embeddings import LOCAL, OPENAI, embedder
from docrecall.ingest import (
    PdfError,
    build_document,
    check_upload,
    chunk_pages,
    load_document,
    read_pages,
    save_document,
    search,
)
from tests.conftest import FAKE

BOOK_FOLDER = Path(__file__).parent.parent / "book"
THREE_PAGES = [
    ("1", "Cats sleep most of the day and hunt mice at night."),
    ("2", "An invoice lists what a customer owes and when to pay it."),
    ("3", "A volcano can throw out molten rock and ash for weeks."),
]
SENTENCE = "This page has plenty of ordinary words that a reader can select and copy."


def make_pdf(pages, password=None, method=EncryptionMethod.RC4):
    pdf = FPDF()
    pdf.set_font("Helvetica", size=12)
    for text in pages:
        pdf.add_page()
        if text:
            pdf.multi_cell(0, 8, text)
    if password is not None:
        pdf.set_encryption(owner_password="owner", user_password=password, encryption_method=method)
    return bytes(pdf.output())


def test_reads_text_and_page_labels():
    pages = read_pages(make_pdf(["First page words", "Second page words"]))
    assert [label for label, _ in pages] == ["1", "2"]
    assert "Second page words" in pages[1][1]


def test_chunks_keep_their_page():
    chunks = chunk_pages([("i", "a" * 2200), ("1", "b" * 10)])
    assert [c.page for c in chunks] == ["i"] * 5 + ["1"]
    assert all(len(c.text) <= 500 for c in chunks)
    assert not any("a" in c.text and "b" in c.text for c in chunks)


def test_chunks_overlap():
    text = "".join(chr(97 + i % 26) + str(i) for i in range(500))
    first, second = chunk_pages([("1", text)])[:2]
    assert second.text.startswith(first.text[-75:])


def test_empty_pages_make_no_chunks():
    assert chunk_pages([("1", "  \n "), ("2", "words")])[0].page == "2"


def test_search_finds_the_right_page():
    doc = build_document("Three topics", THREE_PAGES)
    assert search(doc, "molten rock", k=1)[0].page == "3"


def test_passages_are_sent_in_batches_and_progress_reported(monkeypatch):
    monkeypatch.setattr("docrecall.embeddings.PASSAGES_PER_REQUEST", 2)
    FAKE.sent.clear()
    seen = []
    build_document("Three topics", THREE_PAGES, on_progress=lambda done, total: seen.append((done, total)))
    assert seen == [(2, 3), (3, 3)]
    assert [len(texts) for texts in FAKE.sent] == [2, 1]


def test_search_asks_for_more_than_there_is():
    assert len(search(build_document("Three topics", THREE_PAGES), "cats", k=10)) == 3


def test_save_and_load_give_same_results(tmp_path):
    doc = build_document("Three topics", THREE_PAGES)
    save_document(doc, tmp_path)
    loaded = load_document(tmp_path)
    assert loaded.title == "Three topics"
    assert search(loaded, "who has to pay?") == search(doc, "who has to pay?")


def test_good_upload_is_read():
    assert len(check_upload(make_pdf([SENTENCE] * 100))) == 100


def test_pdf_that_only_restricts_printing_is_read():
    data = make_pdf([SENTENCE], password="", method=EncryptionMethod.AES_256)
    assert "ordinary words" in check_upload(data)[0][1]


@pytest.mark.parametrize(
    "data, message",
    [
        (b"this is not a pdf", "could not be read"),
        (make_pdf([SENTENCE], password="secret"), "password"),
        (make_pdf([SENTENCE], password="secret", method=EncryptionMethod.AES_256), "password"),
        (make_pdf([SENTENCE] * 101), "100 pages"),
        (b"%PDF-1.4" + b"0" * (10 * 1024 * 1024), "10 MB"),
        (make_pdf(["", ""]), "looks scanned"),
    ],
    ids=["corrupt", "password", "password aes", "too many pages", "too big", "no text"],
)
def test_bad_uploads(data, message):
    with pytest.raises(PdfError, match=message):
        check_upload(data)


def test_upload_with_too_much_text(monkeypatch):
    monkeypatch.setattr("docrecall.ingest.embedder", lambda: replace(OPENAI, max_characters=60))
    with pytest.raises(PdfError, match="too much text"):
        check_upload(make_pdf([SENTENCE, SENTENCE]))


def packed_pdf(page_count, commands):
    """A small file whose pages unpack into a great deal of text."""
    writer = PdfWriter()
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    text = DecodedStreamObject()
    text.set_data(b"BT /F1 12 Tf " + b"(word ) Tj " * commands + b"ET")
    stream = writer._add_object(text.flate_encode())
    for _ in range(page_count):
        page = writer.add_blank_page(200, 200)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        page[NameObject("/Contents")] = stream
    file = io.BytesIO()
    writer.write(file)
    return file.getvalue()


def test_a_small_file_that_unpacks_into_a_huge_page_is_refused():
    data = packed_pdf(1, 1_000_000)
    assert len(data) < 100_000
    with pytest.raises(PdfError, match="could not be read"):
        check_upload(data)


def test_reading_stops_at_the_page_that_passes_the_limit(monkeypatch):
    read = []
    extract = PageObject.extract_text
    monkeypatch.setattr(PageObject, "extract_text", lambda page: read.append(page) or extract(page))
    monkeypatch.setattr("docrecall.ingest.embedder", lambda: replace(OPENAI, max_characters=6000))
    with pytest.raises(PdfError, match="too much text"):
        check_upload(packed_pdf(50, 1000))
    assert len(read) == 2


def test_reading_stops_when_it_takes_too_long(monkeypatch):
    monkeypatch.setattr("docrecall.ingest.MAX_READING_SECONDS", -1)
    with pytest.raises(PdfError, match="too long"):
        check_upload(make_pdf([SENTENCE]))


def test_without_an_openai_key_the_free_model_reads_smaller_pdfs(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    assert embedder() is LOCAL
    assert search(build_document("Three topics", THREE_PAGES), "lava eruption", k=1)[0].page == "3"
    with pytest.raises(PdfError, match="20 pages"):
        check_upload(make_pdf([SENTENCE] * 21))


@pytest.mark.parametrize("key", ["", "set"])
def test_the_book_is_ready_for_both(monkeypatch, key):
    monkeypatch.setenv("OPENAI_API_KEY", key)
    book = load_document(BOOK_FOLDER)
    assert (book.index.ntotal, book.index.d) == (len(book.chunks), embedder().length)
