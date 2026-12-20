"""FastAPI app. Endpoints are added phase by phase (see docs/spec.md, Build phases)."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException

from .models import IngestResponse, QueryRequest, QueryResponse
from .settings import Settings, load_settings

VERSION = "0.1.0"


def create_app(settings: Settings | None = None) -> FastAPI:
    app = FastAPI(title="Document Q&A", version=VERSION)
    app.state.settings = settings or load_settings()

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": VERSION}

    @app.post("/ingest", response_model=IngestResponse)
    def ingest() -> IngestResponse:
        raise HTTPException(status_code=501, detail="Ingestion is not built yet (phase 3).")

    @app.post("/query", response_model=QueryResponse)
    def query(request: QueryRequest) -> QueryResponse:
        raise HTTPException(status_code=501, detail="Query is not built yet (phase 3).")

    return app


app = create_app()
