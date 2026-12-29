"""These need a real Postgres that may be emptied, so they run only when TEST_DATABASE_URL is set, as on GitHub."""

import os
import uuid

import psycopg
import pytest

from docrecall import storage
from docrecall.ingest import build_document, search

URL = os.environ.get("TEST_DATABASE_URL")
needs_database = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")
CHAT = str(uuid.UUID(int=1))
EXCHANGES = [{"question": "Größe?", "answer": {"text": "Ten [1].\x00"}, "saved": False}]


@pytest.fixture
def database(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", URL)
    storage.create_tables()
    with psycopg.connect(URL) as db:
        db.execute("TRUNCATE chats, documents")


def make_older(days):
    with psycopg.connect(URL) as db:
        for table in ("chats", "documents"):
            db.execute(f"UPDATE {table} SET last_used = last_used - make_interval(days => %s)", (days,))


def document():
    return build_document("Topics", [("iv", "Cats hunt mice.\x00"), ("2", "Volcanoes throw out lava.")])


@needs_database
def test_a_document_comes_back_and_can_be_searched(database):
    storage.save_document("d1", document())
    loaded = storage.load_document("d1")
    assert (loaded.title, loaded.chunks) == ("Topics", document().chunks)
    assert search(loaded, "lava", k=1)[0].page == "2"


@needs_database
def test_a_document_made_by_another_model_is_not_used(database, monkeypatch):
    storage.save_document("d1", document())
    monkeypatch.setenv("OPENAI_API_KEY", "")
    assert storage.load_document("d1") is None


@needs_database
def test_a_chat_comes_back_as_last_saved(database):
    storage.save_chat(CHAT, [], None)
    storage.save_chat(CHAT, EXCHANGES, None)
    assert storage.load_chat(CHAT) == EXCHANGES
    assert storage.load_chat(str(uuid.UUID(int=2))) is None


@needs_database
def test_everything_is_gone_after_seven_days(database):
    storage.save_document("d1", document())
    storage.save_chat(CHAT, EXCHANGES, "d1")
    make_older(days=8)
    assert storage.load_chat(CHAT) is None
    assert storage.load_document("d1") is None
    storage.save_chat(str(uuid.UUID(int=2)), [], None)
    with psycopg.connect(URL) as db:
        assert db.execute("SELECT (SELECT count(*) FROM documents), (SELECT count(*) FROM chats)").fetchone() == (0, 1)


@needs_database
def test_a_late_older_save_does_not_replace_a_newer_one(database):
    storage.save_chat(CHAT, EXCHANGES * 2, None)
    storage.save_chat(CHAT, EXCHANGES, None)
    assert len(storage.load_chat(CHAT)) == 2


@needs_database
def test_only_the_newest_rows_are_kept(database, monkeypatch):
    monkeypatch.setattr(storage, "NEWEST_KEPT", {"chats": 2, "documents": 1})
    for n in (1, 2, 3):
        storage.save_document(f"d{n}", document())
        storage.save_chat(str(uuid.UUID(int=n)), EXCHANGES, None)
    assert [storage.load_chat(str(uuid.UUID(int=n))) for n in (1, 2, 3)] == [None, EXCHANGES, EXCHANGES]
    assert storage.load_document("d1") is None and storage.load_document("d2") is None
    assert storage.load_document("d3") is not None


@needs_database
def test_asking_again_keeps_the_pdf_for_longer(database):
    storage.save_document("d1", document())
    make_older(days=6)
    storage.save_chat(CHAT, EXCHANGES, "d1")
    make_older(days=6)
    assert storage.load_document("d1") is not None


def test_without_a_database_nothing_is_kept(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", " ")
    storage.save_chat(CHAT, EXCHANGES, None)
    storage.save_document("d1", document())
    assert storage.load_chat(CHAT) is None
    assert storage.load_document("d1") is None
