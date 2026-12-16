"""The real GeminiClient tool loop, with the SDK replaced by a scripted fake. No network."""

import asyncio
from types import SimpleNamespace

import pytest
from google.genai import types

from app.services.assistant.gemini_client import GeminiClient, LLMUnavailableError


class FakeModels:
    def __init__(self, responses):
        self._responses = list(responses)
        self.requests: list[dict] = []

    async def generate_content(self, *, model, contents, config):
        self.requests.append({"model": model, "contents": list(contents), "config": config})
        if isinstance(self._responses[0], Exception):
            raise self._responses.pop(0)
        return self._responses.pop(0)


def client_with(responses) -> tuple[GeminiClient, FakeModels]:
    client = GeminiClient(api_key="test-key-not-real", model="test-model", timeout_ms=1000)
    models = FakeModels(responses)
    client._client = SimpleNamespace(aio=SimpleNamespace(models=models))
    return client, models


def call_reply(name: str, args: dict):
    content = types.Content(role="model", parts=[types.Part(function_call=types.FunctionCall(name=name, args=args))])
    return SimpleNamespace(
        function_calls=[types.FunctionCall(name=name, args=args)],
        candidates=[SimpleNamespace(content=content)],
        text=None,
    )


def text_reply(text: str):
    content = types.Content(role="model", parts=[types.Part(text=text)])
    return SimpleNamespace(function_calls=None, candidates=[SimpleNamespace(content=content)], text=text)


DECLARATION = types.FunctionDeclaration(
    name="search_tickets",
    description="Search tickets",
    parameters_json_schema={"type": "object", "properties": {"status": {"type": "string"}}},
)


def test_tool_result_is_sent_back_and_the_final_text_is_returned():
    executed = []

    async def execute(name, args):
        executed.append((name, args))
        return {"ok": True, "tickets": []}

    client, models = client_with([call_reply("search_tickets", {"status": "open"}), text_reply("You have none.")])

    result = asyncio.run(
        client.run_with_tools(
            system_instruction="be brief",
            prompt="what is open",
            tools=[DECLARATION],
            execute=execute,
            max_steps=4,
        )
    )

    assert result.text == "You have none."
    assert result.tool_calls == 1
    assert executed == [("search_tickets", {"status": "open"})]
    second_request = models.requests[1]["contents"]
    function_reply = second_request[-1].parts[0].function_response
    assert function_reply.name == "search_tickets"
    assert function_reply.response == {"ok": True, "tickets": []}


def test_the_sdk_never_runs_tools_itself():
    async def execute(name, args):
        return {"ok": True}

    client, models = client_with([text_reply("hello")])
    asyncio.run(
        client.run_with_tools(
            system_instruction="s", prompt="p", tools=[DECLARATION], execute=execute, max_steps=2
        )
    )

    config = models.requests[0]["config"]
    assert config.automatic_function_calling.disable is True
    assert [d.name for d in config.tools[0].function_declarations] == ["search_tickets"]


def test_hitting_the_step_limit_gives_no_text_rather_than_a_guess():
    async def execute(name, args):
        return {"ok": True}

    client, _ = client_with([call_reply("search_tickets", {}), call_reply("search_tickets", {})])
    result = asyncio.run(
        client.run_with_tools(system_instruction="s", prompt="p", tools=[DECLARATION], execute=execute, max_steps=2)
    )

    assert result.text == ""
    assert result.tool_calls == 2


def test_a_failed_model_call_is_reported_as_unavailable_without_the_key():
    async def execute(name, args):
        return {"ok": True}

    client, _ = client_with([RuntimeError("socket closed")])
    with pytest.raises(LLMUnavailableError, match="Gemini request failed: RuntimeError") as info:
        asyncio.run(
            client.run_with_tools(system_instruction="s", prompt="p", tools=[DECLARATION], execute=execute, max_steps=2)
        )
    assert "test-key-not-real" not in str(info.value)
