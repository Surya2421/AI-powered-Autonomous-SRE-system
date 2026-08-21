import json

import httpx
import pytest
from pydantic import BaseModel, ConfigDict

from services import LLMResponseValidationError, OpenRouterProvider


class StructuredAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: str


@pytest.mark.asyncio
async def test_openrouter_sends_strict_schema_and_validates_response():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"answer":"validated"}'}}]},
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenRouterProvider(
        "secret-test-value",
        "https://openrouter.test/api/v1",
        "provider/model",
        client=client,
    )
    try:
        result = await provider.generate_structured(
            system_prompt="Return supplied data only.",
            messages=[{"role": "user", "content": "boundary input"}],
            response_model=StructuredAnswer,
        )
    finally:
        await client.aclose()

    payload = json.loads(requests[0].content)
    assert requests[0].url.path == "/api/v1/chat/completions"
    assert requests[0].headers["authorization"] == "Bearer secret-test-value"
    assert payload["model"] == "provider/model"
    assert payload["provider"]["require_parameters"] is True
    assert payload["response_format"]["type"] == "json_schema"
    assert payload["response_format"]["json_schema"]["strict"] is True
    assert result.answer == "validated"


@pytest.mark.asyncio
async def test_openrouter_rejects_invalid_structured_output():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"unexpected":"value"}'}}]},
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenRouterProvider("key", "https://openrouter.test/api/v1", "model", client=client)
    try:
        with pytest.raises(LLMResponseValidationError):
            await provider.generate_structured(
                system_prompt="Validate.",
                messages=[{"role": "user", "content": "boundary input"}],
                response_model=StructuredAnswer,
            )
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_openrouter_retries_transient_status():
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(503, json={"error": "temporary"})
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"answer":"ok"}'}}]},
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenRouterProvider(
        "key",
        "https://openrouter.test/api/v1",
        "model",
        max_retries=1,
        client=client,
    )
    try:
        result = await provider.generate_structured(
            system_prompt="Validate.",
            messages=[{"role": "user", "content": "boundary input"}],
            response_model=StructuredAnswer,
        )
    finally:
        await client.aclose()

    assert attempts == 2
    assert result.answer == "ok"
