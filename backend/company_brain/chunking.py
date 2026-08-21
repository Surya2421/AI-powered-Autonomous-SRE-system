from __future__ import annotations

import hashlib
import re

from company_brain.models import IndexedChunk, SourceDocument


class CodeAwareChunker:
    _boundary_patterns = (
        re.compile(r"^\s*(?:async\s+)?def\s+[A-Za-z_][A-Za-z0-9_]*\s*\("),
        re.compile(r"^\s*class\s+[A-Za-z_][A-Za-z0-9_]*"),
        re.compile(
            r"^\s*(?:export\s+)?(?:async\s+)?(?:function|class|interface|type|enum)\s+"
        ),
        re.compile(
            r"^\s*(?:public|private|protected|static|final|abstract|async|export|func|fn)"
            r"(?:\s+[A-Za-z_][A-Za-z0-9_<>,?\[\]]*)*\s+[A-Za-z_][A-Za-z0-9_]*\s*\("
        ),
        re.compile(r"^#{1,6}\s+\S"),
        re.compile(r"^\s*\[[^\]]+\]\s*$"),
    )

    def __init__(self, *, max_lines: int = 120, overlap_lines: int = 12) -> None:
        if max_lines < 10:
            raise ValueError("max_lines must be at least 10")
        if overlap_lines < 0 or overlap_lines >= max_lines:
            raise ValueError("overlap_lines must be between 0 and max_lines - 1")
        self.max_lines = max_lines
        self.overlap_lines = overlap_lines

    def chunk(self, document: SourceDocument) -> list[IndexedChunk]:
        lines = document.content.splitlines()
        if not lines:
            return []
        starts = [1]
        for number, line in enumerate(lines, start=1):
            if number > 1 and any(pattern.search(line) for pattern in self._boundary_patterns):
                starts.append(number)
        starts = sorted(set(starts))
        sections: list[tuple[int, int]] = []
        for index, start in enumerate(starts):
            end = starts[index + 1] - 1 if index + 1 < len(starts) else len(lines)
            sections.extend(self._split_range(start, end))
        return [self._make_chunk(document, lines, start, end) for start, end in sections]

    def _split_range(self, start: int, end: int) -> list[tuple[int, int]]:
        if end - start + 1 <= self.max_lines:
            return [(start, end)]
        ranges: list[tuple[int, int]] = []
        cursor = start
        step = self.max_lines - self.overlap_lines
        while cursor <= end:
            window_end = min(end, cursor + self.max_lines - 1)
            ranges.append((cursor, window_end))
            if window_end == end:
                break
            cursor += step
        return ranges

    @staticmethod
    def _make_chunk(
        document: SourceDocument, lines: list[str], start: int, end: int
    ) -> IndexedChunk:
        content = "\n".join(lines[start - 1 : end])
        identity = (
            f"{document.repository_id}:{document.revision}:{document.path}:{start}:{end}"
        )
        chunk_id = hashlib.sha256(identity.encode()).hexdigest()[:24]
        metadata = dict(document.metadata)
        metadata["logical_boundary"] = start == 1 or bool(content.strip())
        return IndexedChunk(
            chunk_id=chunk_id,
            repository_id=document.repository_id,
            revision=document.revision,
            path=document.path,
            language=document.language,
            content=content,
            source_uri=document.source_uri,
            line_start=start,
            line_end=end,
            ingested_at=document.ingested_at,
            metadata=metadata,
        )
