"""The index on disk (D34): chunks, file records and the BM25 arrays. Everything is plain files."""
from __future__ import annotations

import json
import threading
from dataclasses import asdict
from pathlib import Path

from .bm25 import BM25
from .chunking import Chunk
from .settings import Settings
from .tokenizer import tokenize


class Store:
    def __init__(self, directory: str | Path, settings: Settings):
        self.dir = Path(directory)
        self.settings = settings
        self.chunks: list[Chunk] = []
        self.files: dict[str, dict] = {}
        self.bm25: BM25 = BM25.build([], settings.bm25_k1, settings.bm25_b)
        self.lock = threading.RLock()

    # --------------------------------------------------------------- load and save
    @classmethod
    def load(cls, directory: str | Path, settings: Settings) -> "Store":
        store = cls(directory, settings)
        chunks, files = store.dir / "chunks.jsonl", store.dir / "files.json"
        if chunks.exists() and files.exists():
            store.chunks = [Chunk(**json.loads(line)) for line in chunks.read_text().splitlines() if line]
            store.files = json.loads(files.read_text())
            if (store.dir / "bm25.npz").exists():
                store.bm25 = BM25.load(store.dir)
            if store.bm25.size != len(store.chunks):  # files disagree: rebuild from the chunks
                store.rebuild()
        return store

    def rebuild(self) -> None:
        docs = [tokenize(c.embed_text) for c in self.chunks]
        self.bm25 = BM25.build(docs, self.settings.bm25_k1, self.settings.bm25_b)

    def save(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.dir / "chunks.tmp"
        tmp.write_text("".join(json.dumps(asdict(c)) + "\n" for c in self.chunks))
        tmp.replace(self.dir / "chunks.jsonl")
        self.bm25.save(self.dir)
        tmp_f = self.dir / "files.tmp"
        tmp_f.write_text(json.dumps(self.files, indent=1))
        tmp_f.replace(self.dir / "files.json")

    def commit(self) -> None:
        """Rebuild the BM25 arrays from the chunks and write everything out."""
        with self.lock:
            self.rebuild()
            self.save()

    # --------------------------------------------------------------- files
    def has(self, name: str, sha256: str) -> bool:
        return self.files.get(name, {}).get("sha256") == sha256

    def replace_file(self, name: str, record: dict, chunks: list[Chunk]) -> None:
        """Drop any earlier chunks of this file and add the new ones. Call commit() afterwards."""
        with self.lock:
            self.chunks = [c for c in self.chunks if c.file != name] + chunks
            self.files[name] = record
