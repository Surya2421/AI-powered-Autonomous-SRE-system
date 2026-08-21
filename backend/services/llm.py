from __future__ import annotations

import asyncio
import json
from typing import Any, Protocol, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


class LLMProvider(Protocol):
    async def generate_structured(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, str]],
        response_model: type[T],
        metadata: dict[str, Any] | None = None,
    ) -> T: ...


class LLMProviderError(RuntimeError):
    pass


class LLMProviderNotConfiguredError(LLMProviderError):
    pass


class LLMTransientError(LLMProviderError):
    pass


class LLMResponseValidationError(LLMProviderError):
    pass


class OpenRouterProvider:
    """OpenRouter chat-completions transport with strict structured-output validation."""

    _transient_statuses = frozenset({408, 409, 429, 500, 502, 503, 504})

    def __init__(
        self,
        api_key: str | None,
        base_url: str,
        model: str | None,
        *,
        timeout_seconds: float = 45.0,
        max_retries: int = 2,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._timeout_seconds = timeout_seconds
        self._max_retries = max(0, max_retries)
        self._client = client

    @property
    def configured(self) -> bool:
        return bool(self._api_key and self._model)

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, str]],
        response_model: type[T],
        metadata: dict[str, Any] | None = None,
    ) -> T:
        if not self._api_key:
            raise LLMProviderNotConfiguredError("OPENROUTER_API_KEY is not configured.")
        if not self._model:
            raise LLMProviderNotConfiguredError("OPENROUTER_MODEL is not configured.")

        schema_name = response_model.__name__.lower()[:64]
        payload = {
            "model": self._model,
            "messages": [{"role": "system", "content": system_prompt}, *messages],
            "temperature": 0,
            "stream": False,
            "provider": {"require_parameters": True},
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": schema_name,
                    "strict": True,
                    "schema": response_model.model_json_schema(),
                },
            },
        }
        response = await self._post_with_retries(payload)
        try:
            body = response.json()
            content = body["choices"][0]["message"]["content"]
            if isinstance(content, str):
                parsed = json.loads(content)
            elif isinstance(content, dict):
                parsed = content
            else:
                raise TypeError("message content is neither a JSON string nor an object")
            return response_model.model_validate(parsed)
        except (KeyError, IndexError, TypeError, json.JSONDecodeError, ValidationError) as exc:
            raise LLMResponseValidationError(
                "OpenRouter returned a response that does not match the required schema."
            ) from exc

    async def _post_with_retries(self, payload: dict[str, Any]) -> httpx.Response:
        client = self._client or httpx.AsyncClient(timeout=self._timeout_seconds)
        owns_client = self._client is None
        try:
            for attempt in range(self._max_retries + 1):
                try:
                    response = await client.post(
                        f"{self._base_url}/chat/completions",
                        headers={
                            "Authorization": f"Bearer {self._api_key}",
                            "Content-Type": "application/json",
                        },
                        json=payload,
                    )
                except (httpx.TimeoutException, httpx.NetworkError) as exc:
                    if attempt >= self._max_retries:
                        raise LLMTransientError("OpenRouter request failed after retries.") from exc
                    await asyncio.sleep(0.5 * (2**attempt))
                    continue

                if response.status_code in self._transient_statuses:
                    if attempt >= self._max_retries:
                        raise LLMTransientError(
                            "OpenRouter returned transient status "
                            f"{response.status_code} after retries."
                        )
                    await asyncio.sleep(0.5 * (2**attempt))
                    continue
                if response.is_error:
                    raise LLMProviderError(
                        f"OpenRouter request failed with status {response.status_code}."
                    )
                return response
        finally:
            if owns_client:
                await client.aclose()

        raise LLMTransientError("OpenRouter request did not complete.")
