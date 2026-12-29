"""The web API that the page calls. Run: uv run --env-file .env uvicorn docrecall.api:app --reload

Reading a PDF or answering can take a while, so both reply with events: lines of JSON sent as they happen.
"""

import json
import logging
import os
import queue
import threading
import uuid
from collections.abc import Callable, Iterator
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, StringConstraints

from docrecall import storage
from docrecall.agent import Answer, ask
from docrecall.embeddings import LOCAL, embedder, local_model
from docrecall.ingest import MAX_UPLOAD_MB, Document, PdfError, build_document, check_upload, load_document
from docrecall.models import LimitReached

MAX_QUESTIONS = 10
MAX_QUESTION_LENGTH = 500
MAX_EARLIER_ANSWER_LENGTH = 2000
UPLOADS_IN_MEMORY = 10
MAX_CHAT_LENGTH = 300_000  # characters of JSON, sources included

app = FastAPI(title="DocRecall")
# Browsers let only this page read our replies. Programs that are not browsers ignore this.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.environ.get("PAGE_URL", "http://localhost:5173")],
    allow_methods=["GET", "POST", "PUT"],
    allow_headers=["Content-Type", "Chat-Id"],
)

BOOK = load_document(Path(__file__).parent.parent / "book")
if embedder() is LOCAL:
    local_model()  # loaded once at the start: two visitors loading it at the same time would not fit in memory

uploads: dict[str, Document] = {}  # the newest ones, oldest first. The database has the others.
reading = threading.Lock()  # held while a PDF is read


class Exchange(BaseModel):
    question: str
    answer: str


class Question(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_LENGTH)]
    history: list[Exchange] = []
    document_id: str | None = None  # None means the book


class FinishedExchange(BaseModel):
    question: str
    answer: Answer
    saved: bool  # True for a sample run that was only shown again


class Chat(BaseModel):
    exchanges: Annotated[list[FinishedExchange], Field(max_length=MAX_QUESTIONS)]
    document_id: str | None = None


# In a header, because addresses end up in logs and this id opens the chat
ChatId = Annotated[uuid.UUID, Header()]


def keep_in_memory(document_id: str, doc: Document) -> None:
    uploads[document_id] = doc
    if len(uploads) > UPLOADS_IN_MEMORY:
        uploads.pop(next(iter(uploads)), None)


def find_upload(document_id: str) -> Document | None:
    doc = uploads.get(document_id)
    if doc is None and (doc := storage.load_document(document_id)):
        keep_in_memory(document_id, doc)
    return doc


def stream_events(work: Callable[[Callable[[dict], None]], dict]) -> StreamingResponse:
    """Runs work in the background. Sends each event it reports, then the event it returns."""
    events = queue.Queue()

    def run() -> None:
        try:
            last = work(events.put)
        except PdfError as error:
            last = {"type": "error", "message": str(error)}
        except LimitReached as limit:
            message = f"Busy right now. Try again in {limit.seconds} seconds."
            if limit.daily:
                message = "Today's free limit is used up. Please come back later."
            last = {"type": "limit", "message": message, "daily": limit.daily}
        except Exception:
            logging.exception("Request failed")
            last = {"type": "error", "message": "Something went wrong. Please try again."}
        events.put(last)
        events.put(None)

    def lines() -> Iterator[str]:
        while (event := events.get()) is not None:
            yield json.dumps(event) + "\n"

    threading.Thread(target=run, daemon=True).start()
    return StreamingResponse(lines(), media_type="application/x-ndjson")


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "max_pages": embedder().max_pages}


@app.post("/ask")
def ask_question(body: Question) -> StreamingResponse:
    if len(body.history) >= MAX_QUESTIONS:
        raise HTTPException(429, f"You have asked {MAX_QUESTIONS} questions, the limit for one chat.")
    doc = find_upload(body.document_id) if body.document_id else BOOK
    if doc is None:
        raise HTTPException(404, "Your PDF is no longer kept here. Please upload it again.")
    history = [(e.question[:MAX_QUESTION_LENGTH], e.answer[:MAX_EARLIER_ANSWER_LENGTH]) for e in body.history]

    def work(send: Callable[[dict], None]) -> dict:
        answer = ask(body.question, history, doc, on_event=send)
        return {"type": "answer", **asdict(answer)}

    return stream_events(work)


@app.post("/documents")
async def upload_document(request: Request) -> StreamingResponse:
    data = bytearray()
    async for part in request.stream():
        data += part
        if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
            raise HTTPException(413, f"This PDF is larger than {MAX_UPLOAD_MB} MB.")
    if not reading.acquire(blocking=False):
        raise HTTPException(503, "Another PDF is being read. Please try again in a minute.")

    def work(send: Callable[[dict], None]) -> dict:
        try:
            pages = check_upload(bytes(data))
            doc = build_document(
                "uploaded by the user",
                pages,
                on_progress=lambda done, total: send({"type": "reading", "done": done, "total": total}),
            )
            document_id = uuid.uuid4().hex
            keep_in_memory(document_id, doc)
            try:
                storage.save_document(document_id, doc)
            except Exception:  # the PDF still works until the server restarts
                logging.exception("Could not save the PDF")
            return {"type": "ready", "document_id": document_id, "pages": len(pages)}
        finally:
            reading.release()

    return stream_events(work)


@app.get("/chat")
def open_chat(chat_id: ChatId) -> dict:
    """The chat's exchanges, or null when it is not kept."""
    return {"exchanges": storage.load_chat(str(chat_id))}


@app.put("/chat", status_code=204)
def save_chat(chat_id: ChatId, chat: Chat) -> None:
    if not storage.enabled():
        raise HTTPException(503, "Chats are not kept, because no database is set up.")
    if len(chat.model_dump_json()) > MAX_CHAT_LENGTH:
        raise HTTPException(413, "This chat is too long to keep.")
    storage.save_chat(str(chat_id), chat.model_dump()["exchanges"], chat.document_id)
