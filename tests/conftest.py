"""Tests never call OpenAI. This stand-in gives texts that share words similar numbers."""

import os
import re
import zlib
from types import SimpleNamespace

import numpy as np

os.environ["DATABASE_URL"] = ""  # tests never touch the real database
os.environ["OPENAI_API_KEY"] = "not a real key"  # chooses OpenAI, whose client is replaced below

from docrecall import embeddings  # noqa: E402


class FakeOpenAI:
    def __init__(self):
        self.embeddings = self  # so .embeddings.create works
        self.sent = []

    def create(self, model, input, dimensions):
        self.sent.append(input)
        return SimpleNamespace(data=[SimpleNamespace(embedding=self.numbers(text, dimensions)) for text in input])

    def numbers(self, text, dimensions):
        vector = np.full(dimensions, 1e-6)
        for word in re.findall(r"\w+", text.lower()):
            vector[zlib.crc32(word.encode()) % dimensions] += 1
        return list(vector / np.linalg.norm(vector))


FAKE = FakeOpenAI()
embeddings.openai_client = lambda: FAKE  # at import, because some tests build a document while loading
