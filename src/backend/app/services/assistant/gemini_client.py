"""The only module that talks to the Gemini API.

Everything else in the assistant depends on the small ``LLMClient`` and ``ToolCallingClient``
protocols below, not on the SDK. Tests pass a fake client, so they never make network calls or
need an API key.

Design points:
- The API key comes from ``settings.gemini_api_key`` (environment variable ``GEMINI_API_KEY``).
  It is never logged and never included in error messages.
- Every failure (missing key, network error, timeout, quota, server error) is raised as
  ``LLMUnavailableError``, so callers handle one exception type.
- The JSON call returns the raw model text. Parsing and validation happen in
  ``grounded_answer.py``, so malformed output is caught by our own code and not by the SDK.
- The tool loop never lets the SDK run tools by itself. Each call goes through the ``execute``
  callback, which decides what is allowed and runs it as the signed-in user.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Protocol, runtime_checkable

from google import genai
from google.genai import types
from google.genai.errors import APIError

from app.config import settings


class LLMUnavailableError(Exception):
    """The model could not be called or returned no usable response."""


class LLMClient(Protocol):
    def generate(self, *, system_instruction: str, prompt: str, response_schema: Any) -> str:
        """Return the model's raw text, constrained to ``response_schema`` where supported."""
        ...


# Runs one tool call for the model and returns a JSON-compatible result.
ToolExecutor = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass(frozen=True)
class ToolRunResult:
    text: str  # the model's final reply; "" when it never produced one
    tool_calls: int  # how many tool calls were executed


@runtime_checkable
class ToolCallingClient(Protocol):
    async def run_with_tools(
        self,
        *,
        system_instruction: str,
        prompt: str,
        tools: list[types.FunctionDeclaration],
        execute: ToolExecutor,
        max_steps: int,
    ) -> ToolRunResult:
        """Let the model call ``tools`` through ``execute`` until it replies with text."""
        ...


class GeminiClient:
    def __init__(self, api_key: str, model: str, timeout_ms: int) -> None:
        if not api_key:
            raise LLMUnavailableError("GEMINI_API_KEY is not configured")
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=timeout_ms),
        )
        self._model = model

    def generate(self, *, system_instruction: str, prompt: str, response_schema: Any) -> str:
        try:
            response = self._client.models.generate_content(
                model=self._model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    # Temperature 0: the same question and context should give the same answer.
                    temperature=0.0,
                    response_mime_type="application/json",
                    response_schema=response_schema,
                ),
            )
        except APIError as exc:
            # Status code only: the message can echo request details, and we never log the key.
            raise LLMUnavailableError(f"Gemini API returned HTTP {exc.code}") from exc
        except Exception as exc:  # network, DNS, timeout: the SDK does not wrap every transport error
            raise LLMUnavailableError(f"Gemini request failed: {type(exc).__name__}") from exc

        # An empty or blocked reply comes back as "" and is rejected as malformed by the parser.
        return response.text or ""

    async def run_with_tools(
        self,
        *,
        system_instruction: str,
        prompt: str,
        tools: list[types.FunctionDeclaration],
        execute: ToolExecutor,
        max_steps: int,
    ) -> ToolRunResult:
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=0.0,
            tools=[types.Tool(function_declarations=tools)],
            # We run the calls ourselves so every one passes through ``execute``.
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        contents: list[types.Content] = [types.Content(role="user", parts=[types.Part(text=prompt)])]
        calls_made = 0

        for _ in range(max_steps):
            try:
                response = await self._client.aio.models.generate_content(
                    model=self._model,
                    contents=contents,
                    config=config,
                )
            except APIError as exc:
                raise LLMUnavailableError(f"Gemini API returned HTTP {exc.code}") from exc
            except Exception as exc:
                raise LLMUnavailableError(f"Gemini request failed: {type(exc).__name__}") from exc

            calls = response.function_calls or []
            candidate = response.candidates[0] if response.candidates else None
            if not calls or candidate is None or candidate.content is None:
                return ToolRunResult(text=response.text or "", tool_calls=calls_made)

            contents.append(candidate.content)
            results: list[types.Part] = []
            for call in calls:
                outcome = await execute(call.name or "", dict(call.args or {}))
                calls_made += 1
                results.append(types.Part.from_function_response(name=call.name or "", response=outcome))
            contents.append(types.Content(role="user", parts=results))

        # Step limit reached without a text reply: report it as no answer, never a guess.
        return ToolRunResult(text="", tool_calls=calls_made)


@lru_cache(maxsize=1)
def get_default_client() -> GeminiClient:
    """Build the client from settings once per process."""
    return GeminiClient(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
        timeout_ms=settings.gemini_timeout_ms,
    )
