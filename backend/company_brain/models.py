from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from models.domain import utc_now


class CodeIntelligenceStatus(StrEnum):
    COMPLETED = "completed"
    NO_RELEVANT_CONTEXT = "no_relevant_context"
    REPOSITORY_NOT_INDEXED = "repository_not_indexed"
    FAILED = "failed"


class SourceDocument(BaseModel):
    repository_id: str
    revision: str
    path: str
    language: str
    content: str
    source_uri: str
    line_start: int = Field(default=1, ge=1)
    line_end: int = Field(ge=1)
    ingested_at: datetime = Field(default_factory=utc_now)
    metadata: dict[str, Any] = Field(default_factory=dict)


class IndexedChunk(BaseModel):
    chunk_id: str
    repository_id: str
    revision: str
    path: str
    language: str
    content: str
    source_uri: str
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    ingested_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)


class RetrievedChunk(IndexedChunk):
    relevance: float = Field(ge=0)
    reasons: list[str] = Field(default_factory=list)


class RetrievedContext(BaseModel):
    status: CodeIntelligenceStatus
    repository_id: str | None = None
    revision: str | None = None
    queries: list[str] = Field(default_factory=list)
    chunks: list[RetrievedChunk] = Field(default_factory=list)
    summary: str
    errors: list[str] = Field(default_factory=list)
    retrieved_at: datetime = Field(default_factory=utc_now)


class IngestionReport(BaseModel):
    repository_id: str
    revision: str
    discovered_files: int
    indexed_files: int
    indexed_chunks: int
    skipped_files: int
    redacted_files: int
    skipped_by_reason: dict[str, int] = Field(default_factory=dict)
    completed_at: datetime = Field(default_factory=utc_now)
