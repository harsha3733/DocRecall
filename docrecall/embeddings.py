"""Turns text into numbers, so that passages with similar meanings can be found.

OpenAI does it when OPENAI_API_KEY has a value. Without it, a free model runs on our own machine: slower, so its limits
are lower. The other companies' keys are not used here.
"""

import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

import numpy as np
from openai import OpenAI

if TYPE_CHECKING:
    from fastembed import TextEmbedding

PASSAGES_PER_REQUEST = 100
OPENAI_LENGTH = 512  # a third of the full length, so the book's index stays small
# The free model was trained to find passages for questions that start with these words
QUESTION_PREFIX = "Represent this sentence for searching relevant passages: "


@cache
def openai_client() -> OpenAI:
    # It waits and tries again by itself when OpenAI is busy
    return OpenAI(api_key=os.environ["OPENAI_API_KEY"].strip(), timeout=30, max_retries=5)


def openai_embed(texts: list[str]) -> Iterator[np.ndarray]:
    for start in range(0, len(texts), PASSAGES_PER_REQUEST):
        batch = texts[start : start + PASSAGES_PER_REQUEST]
        reply = openai_client().embeddings.create(model="text-embedding-3-small", input=batch, dimensions=OPENAI_LENGTH)
        yield np.array([item.embedding for item in reply.data], dtype="float32")


@cache
def local_model() -> "TextEmbedding":
    from fastembed import TextEmbedding  # here, because loading it slows the start of a small server

    return TextEmbedding("BAAI/bge-small-en-v1.5")


def local_embed(texts: list[str]) -> Iterator[np.ndarray]:
    # One at a time was as fast as batches and used 35 MB less memory
    for vector in local_model().embed(texts, batch_size=1):
        yield np.array([vector], dtype="float32")


@dataclass(frozen=True)
class Embedder:
    name: str  # also in the name of the book's index file, because each one needs its own
    length: int  # how many numbers per text
    embed: Callable[[list[str]], Iterator[np.ndarray]]  # gives the texts' numbers in groups, one row per text
    question_prefix: str
    max_pages: int  # the largest PDF a visitor may upload
    max_characters: int


OPENAI = Embedder("openai", OPENAI_LENGTH, openai_embed, "", max_pages=100, max_characters=400_000)
LOCAL = Embedder("local", 384, local_embed, QUESTION_PREFIX, max_pages=20, max_characters=80_000)


def embedder() -> Embedder:
    return OPENAI if os.environ.get("OPENAI_API_KEY", "").strip() else LOCAL
