from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol

from company_brain.models import IngestionReport, RetrievedContext, SourceDocument
from models import Incident, InvestigationResult


class RepositorySource(Protocol):
    @property
    def identifier(self) -> str: ...

    @property
    def revision(self) -> str: ...

    async def discover(self) -> AsyncIterator[SourceDocument]: ...


class CodebaseIngestor(Protocol):
    async def ingest(self, repository: RepositorySource) -> AsyncIterator[SourceDocument]: ...


class CodeIndexer(Protocol):
    async def index(
        self, documents: AsyncIterator[SourceDocument]
    ) -> IngestionReport: ...

    def is_indexed(self, repository_id: str | None = None) -> bool: ...


class CodeRetriever(Protocol):
    async def retrieve_code(
        self,
        incident: Incident,
        investigation: InvestigationResult,
        query: str,
        limit: int = 10,
        repository_id: str | None = None,
    ) -> RetrievedContext: ...


class DocumentationRetriever(Protocol):
    async def retrieve_documentation(
        self, query: str, limit: int = 10
    ) -> RetrievedContext: ...


class PolicyRetriever(Protocol):
    async def retrieve_policies(
        self, action_type: str, target: str
    ) -> RetrievedContext: ...


class IncidentMemoryRetriever(Protocol):
    async def retrieve_similar_incidents(
        self, incident: Incident, limit: int = 10
    ) -> RetrievedContext: ...
