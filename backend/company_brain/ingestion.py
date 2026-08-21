from collections.abc import AsyncIterator

from company_brain.index import InMemoryLexicalCodeIndex
from company_brain.models import IngestionReport, SourceDocument
from company_brain.protocols import RepositorySource
from company_brain.repository import LocalRepository


class LocalCodebaseIngestor:
    async def ingest(
        self, repository: RepositorySource
    ) -> AsyncIterator[SourceDocument]:
        async for document in repository.discover():
            yield document


class RepositoryIngestionPipeline:
    def __init__(
        self,
        ingestor: LocalCodebaseIngestor,
        indexer: InMemoryLexicalCodeIndex,
    ) -> None:
        self._ingestor = ingestor
        self._indexer = indexer

    async def run(self, repository: LocalRepository) -> IngestionReport:
        documents = [
            document async for document in self._ingestor.ingest(repository)
        ]
        self._indexer.set_repository_stats(
            repository_id=repository.identifier,
            revision=repository.revision,
            discovered_files=repository.discovered_files,
            skipped_files=repository.skipped_files,
            redacted_files=repository.redacted_files,
            skipped_by_reason=dict(repository.skipped_by_reason),
        )

        async def stream() -> AsyncIterator[SourceDocument]:
            for document in documents:
                yield document

        return await self._indexer.index(stream())
