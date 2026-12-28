import pytest
from fpdf import FPDF
from fpdf.enums import EncryptionMethod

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
    assert search(doc, "lava eruption", k=1)[0].page == "3"


def test_building_reports_progress():
    seen = []
    build_document("Three topics", THREE_PAGES, on_progress=lambda done, total: seen.append((done, total)))
    assert seen == [(1, 3), (2, 3), (3, 3)]


def test_search_asks_for_more_than_there_is():
    assert len(search(build_document("Three topics", THREE_PAGES), "cats", k=10)) == 3


def test_save_and_load_give_same_results(tmp_path):
    doc = build_document("Three topics", THREE_PAGES)
    save_document(doc, tmp_path)
    loaded = load_document(tmp_path)
    assert loaded.title == "Three topics"
    assert search(loaded, "who has to pay?") == search(doc, "who has to pay?")


def test_good_upload_is_read():
    assert len(check_upload(make_pdf([SENTENCE, SENTENCE]))) == 2


def test_pdf_that_only_restricts_printing_is_read():
    data = make_pdf([SENTENCE], password="", method=EncryptionMethod.AES_256)
    assert "ordinary words" in check_upload(data)[0][1]


@pytest.mark.parametrize(
    "data, message",
    [
        (b"this is not a pdf", "could not be read"),
        (make_pdf([SENTENCE], password="secret"), "password"),
        (make_pdf([SENTENCE], password="secret", method=EncryptionMethod.AES_256), "password"),
        (make_pdf([SENTENCE] * 21), "20 pages"),
        (b"%PDF-1.4" + b"0" * (10 * 1024 * 1024), "10 MB"),
        (make_pdf(["", ""]), "looks scanned"),
    ],
    ids=["corrupt", "password", "password aes", "too many pages", "too big", "no text"],
)
def test_bad_uploads(data, message):
    with pytest.raises(PdfError, match=message):
        check_upload(data)


def test_upload_with_too_much_text(monkeypatch):
    monkeypatch.setattr("docrecall.ingest.MAX_UPLOAD_CHARACTERS", 60)
    with pytest.raises(PdfError, match="too much text"):
        check_upload(make_pdf([SENTENCE, SENTENCE]))
