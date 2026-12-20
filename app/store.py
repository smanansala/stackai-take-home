"""The index on disk (D34): chunks, file records and the BM25 arrays. Everything is plain files."""
from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import asdict
from pathlib import Path

import numpy as np

from .bm25 import BM25
from .chunking import Chunk
from .mistral import Mistral, MistralError
from .settings import Settings
from .tokenizer import VERSION as TOKENIZER_VERSION, tokenize


class Store:
    def __init__(self, directory: str | Path, settings: Settings):
        self.dir = Path(directory)
        self.settings = settings
        self.chunks: list[Chunk] = []
        self.files: dict[str, dict] = {}
        self.bm25: BM25 = BM25.build([], settings.bm25_k1, settings.bm25_b)
        self.lock = threading.RLock()
        self.cache: dict[str, np.ndarray] = {}  # sha1 of embed_text -> unit vector (D36)
        self.embeddings: np.ndarray | None = None  # one row per chunk, or None while some are missing
        self.embed_error: str | None = None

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
            version = store.dir / "tokenizer.txt"
            stale = not version.exists() or version.read_text().strip() != str(TOKENIZER_VERSION)
            if stale or store.bm25.size != len(store.chunks):  # old terms, or files disagree: rebuild from the chunks
                store.rebuild()
            store.load_embeddings()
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
        (self.dir / "tokenizer.txt").write_text(str(TOKENIZER_VERSION))
        tmp_f = self.dir / "files.tmp"
        tmp_f.write_text(json.dumps(self.files, indent=1))
        tmp_f.replace(self.dir / "files.json")

    # --------------------------------------------------------------- embeddings (D36)
    @staticmethod
    def key(chunk: Chunk) -> str:
        return hashlib.sha1(chunk.embed_text.encode()).hexdigest()

    def _assemble(self) -> None:
        keys = [self.key(c) for c in self.chunks]
        if keys and all(k in self.cache for k in keys):
            self.embeddings = np.stack([self.cache[k] for k in keys]).astype(np.float32)
        else:
            self.embeddings = None

    def load_embeddings(self) -> None:
        path = self.dir / "embeddings.npz"
        if path.exists():
            with np.load(path, allow_pickle=False) as z:
                self.cache = {str(k): v for k, v in zip(z["keys"], z["vectors"])}
        self._assemble()

    def update_embeddings(self, client: Mistral, batch: int = 64) -> None:
        """Embed the chunks that are not in the cache. Progress is kept if a call fails part way."""
        self.embed_error = None
        todo: dict[str, str] = {}
        for c in self.chunks:
            k = self.key(c)
            if k not in self.cache:
                todo.setdefault(k, c.embed_text)
        items = list(todo.items())
        try:
            for i in range(0, len(items), batch):
                part = items[i:i + batch]
                vectors = client.embed([t for _, t in part])
                for (k, _), v in zip(part, vectors):
                    v = np.asarray(v, dtype=np.float32)
                    self.cache[k] = v / (np.linalg.norm(v) or 1.0)
        except MistralError as exc:
            self.embed_error = str(exc)
        self._assemble()

    def save_embeddings(self) -> None:
        live = {self.key(c) for c in self.chunks}
        self.cache = {k: v for k, v in self.cache.items() if k in live}  # drop vectors of replaced chunks
        if not self.cache:
            return
        keys = sorted(self.cache)
        tmp = self.dir / "embeddings.tmp.npz"
        np.savez_compressed(tmp, keys=np.array(keys), vectors=np.stack([self.cache[k] for k in keys]))
        tmp.replace(self.dir / "embeddings.npz")

    def embedded_count(self) -> int:
        return sum(self.key(c) in self.cache for c in self.chunks)

    def commit(self, client: Mistral | None = None) -> None:
        """Rebuild the BM25 arrays, embed new chunks if there is a client, and write everything out."""
        with self.lock:
            self.rebuild()
            if client is not None:
                self.update_embeddings(client)
            else:
                self._assemble()
            self.save()
            self.save_embeddings()

    # --------------------------------------------------------------- files
    def has(self, name: str, sha256: str) -> bool:
        return self.files.get(name, {}).get("sha256") == sha256

    def replace_file(self, name: str, record: dict, chunks: list[Chunk]) -> None:
        """Drop any earlier chunks of this file and add the new ones. Call commit() afterwards."""
        with self.lock:
            self.chunks = [c for c in self.chunks if c.file != name] + chunks
            self.files[name] = record
