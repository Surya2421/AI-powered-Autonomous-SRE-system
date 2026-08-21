from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath


@dataclass(frozen=True, slots=True)
class SecretPolicy:
    excluded_names: frozenset[str] = field(
        default_factory=lambda: frozenset(
            {
                ".env",
                ".env.local",
                ".env.development",
                ".env.production",
                ".env.test",
                "id_rsa",
                "id_dsa",
                "id_ed25519",
                "credentials.json",
                "service-account.json",
                ".npmrc",
                ".pypirc",
                ".netrc",
            }
        )
    )
    excluded_suffixes: tuple[str, ...] = (
        ".pem",
        ".key",
        ".p12",
        ".pfx",
        ".jks",
        ".keystore",
    )

    def is_secret_file(self, path: str) -> bool:
        name = PurePosixPath(path).name.lower()
        if name in self.excluded_names:
            return True
        if name.startswith(".env."):
            return True
        return name.endswith(self.excluded_suffixes)


class SecretRedactor:
    _private_key = re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
        re.DOTALL,
    )
    _assignment = re.compile(
        r"(?im)^(\s*[A-Z0-9_.-]*(?:SECRET|TOKEN|PASSWORD|PASSWD|API_KEY|PRIVATE_KEY)"
        r"[A-Z0-9_.-]*\s*[:=]\s*)([^\s#]+|[\"'][^\"']*[\"'])"
    )
    _bearer = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{12,}=*")
    _common_tokens = re.compile(
        r"\b(?:ghp_|github_pat_|sk-|AKIA)[A-Za-z0-9_\-]{12,}\b"
    )

    def redact(self, content: str) -> tuple[str, bool]:
        redacted = self._private_key.sub("[REDACTED_PRIVATE_KEY]", content)
        redacted = self._assignment.sub(r"\1[REDACTED]", redacted)
        redacted = self._bearer.sub("Bearer [REDACTED]", redacted)
        redacted = self._common_tokens.sub("[REDACTED_TOKEN]", redacted)
        return redacted, redacted != content
