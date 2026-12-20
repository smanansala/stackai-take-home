"""Request and response models. They follow the query contract in eval/HARNESS_README.md."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MAX_QUESTION_CHARS = 2000


class FileStatus(BaseModel):
    file: str
    status: Literal["ok", "error"]
    pages: int = 0
    chunks: int = 0
    ocr_pages: int = 0
    unreadable_pages: list[int] = Field(default_factory=list)
    warning: str | None = None
    error: str | None = None


class IngestResponse(BaseModel):
    files: list[FileStatus]
    embedded_chunks: int = 0
    total_chunks: int = 0
    warnings: list[str] = Field(default_factory=list)


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class QueryRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)
    history: list[ChatTurn] = Field(default_factory=list)
    retrieval_only: bool = False


class Citation(BaseModel):
    file: str
    page: int
    page_start: int
    page_end: int
    ingested_at: str | None = None
    ocr: bool = False


class RetrievedChunk(BaseModel):
    file: str
    page_start: int
    page_end: int
    heading_path: list[str] = Field(default_factory=list)
    text: str = ""
    score: float = 0.0
    similarity: float | None = None
    ocr: bool = False
    ingested_at: str | None = None
    chunk_index: int | None = None  # position in its file
    neighbor: bool = False  # added because it sits next to a result (D52), not found by search


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0


class QueryResponse(BaseModel):
    answer: str = ""
    refused: bool = False
    refusal_reason: Literal["insufficient_evidence", "policy"] | None = None
    intent: Literal["smalltalk", "question"] = "question"
    citations: list[Citation] = Field(default_factory=list)
    retrieved: list[RetrievedChunk] = Field(default_factory=list)
    latency_ms: float = 0.0
    usage: Usage = Field(default_factory=Usage)
    notes: list[str] = Field(default_factory=list)
    unsupported_claims: list[str] = Field(default_factory=list)
    standalone_question: str | None = None
