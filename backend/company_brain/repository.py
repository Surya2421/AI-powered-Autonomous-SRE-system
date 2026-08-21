from __future__ import annotations

import os
from collections import Counter
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path

from company_brain.models import SourceDocument
from company_brain.security import SecretPolicy, SecretRedactor

DEFAULT_EXCLUDED_DIRECTORIES = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".next",
        ".nuxt",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        "__pycache__",
        "node_modules",
        "dist",
        "build",
        "coverage",
        "target",
        "vendor",
        ".venv",
        "venv",
    }
)

DEFAULT_BINARY_SUFFIXES = frozenset(
    {
        ".7z",
        ".avi",
        ".bin",
        ".class",
        ".dll",
        ".doc",
        ".docx",
        ".exe",
        ".gif",
        ".gz",
        ".ico",
        ".jar",
        ".jpeg",
        ".jpg",
        ".mov",
        ".mp3",
        ".mp4",
        ".o",
        ".pdf",
        ".png",
        ".pyc",
        ".so",
        ".tar",
        ".webp",
        ".woff",
        ".woff2",
        ".xls",
        ".xlsx",
        ".zip",
    }
)

LANGUAGES = {
    ".c": "c",
    ".cpp": "cpp",
    ".cs": "csharp",
    ".css": "css",
    ".go": "go",
    ".graphql": "graphql",
    ".h": "c",
    ".hpp": "cpp",
    ".html": "html",
    ".ini": "ini",
    ".java": "java",
    ".js": "javascript",
    ".json": "json",
    ".jsx": "javascript",
    ".kt": "kotlin",
    ".md": "markdown",
    ".php": "php",
    ".properties": "properties",
    ".proto": "protobuf",
    ".py": "python",
    ".rb": "ruby",
    ".rs": "rust",
    ".sh": "shell",
    ".sql": "sql",
    ".toml": "toml",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".txt": "text",
    ".xml": "xml",
    ".yaml": "yaml",
    ".yml": "yaml",
}


@dataclass(frozen=True, slots=True)
class RepositoryFilter:
    excluded_directories: frozenset[str] = DEFAULT_EXCLUDED_DIRECTORIES
    binary_suffixes: frozenset[str] = DEFAULT_BINARY_SUFFIXES
    include_suffixes: frozenset[str] | None = None
    max_file_bytes: int = 1_000_000
    secret_policy: SecretPolicy = field(default_factory=SecretPolicy)

    def reject_path(self, relative_path: str, size: int) -> str | None:
        path = Path(relative_path)
        if self.secret_policy.is_secret_file(relative_path):
            return "secret_file"
        if path.suffix.lower() in self.binary_suffixes:
            return "binary_extension"
        if self.include_suffixes is not None and path.suffix.lower() not in self.include_suffixes:
            return "not_included"
        if size > self.max_file_bytes:
            return "too_large"
        return None


class LocalRepository:
    """Read-only local repository source. It never executes or modifies repository content."""

    def __init__(
        self,
        root: str | Path,
        *,
        identifier: str | None = None,
        revision: str | None = None,
        filter_rules: RepositoryFilter | None = None,
        redactor: SecretRedactor | None = None,
    ) -> None:
        self.root = Path(root).expanduser().resolve()
        if not self.root.is_dir():
            raise ValueError("Repository path does not exist or is not a directory.")
        self._identifier = identifier or self.root.name
        self._revision = revision or self._read_git_revision() or "unversioned"
        self.filter_rules = filter_rules or RepositoryFilter()
        self.redactor = redactor or SecretRedactor()
        self.discovered_files = 0
        self.skipped_files = 0
        self.redacted_files = 0
        self.skipped_by_reason: Counter[str] = Counter()

    @property
    def identifier(self) -> str:
        return self._identifier

    @property
    def revision(self) -> str:
        return self._revision

    async def discover(self) -> AsyncIterator[SourceDocument]:
        for directory, names, files in os.walk(self.root, followlinks=False):
            names[:] = sorted(
                name
                for name in names
                if name not in self.filter_rules.excluded_directories
                and not (Path(directory) / name).is_symlink()
            )
            for name in sorted(files):
                path = Path(directory) / name
                if path.is_symlink():
                    self._skip("symlink")
                    continue
                self.discovered_files += 1
                relative = path.relative_to(self.root).as_posix()
                try:
                    size = path.stat().st_size
                except OSError:
                    self._skip("unreadable")
                    continue
                reason = self.filter_rules.reject_path(relative, size)
                if reason:
                    self._skip(reason)
                    continue
                try:
                    raw = path.read_bytes()
                except OSError:
                    self._skip("unreadable")
                    continue
                if b"\x00" in raw:
                    self._skip("binary_content")
                    continue
                try:
                    content = raw.decode("utf-8-sig")
                except UnicodeDecodeError:
                    self._skip("non_utf8")
                    continue
                redacted, changed = self.redactor.redact(content)
                if changed:
                    self.redacted_files += 1
                line_count = max(1, len(redacted.splitlines()))
                yield SourceDocument(
                    repository_id=self.identifier,
                    revision=self.revision,
                    path=relative,
                    language=LANGUAGES.get(path.suffix.lower(), "text"),
                    content=redacted,
                    source_uri=f"repo://{self.identifier}/{relative}",
                    line_end=line_count,
                    metadata={"redacted": changed, "size_bytes": size},
                )

    def _skip(self, reason: str) -> None:
        self.skipped_files += 1
        self.skipped_by_reason[reason] += 1

    def _read_git_revision(self) -> str | None:
        head = self.root / ".git" / "HEAD"
        try:
            value = head.read_text(encoding="utf-8").strip()
            if value.startswith("ref: "):
                ref = self.root / ".git" / value[5:]
                return ref.read_text(encoding="utf-8").strip()[:40]
            return value[:40] if value else None
        except OSError:
            return None
