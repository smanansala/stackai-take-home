"""FastAPI app. Endpoints are added phase by phase (see docs/spec.md, Build phases)."""
from __future__ import annotations

import time

from fastapi import FastAPI, File, HTTPException, UploadFile

from .ingest import ingest_pdf
from .models import IngestResponse, QueryRequest, QueryResponse
from .retrieval import keyword_search
from .settings import Settings, load_settings
from .store import Store

VERSION = "0.1.0"


def create_app(settings: Settings | None = None) -> FastAPI:
    app = FastAPI(title="Document Q&A", version=VERSION)
    app.state.settings = settings or load_settings()

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": VERSION}

    app.state.store = Store.load(app.state.settings.data_dir, app.state.settings)

    @app.post("/ingest", response_model=IngestResponse)
    async def ingest(files: list[UploadFile] = File(...)) -> IngestResponse:
        store, settings = app.state.store, app.state.settings
        statuses = []
        for upload in files:
            data = await upload.read()
            statuses.append(ingest_pdf(store, upload.filename or "unnamed.pdf", data, settings))
        store.commit()
        return IngestResponse(files=statuses)

    @app.post("/query", response_model=QueryResponse)
    def query(request: QueryRequest) -> QueryResponse:
        if not request.retrieval_only:
            raise HTTPException(status_code=501, detail="Answer generation is not built yet (phase 5). "
                                                        "Send retrieval_only: true to search.")
        started = time.perf_counter()
        retrieved = keyword_search(app.state.store, request.question, app.state.settings.retrieval_top_k)
        return QueryResponse(retrieved=retrieved, intent="question",
                             latency_ms=round((time.perf_counter() - started) * 1000, 2))

    return app


app = create_app()
