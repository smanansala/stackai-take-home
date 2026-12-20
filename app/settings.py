"""Settings: everything that varies by document set lives here (D23)."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator

SETTINGS_ENV_VAR = "RAG_SETTINGS"


class Settings(BaseModel):
    # Chunking (D11, D15)
    chunk_target_tokens: int = Field(500, gt=0)
    chunk_cap_tokens: int = Field(600, gt=0)
    chunk_overlap_tokens: int = Field(60, ge=0)
    chars_per_token: float = Field(4.0, gt=0)
    chunk_min_tokens: int = Field(10, ge=0)

    # Page reading: headers, footers, headings, paragraphs
    margin_ratio: float = Field(0.08, gt=0, lt=0.5)
    repeat_line_ratio: float = Field(0.5, gt=0, le=1)
    section_repeat_min_pages: int = Field(3, ge=0)  # D43; 0 turns it off
    heading_size_ratio: float = Field(1.1, gt=1)
    ruled_table_min_width: float = Field(0.5, gt=0, le=1)  # D50: share of the page a horizontal rule must span
    ruled_table_max_words: float = Field(8.0, ge=0)  # average words per cell; above this it is prose. 0 turns it off
    heading_list_min: int = Field(3, ge=2)  # D49: this many same-level headings in a row are a list
    outline_min_match: float = Field(0.8, ge=0, le=1)  # D51: share of entries found on their page; 0 is off
    outline_min_entries: int = Field(3, ge=0)  # D51: use the PDF's outline if it has this many; 0 turns it off
    heading_max_chars: int = Field(150, gt=0)
    bold_heading_max_chars: int = Field(80, gt=0)
    paragraph_gap_ratio: float = Field(1.5, gt=0)
    heading_sentence_min_words: int = Field(8, gt=1)
    body_size_min_chars: int = Field(200, ge=0)
    column_gap_ems: float = Field(0.6, gt=0)  # a gap between two spans wider than this many font sizes starts a segment
    column_min_gutter: float = Field(3.0, gt=0)  # points of empty space that separate two columns
    column_min_words: float = Field(4.0, gt=0)  # average words per line a band needs to count as running text

    # Numbers drawn as small pictures beside the text (D48); sizes in points
    margin_number_max_width: float = Field(30.0, ge=0)  # 0 turns it off
    margin_number_max_height: float = Field(18.0, ge=0)
    margin_number_min_count: int = Field(3, gt=0)

    # Keyword search (D33, D34)
    bm25_k1: float = Field(1.5, gt=0)
    bm25_b: float = Field(0.75, ge=0, le=1)
    retrieval_top_k: int = Field(8, gt=0)

    # Retrieval and fusion (D16, D17, D18)
    retrieval_mode: Literal["keywords", "embeddings", "hybrid"] = "hybrid"
    refuse_similarity: float = 0.5
    refuse_keyword_coverage: float = 0.5
    neighbor_sources: int = Field(0, ge=0)  # D52: top results whose neighbouring passages the model also gets
    context_heading_levels: int = Field(2, ge=0)  # D52: nearest headings put in a passage's label; 0 is all
    answer_sources: int = 8
    max_upload_mb: float = Field(50.0, gt=0)
    history_turns: int = Field(6, ge=0)
    intent_check: bool = True
    evidence_check: bool = True
    candidate_pool: int = Field(30, gt=0)
    rrf_k: int = Field(10, gt=0)  # D17: low, so one search's best pick survives

    # Mistral API (D5)
    mistral_base_url: str = "https://api.mistral.ai/v1"
    mistral_timeout_s: float = Field(60.0, gt=0)
    mistral_max_retries: int = Field(4, ge=0)
    embed_batch_size: int = Field(16, gt=0)

    # OCR (D10): a page below ocr_min_chars has no text layer
    ocr_max_pixels: int = Field(40_000_000, gt=0)  # D45
    ocr_min_chars: int = Field(20, ge=0)
    ocr_min_confidence: float = Field(60, ge=0, le=100)

    # Mistral models, one per step. Aliases; confirm against the API in phase 4.
    embed_model: str = "mistral-embed"
    small_model: str = "mistral-small-latest"
    large_model: str = "mistral-medium-latest"
    context_document_info: bool = True  # D13: file name and stated version in each passage's context

    # Where the index lives on disk
    data_dir: str = "data"

    @model_validator(mode="after")
    def _check_sizes(self) -> "Settings":
        if self.chunk_cap_tokens < self.chunk_target_tokens:
            raise ValueError("chunk_cap_tokens must be at least chunk_target_tokens")
        if self.chunk_overlap_tokens >= self.chunk_target_tokens:
            raise ValueError("chunk_overlap_tokens must be smaller than chunk_target_tokens")
        return self


def load_settings(path: str | Path | None = None) -> Settings:
    """Read settings from `path`, else from $RAG_SETTINGS, else use the defaults."""
    chosen = path or os.environ.get(SETTINGS_ENV_VAR)
    if not chosen:
        return Settings()
    return Settings.model_validate_json(Path(chosen).read_text())
