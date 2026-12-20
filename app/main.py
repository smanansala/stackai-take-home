"""FastAPI app. Endpoints are added phase by phase (see docs/spec.md, Build phases)."""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from .ingest import ingest_pdf
from .models import FileStatus, IngestResponse, QueryRequest, QueryResponse
from .mistral import Mistral, MistralError, make_client
from .pipeline import run_query
from .retrieval import search
from .settings import Settings, load_settings
from .store import Store

VERSION = "0.1.0"
PAGE = Path(__file__).parent / "static" / "index.html"
log = logging.getLogger("rag")


_AUTO = object()


def create_app(settings: Settings | None = None, mistral: Mistral | None | object = _AUTO) -> FastAPI:
    app = FastAPI(title="Document Q&A", version=VERSION)
    app.state.settings = settings or load_settings()

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": VERSION}

    app.state.mistral = make_client(app.state.settings) if mistral is _AUTO else mistral
    app.state.store = Store.load(app.state.settings.data_dir, app.state.settings)

    @app.get("/", include_in_schema=False)
    def page() -> FileResponse:
        # no-cache: otherwise a browser can keep showing an older page after an update
        return FileResponse(PAGE, media_type="text/html", headers={"Cache-Control": "no-cache"})

    @app.get("/documents")
    def documents() -> dict:
        store = app.state.store
        return {"files": [{"file": name, "pages": rec.get("pages", 0), "chunks": rec.get("chunks", 0),
                           "ocr_pages": rec.get("ocr_pages", 0), "ingested_at": rec.get("ingested_at")}
                          for name, rec in sorted(store.files.items())],
                "chunks": len(store.chunks), "embedded_chunks": store.embedded_count()}

    @app.post("/ingest", response_model=IngestResponse)
    async def ingest(files: list[UploadFile] = File(...)) -> IngestResponse:
        store, settings = app.state.store, app.state.settings
        statuses = []
        started = time.perf_counter()
        for upload in files:
            name = Path((upload.filename or "unnamed.pdf").replace("\\", "/")).name or "unnamed.pdf"
            data = await upload.read()
            if not data:
                statuses.append(FileStatus(file=name, status="error", error="the file is empty"))
            elif len(data) > settings.max_upload_mb * 1024 * 1024:
                statuses.append(FileStatus(file=name, status="error",
                                           error=f"the file is larger than the {settings.max_upload_mb:g} MB limit"))
            else:
                try:
                    statuses.append(ingest_pdf(store, name, data, settings))
                except Exception as exc:  # one bad file must not lose the others in the same request
                    log.exception("ingest failed for %s", name)
                    statuses.append(FileStatus(file=name, status="error", error=f"could not be processed: {exc}"))
        store.commit(app.state.mistral)
        log.info(json.dumps({"event": "ingest", "files": len(statuses), "failed": sum(s.status != "ok" for s in statuses),
                             "chunks": len(store.chunks), "embedded": store.embedded_count(),
                             "ms": round((time.perf_counter() - started) * 1000)}))
        warnings = []
        if app.state.mistral is None:
            warnings.append("MISTRAL_API_KEY is not set: chunks are indexed for keyword search only")
        if store.embed_error:
            warnings.append(f"embedding failed, chunks are searchable by keyword only until the next ingest: {store.embed_error}")
        return IngestResponse(files=statuses, embedded_chunks=store.embedded_count(), total_chunks=len(store.chunks),
                              warnings=warnings)

    @app.post("/query", response_model=QueryResponse)
    def query(request: QueryRequest) -> QueryResponse:
        started = time.perf_counter()
        store, settings, client = app.state.store, app.state.settings, app.state.mistral
        if request.retrieval_only:
            retrieved, notes = search(store, request.question, settings, client)
            response = QueryResponse(retrieved=retrieved, intent="question", notes=notes)
        else:
            if client is None:
                raise HTTPException(status_code=503, detail="MISTRAL_API_KEY is not set, so answers cannot be "
                                                            "generated. Use retrieval_only: true to search.")
            try:
                response = run_query(store, request, settings, client)
            except MistralError as exc:
                raise HTTPException(status_code=502, detail=f"The language model call failed: {exc}")
        response.latency_ms = round((time.perf_counter() - started) * 1000, 2)
        log.info(json.dumps({"event": "query", "question": request.question[:300], "intent": response.intent,
                             "refused": response.refused, "reason": response.refusal_reason,
                             "citations": len(response.citations), "retrieved": len(response.retrieved),
                             "input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens,
                             "notes": response.notes, "ms": response.latency_ms}))
        return response

    return app


app = create_app()
