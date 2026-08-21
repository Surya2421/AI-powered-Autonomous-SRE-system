from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import AsyncIterator
from dataclasses import dataclass

from company_brain.chunking import CodeAwareChunker
from company_brain.models import (
    CodeIntelligenceStatus,
    IndexedChunk,
    IngestionReport,
    RetrievedChunk,
    RetrievedContext,
    SourceDocument,
)
from models import Incident, InvestigationResult


@dataclass(slots=True)
class _Snapshot:
    revision: str
    chunks: dict[str, IndexedChunk]
    term_frequencies: dict[str, Counter[str]]
    document_frequencies: Counter[str]
    average_length: float


class InMemoryLexicalCodeIndex:
    """Process-local lexical index. It stores and returns only ingested chunks."""

    def __init__(self, chunker: CodeAwareChunker | None = None) -> None:
        self._chunker = chunker or CodeAwareChunker()
        self._snapshots: dict[str, _Snapshot] = {}
        self._active_repository_id: str | None = None
        self._pending_repository_stats: dict[str, object] = {}

    def set_repository_stats(
        self,
        *,
        repository_id: str,
        revision: str,
        discovered_files: int,
        skipped_files: int,
        redacted_files: int,
        skipped_by_reason: dict[str, int],
    ) -> None:
        self._pending_repository_stats = {
            "repository_id": repository_id,
            "revision": revision,
            "discovered_files": discovered_files,
            "skipped_files": skipped_files,
            "redacted_files": redacted_files,
            "skipped_by_reason": skipped_by_reason,
        }

    async def index(
        self, documents: AsyncIterator[SourceDocument]
    ) -> IngestionReport:
        chunks: dict[str, IndexedChunk] = {}
        indexed_files: set[str] = set()
        repository_id: str | None = None
        revision: str | None = None
        async for document in documents:
            repository_id = repository_id or document.repository_id
            revision = revision or document.revision
            if document.repository_id != repository_id or document.revision != revision:
                raise ValueError("One index operation must contain one repository revision.")
            indexed_files.add(document.path)
            for chunk in self._chunker.chunk(document):
                chunks[chunk.chunk_id] = chunk
        if repository_id is None or revision is None:
            stats = self._pending_repository_stats
            repository_id = str(stats.get("repository_id", "unknown"))
            revision = str(stats.get("revision", "unversioned"))
            raise ValueError(
                f"Repository {repository_id}@{revision} contained no indexable text files."
            )

        term_frequencies: dict[str, Counter[str]] = {}
        document_frequencies: Counter[str] = Counter()
        total_terms = 0
        for chunk_id, chunk in chunks.items():
            terms = self.tokenize(f"{chunk.path} {chunk.content}")
            counts = Counter(terms)
            term_frequencies[chunk_id] = counts
            document_frequencies.update(counts.keys())
            total_terms += len(terms)
        average_length = total_terms / max(1, len(chunks))
        self._snapshots[repository_id] = _Snapshot(
            revision=revision,
            chunks=chunks,
            term_frequencies=term_frequencies,
            document_frequencies=document_frequencies,
            average_length=average_length,
        )
        self._active_repository_id = repository_id
        stats = self._pending_repository_stats
        return IngestionReport(
            repository_id=repository_id,
            revision=revision,
            discovered_files=int(stats.get("discovered_files", len(indexed_files))),
            indexed_files=len(indexed_files),
            indexed_chunks=len(chunks),
            skipped_files=int(stats.get("skipped_files", 0)),
            redacted_files=int(stats.get("redacted_files", 0)),
            skipped_by_reason=dict(stats.get("skipped_by_reason", {})),
        )

    def is_indexed(self, repository_id: str | None = None) -> bool:
        target = repository_id or self._active_repository_id
        return target is not None and target in self._snapshots

    async def retrieve_code(
        self,
        incident: Incident,
        investigation: InvestigationResult,
        query: str,
        limit: int = 10,
        repository_id: str | None = None,
    ) -> RetrievedContext:
        target = repository_id or self._active_repository_id
        if target is None or target not in self._snapshots:
            return RetrievedContext(
                status=CodeIntelligenceStatus.REPOSITORY_NOT_INDEXED,
                repository_id=target,
                queries=[query],
                summary="No repository has been indexed.",
            )
        snapshot = self._snapshots[target]
        query_terms = self.tokenize(query)
        if not query_terms:
            return RetrievedContext(
                status=CodeIntelligenceStatus.NO_RELEVANT_CONTEXT,
                repository_id=target,
                revision=snapshot.revision,
                queries=[query],
                summary="The retrieval query contained no searchable technical terms.",
            )

        scored: list[tuple[float, IndexedChunk, list[str]]] = []
        for chunk_id, chunk in snapshot.chunks.items():
            score, matched = self._score(snapshot, chunk_id, query_terms)
            if score <= 0:
                continue
            path_terms = set(self.tokenize(chunk.path))
            path_matches = sorted(set(query_terms) & path_terms)
            reasons: list[str] = []
            if path_matches:
                reasons.append(f"Path matched: {', '.join(path_matches[:5])}")
            content_matches = sorted(set(matched) - set(path_matches))
            if content_matches:
                reasons.append(f"Content matched: {', '.join(content_matches[:8])}")
            scored.append((score, chunk, reasons or ["Lexical content match"]))
        scored.sort(key=lambda item: (-item[0], item[1].path, item[1].line_start))
        selected = scored[: max(1, min(limit, 50))]
        chunks = [
            RetrievedChunk(
                **chunk.model_dump(),
                relevance=round(score, 6),
                reasons=reasons,
            )
            for score, chunk, reasons in selected
        ]
        if not chunks:
            return RetrievedContext(
                status=CodeIntelligenceStatus.NO_RELEVANT_CONTEXT,
                repository_id=target,
                revision=snapshot.revision,
                queries=[query],
                summary="No relevant code context found.",
            )
        return RetrievedContext(
            status=CodeIntelligenceStatus.COMPLETED,
            repository_id=target,
            revision=snapshot.revision,
            queries=[query],
            chunks=chunks,
            summary=f"Retrieved {len(chunks)} indexed code or documentation chunks.",
        )

    @staticmethod
    def tokenize(text: str) -> list[str]:
        expanded = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
        return [
            term
            for term in re.findall(r"[A-Za-z][A-Za-z0-9_./:-]{1,}", expanded.lower())
            if term not in _STOP_WORDS
        ]

    @staticmethod
    def _score(
        snapshot: _Snapshot, chunk_id: str, query_terms: list[str]
    ) -> tuple[float, list[str]]:
        counts = snapshot.term_frequencies[chunk_id]
        length = sum(counts.values())
        total_documents = len(snapshot.chunks)
        score = 0.0
        matched: list[str] = []
        k1 = 1.5
        b = 0.75
        for term in set(query_terms):
            frequency = counts.get(term, 0)
            if frequency == 0:
                continue
            matched.append(term)
            document_frequency = snapshot.document_frequencies[term]
            inverse_frequency = math.log(
                1 + (total_documents - document_frequency + 0.5) / (document_frequency + 0.5)
            )
            denominator = frequency + k1 * (
                1 - b + b * length / max(1.0, snapshot.average_length)
            )
            score += inverse_frequency * frequency * (k1 + 1) / denominator
        return score, matched


_STOP_WORDS = frozenset(
    {
        "and",
        "are",
        "but",
        "for",
        "from",
        "has",
        "have",
        "into",
        "not",
        "only",
        "that",
        "the",
        "this",
        "was",
        "were",
        "with",
    }
)
