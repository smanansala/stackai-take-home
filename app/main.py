"""FastAPI app. Endpoints are added phase by phase (see docs/spec.md, Build phases)."""
from __future__ import annotations

import time

from fastapi import FastAPI, File, HTTPException, UploadFile

from .ingest import ingest_pdf
from .models import IngestResponse, QueryRequest, QueryResponse
from .mistral import Mistral, make_client
from .retrieval import search
from .settings import Settings, load_settings
from .store import Store

VERSION = "0.1.0"


_AUTO = object()


def create_app(settings: Settings | None = None, mistral: Mistral | None | object = _AUTO) -> FastAPI:
    app = FastAPI(title="Document Q&A", version=VERSION)
    app.state.settings = settings or load_settings()

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": VERSION}

    app.state.mistral = make_client(app.state.settings) if mistral is _AUTO else mistral
    app.state.store = Store.load(app.state.settings.data_dir, app.state.settings)

    @app.post("/ingest", response_model=IngestResponse)
    async def ingest(files: list[UploadFile] = File(...)) -> IngestResponse:
        store, settings = app.state.store, app.state.settings
        statuses = []
        for upload in files:
            data = await upload.read()
            statuses.append(ingest_pdf(store, upload.filename or "unnamed.pdf", data, settings))
        store.commit(app.state.mistral)
        warnings = []
        if app.state.mistral is None:
            warnings.append("MISTRAL_API_KEY is not set: chunks are indexed for keyword search only")
        if store.embed_error:
            warnings.append(f"embedding failed, chunks are searchable by keyword only until the next ingest: {store.embed_error}")
        return IngestResponse(files=statuses, embedded_chunks=store.embedded_count(), total_chunks=len(store.chunks),
                              warnings=warnings)

    @app.post("/query", response_model=QueryResponse)
    def query(request: QueryRequest) -> QueryResponse:
        if not request.retrieval_only:
            raise HTTPException(status_code=501, detail="Answer generation is not built yet (phase 5). "
                                                        "Send retrieval_only: true to search.")
        started = time.perf_counter()
        retrieved, notes = search(app.state.store, request.question, app.state.settings, app.state.mistral)
        return QueryResponse(retrieved=retrieved, intent="question", notes=notes,
                             latency_ms=round((time.perf_counter() - started) * 1000, 2))

    return app


app = create_app()
