"""Keeps chats and uploaded PDFs in a Postgres database, so they survive a refresh and a restart of the server.

There are no logins: whoever has a chat's long random id can read it. Everything is deleted 7 days after its last use.
Without DATABASE_URL nothing is kept.
"""

import os
from functools import cache

import faiss
import numpy as np
import psycopg
from psycopg.types.json import Json

from docrecall.embeddings import embedder
from docrecall.ingest import Chunk, Document

# json and not jsonb, because PDFs can contain characters that jsonb refuses
TABLES = """
CREATE TABLE IF NOT EXISTS documents (
    id text PRIMARY KEY,
    title text NOT NULL,
    embedder text NOT NULL,  -- which model made the vectors: questions must use the same one
    chunks json NOT NULL,
    vectors bytea NOT NULL,
    last_used timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS chats (
    id uuid PRIMARY KEY,
    exchanges json NOT NULL,
    last_used timestamptz NOT NULL DEFAULT now()
);
"""


# So that nobody can fill the free database, which holds 1 GB. A big PDF takes about 3 MB, a long chat 0.3 MB.
NEWEST_KEPT = {"chats": 1000, "documents": 150}


def enabled() -> bool:
    return bool(os.environ.get("DATABASE_URL", "").strip())


def connect() -> psycopg.Connection:
    # Neon sleeps when nobody uses it, and needs a moment to wake
    return psycopg.connect(os.environ["DATABASE_URL"].strip(), connect_timeout=15)


@cache
def create_tables() -> None:
    with connect() as db:
        db.execute(TABLES)


def open_database() -> psycopg.Connection:
    """Used as "with open_database() as db", which saves the changes and closes the connection at the end."""
    create_tables()
    return connect()


def delete_old(db: psycopg.Connection) -> None:
    for table, newest in NEWEST_KEPT.items():
        db.execute(f"DELETE FROM {table} WHERE last_used < now() - interval '7 days'")
        db.execute(f"DELETE FROM {table} WHERE id IN (SELECT id FROM {table} ORDER BY last_used DESC OFFSET %s)", (newest,))


def save_document(document_id: str, doc: Document) -> None:
    if not enabled():
        return
    chunks = Json([[c.text, c.page] for c in doc.chunks])
    vectors = doc.index.reconstruct_n(0, doc.index.ntotal).tobytes()
    with open_database() as db:
        delete_old(db)
        db.execute(
            "INSERT INTO documents (id, title, embedder, chunks, vectors) VALUES (%s, %s, %s, %s, %s)",
            (document_id, doc.title, embedder().name, chunks, vectors),
        )


def load_document(document_id: str) -> Document | None:
    if not enabled():
        return None
    with open_database() as db:
        row = db.execute(
            "SELECT title, chunks, vectors FROM documents"
            " WHERE id = %s AND embedder = %s AND last_used > now() - interval '7 days'",
            (document_id, embedder().name),
        ).fetchone()
    if row is None:
        return None
    title, chunks, vectors = row
    index = faiss.IndexFlatIP(embedder().length)
    index.add(np.frombuffer(vectors, dtype="float32").reshape(-1, embedder().length))
    return Document(title, [Chunk(text, page) for text, page in chunks], index)


def save_chat(chat_id: str, exchanges: list[dict], document_id: str | None) -> None:
    if not enabled():
        return
    with open_database() as db:
        db.execute(
            "INSERT INTO chats (id, exchanges) VALUES (%s, %s)"
            " ON CONFLICT (id) DO UPDATE SET exchanges = excluded.exchanges, last_used = now()"
            # An older save can arrive late. It has fewer answers, and must not replace a newer one
            " WHERE json_array_length(excluded.exchanges) >= json_array_length(chats.exchanges)",
            (chat_id, Json(exchanges)),
        )
        db.execute("UPDATE documents SET last_used = now() WHERE id = %s", (document_id,))
        delete_old(db)


def load_chat(chat_id: str) -> list[dict] | None:
    if not enabled():
        return None
    with open_database() as db:
        row = db.execute(
            "SELECT exchanges FROM chats WHERE id = %s AND last_used > now() - interval '7 days'", (chat_id,)
        ).fetchone()
    return row and row[0]
