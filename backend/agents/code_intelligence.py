from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from company_brain import (
    CodeIntelligenceStatus,
    CodeRetriever,
    RetrievedChunk,
    RetrievedContext,
    SecretRedactor,
)
from models import Incident, InvestigationResult
from services.llm import LLMProvider, LLMProviderError


class RetrievalQueryPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    queries: list[str] = Field(min_length=1, max_length=5)


class RepositoryCodeIntelligenceAgent:
    """Finds indexed repository context; it does not diagnose or execute code."""

    def __init__(
        self,
        retriever: CodeRetriever,
        llm_provider: LLMProvider | None = None,
        *,
        max_queries: int = 5,
    ) -> None:
        self._retriever = retriever
        self._llm_provider = llm_provider
        self._max_queries = max(1, min(max_queries, 8))
        self._redactor = SecretRedactor()

    async def retrieve_context(
        self,
        incident: Incident,
        investigation: InvestigationResult,
        *,
        query: str | None = None,
        limit: int = 10,
        repository_id: str | None = None,
    ) -> RetrievedContext:
        signals = self._extract_signals(incident, investigation)
        deterministic_queries = self._deterministic_queries(incident, signals, query)
        errors: list[str] = []
        queries = deterministic_queries
        if self._llm_provider is not None:
            try:
                llm_queries = await self._plan_queries(incident, signals)
                queries = self._unique([*deterministic_queries, *llm_queries])[
                    : self._max_queries
                ]
            except LLMProviderError as exc:
                errors.append(f"LLM query planning failed safely: {exc}")

        contexts = [
            await self._retriever.retrieve_code(
                incident,
                investigation,
                item,
                limit=limit,
                repository_id=repository_id,
            )
            for item in queries
        ]
        not_indexed = next(
            (
                item
                for item in contexts
                if item.status == CodeIntelligenceStatus.REPOSITORY_NOT_INDEXED
            ),
            None,
        )
        if not_indexed is not None:
            not_indexed.queries = queries
            not_indexed.errors.extend(errors)
            return not_indexed

        merged: dict[str, RetrievedChunk] = {}
        for context in contexts:
            for chunk in context.chunks:
                existing = merged.get(chunk.chunk_id)
                if existing is None or chunk.relevance > existing.relevance:
                    merged[chunk.chunk_id] = chunk.model_copy(deep=True)
                elif existing is not None:
                    existing.reasons = self._unique(
                        [*existing.reasons, *chunk.reasons]
                    )
        ranked = sorted(
            merged.values(),
            key=lambda item: (-item.relevance, item.path, item.line_start),
        )[: max(1, min(limit, 50))]
        repository = contexts[0].repository_id if contexts else repository_id
        revision = contexts[0].revision if contexts else None
        if not ranked:
            return RetrievedContext(
                status=CodeIntelligenceStatus.NO_RELEVANT_CONTEXT,
                repository_id=repository,
                revision=revision,
                queries=queries,
                summary="No relevant code context found.",
                errors=errors,
            )
        return RetrievedContext(
            status=CodeIntelligenceStatus.COMPLETED,
            repository_id=repository,
            revision=revision,
            queries=queries,
            chunks=ranked,
            summary=f"Retrieved {len(ranked)} verified repository chunks.",
            errors=errors,
        )

    def _extract_signals(
        self, incident: Incident, investigation: InvestigationResult
    ) -> list[str]:
        values: list[str] = [
            incident.service,
            incident.title,
            incident.description or "",
            *incident.labels.keys(),
            *incident.labels.values(),
            investigation.summary,
        ]
        for evidence in investigation.evidence:
            values.extend(
                [
                    evidence.summary,
                    evidence.source,
                    evidence.producer,
                    *self._string_values(evidence.raw_observation),
                ]
            )
        for hypothesis in investigation.hypotheses:
            values.append(hypothesis.statement)
        sanitized: list[str] = []
        for value in values:
            redacted, _ = self._redactor.redact(str(value))
            if redacted.strip():
                sanitized.append(redacted[:1_000])
        return self._unique(sanitized)

    def _deterministic_queries(
        self, incident: Incident, signals: list[str], query: str | None
    ) -> list[str]:
        queries: list[str] = []
        if query:
            sanitized, _ = self._redactor.redact(query)
            if sanitized.strip():
                queries.append(sanitized[:1_000])
        queries.append(f"{incident.service} {incident.title}")
        terms = self._technical_terms(" ".join(signals))
        if terms:
            queries.append(" ".join(terms[:24]))
        queries.extend(signals[:2])
        return self._unique(queries)[: self._max_queries]

    async def _plan_queries(
        self, incident: Incident, signals: list[str]
    ) -> list[str]:
        assert self._llm_provider is not None
        response = await self._llm_provider.generate_structured(
            system_prompt=(
                "Generate repository search queries only. Use only supplied sanitized "
                "signals. Do not invent file paths, code, root causes, or repository "
                "content. Return short technical queries for lexical search."
            ),
            messages=[
                {
                    "role": "user",
                    "content": (
                        f"Service: {incident.service}\n"
                        f"Signals:\n- " + "\n- ".join(signals[:40])
                    ),
                }
            ],
            response_model=RetrievalQueryPlan,
            metadata={
                "incident_id": str(incident.id),
                "operation": "code-intelligence-query-planning",
            },
        )
        sanitized: list[str] = []
        for query in response.queries:
            redacted, _ = self._redactor.redact(query)
            if redacted.strip():
                sanitized.append(redacted[:1_000])
        return sanitized

    @staticmethod
    def _string_values(value: Any) -> list[str]:
        result: list[str] = []
        stack = [value]
        while stack and len(result) < 50:
            current = stack.pop()
            if isinstance(current, str):
                result.append(current)
            elif isinstance(current, dict):
                stack.extend(current.values())
            elif isinstance(current, list):
                stack.extend(current)
        return result

    @staticmethod
    def _technical_terms(text: str) -> list[str]:
        terms = re.findall(
            r"[A-Za-z_][A-Za-z0-9_./:-]{2,}", text.replace("\\", "/")
        )
        return RepositoryCodeIntelligenceAgent._unique(
            [term.lower() for term in terms if term.lower() not in _STOP_WORDS]
        )

    @staticmethod
    def _unique(values: list[str]) -> list[str]:
        return list(dict.fromkeys(value for value in values if value.strip()))


_STOP_WORDS = frozenset(
    {
        "and",
        "are",
        "for",
        "from",
        "into",
        "only",
        "that",
        "the",
        "this",
        "was",
        "were",
        "with",
    }
)
