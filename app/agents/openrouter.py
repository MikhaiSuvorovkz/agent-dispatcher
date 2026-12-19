from typing import Any

import httpx2

from app.agents.base import Agent, AgentError, LogFn
from app.models import ReasoningEffort


class OpenRouterAgent(Agent):
    """Sends the task to a model through the OpenRouter chat completions API."""

    name = "openrouter"
    description = (
        "Sends the task to an OpenRouter model; pass its id (provider/model) as `model`. "
        "Requires OPENROUTER_API_KEY."
    )

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://openrouter.ai/api/v1",
        timeout_seconds: float = 60.0,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("OpenRouter API key must not be empty")
        self._api_key = api_key
        self._base_url = base_url
        self._timeout_seconds = timeout_seconds
        # Tests pass a mock transport, so no real HTTP request is made.
        self._transport = transport

    async def run(
        self,
        task: str,
        model: str,
        reasoning_effort: ReasoningEffort,
        log: LogFn,
    ) -> str:
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": task}],
            "reasoning": {"effort": str(reasoning_effort)},
        }
        await log(f"Sending request to OpenRouter (model={model})")

        try:
            async with httpx2.AsyncClient(
                base_url=self._base_url,
                timeout=self._timeout_seconds,
                transport=self._transport,
            ) as client:
                response = await client.post(
                    "/chat/completions",
                    json=payload,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                )
        except httpx2.TimeoutException as exc:
            raise AgentError(
                f"OpenRouter did not respond within {self._timeout_seconds:g} s"
            ) from exc
        except httpx2.RequestError as exc:
            raise AgentError(f"Could not reach OpenRouter: {type(exc).__name__}") from exc

        try:
            if response.is_error:
                raise AgentError(
                    f"OpenRouter returned HTTP {response.status_code}: {_error_message(response)}"
                )
            content, usage = _parse_completion(response)
        except AgentError as exc:
            # Error texts quote the upstream response, which we do not control:
            # make sure the API key cannot reach the run's error even if it is echoed back.
            raise AgentError(str(exc).replace(self._api_key, "***")) from exc

        if usage:
            await log(
                f"Received response: {usage.get('prompt_tokens')} prompt tokens, "
                f"{usage.get('completion_tokens')} completion tokens"
            )
        return content


def _error_message(response: httpx2.Response) -> str:
    """Pull a readable message out of an OpenRouter error response."""
    try:
        return str(response.json()["error"]["message"])
    except (ValueError, KeyError, TypeError):
        return response.text[:200] or response.reason_phrase


def _parse_completion(response: httpx2.Response) -> tuple[str, dict[str, Any] | None]:
    """Return the answer text and token usage from a chat completion response."""
    try:
        data = response.json()
    except ValueError as exc:
        raise AgentError("OpenRouter returned a response that is not JSON") from exc

    # OpenRouter may answer 200 OK with an error object, e.g. when the provider fails.
    if isinstance(data, dict) and "error" in data:
        error = data["error"]
        message = error.get("message", "unknown error") if isinstance(error, dict) else error
        raise AgentError(f"OpenRouter returned an error: {message}")

    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise AgentError("OpenRouter response has an unexpected format") from exc

    if not content:
        raise AgentError("OpenRouter returned an empty answer")
    return content, data.get("usage")
