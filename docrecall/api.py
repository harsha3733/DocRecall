"""The web API that the page calls. Run: uv run --env-file .env uvicorn docrecall.api:app --reload

Reading a PDF or answering can take a while, so both reply with events: lines of JSON sent as they happen.
"""

import asyncio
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
from fastapi.responses import JSONResponse, StreamingResponse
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

MAX_BODY = 2_000_000  # bytes, for everything except a PDF
UPLOAD_SECONDS = 120
QUESTIONS_AT_ONCE = 8  # each one holds one of the server's 40 threads until it is answered
UPLOADS_AT_ONCE = 4  # each one holds up to 10 MB of memory while it arrives

app = FastAPI(title="DocRecall")


class RefuseBigBodies:
    """FastAPI would read a body of any size into memory. This reads it first, and stops when it gets too big."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] == "/documents":  # receive_file has its own limit
            return await self.app(scope, receive, send)
        body, more = b"", True
        while more:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body += message.get("body", b"")
            more = message.get("more_body", False)
            if len(body) > MAX_BODY:
                return await JSONResponse({"detail": "This request is too big."}, 413)(scope, receive, send)
        whole = [{"type": "http.request", "body": body}]

        async def receive_again():
            return whole.pop() if whole else await receive()

        await self.app(scope, receive_again, send)


app.add_middleware(RefuseBigBodies)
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
receiving = threading.BoundedSemaphore(UPLOADS_AT_ONCE)
answering = threading.BoundedSemaphore(QUESTIONS_AT_ONCE)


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
async def health() -> dict:
    return {"status": "ok", "max_pages": embedder().max_pages}


@app.post("/ask")
def ask_question(body: Question) -> StreamingResponse:
    if len(body.history) >= MAX_QUESTIONS:
        raise HTTPException(429, f"You have asked {MAX_QUESTIONS} questions, the limit for one chat.")
    try:
        doc = find_upload(body.document_id) if body.document_id else BOOK
    except Exception as error:
        logging.exception("Could not load the PDF")
        raise HTTPException(503, "Your PDF could not be opened right now. Please try again in a minute.") from error
    if doc is None:
        raise HTTPException(404, "Your PDF is no longer kept here. Please upload it again.")
    history = [(e.question[:MAX_QUESTION_LENGTH], e.answer[:MAX_EARLIER_ANSWER_LENGTH]) for e in body.history]

    if not answering.acquire(blocking=False):
        raise HTTPException(503, "Many people are asking right now. Please try again in a minute.")

    def work(send: Callable[[dict], None]) -> dict:
        try:
            answer = ask(body.question, history, doc, on_event=send)
            return {"type": "answer", **asdict(answer)}
        finally:
            answering.release()

    return stream_events(work)


async def receive_file(request: Request) -> bytes:
    if not receiving.acquire(blocking=False):
        raise HTTPException(503, "Many PDFs are arriving right now. Please try again in a minute.")
    try:
        data = bytearray()
        async with asyncio.timeout(UPLOAD_SECONDS):
            async for part in request.stream():
                data += part
                if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
                    raise HTTPException(413, f"This PDF is larger than {MAX_UPLOAD_MB} MB.")
        return bytes(data)
    except TimeoutError as error:
        raise HTTPException(408, "The upload took too long. Please try again.") from error
    finally:
        receiving.release()


@app.post("/documents")
async def upload_document(request: Request) -> StreamingResponse:
    data = await receive_file(request)
    if not reading.acquire(blocking=False):
        raise HTTPException(503, "Another PDF is being read. Please try again in a minute.")

    def work(send: Callable[[dict], None]) -> dict:
        try:
            pages = check_upload(data)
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
