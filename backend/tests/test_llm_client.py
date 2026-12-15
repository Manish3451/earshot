"""The LLM client is tested against a fake HTTP server: no network, no cost."""

import json

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.core.llm import BudgetExceeded, LLMClient, LLMError, parse_json


def make_client(handler, **overrides) -> LLMClient:
    settings = Settings(llm_api_key=SecretStr("test"), llm_max_retries=2, **overrides)
    return LLMClient(settings, transport=httpx.MockTransport(handler))


def reply(content="hi", tool_calls=None, cost=0.001):
    msg = {"role": "assistant", "content": content}
    if tool_calls:
        msg["tool_calls"] = tool_calls
    return httpx.Response(
        200,
        json={
            "model": "m",
            "choices": [{"message": msg}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "cost": cost},
        },
    )


async def test_chat_parses_content_usage_and_cost():
    client = make_client(lambda req: reply("hello"))
    r = await client.chat([{"role": "user", "content": "x"}])
    assert (r.content, r.input_tokens, r.output_tokens, r.cost_usd) == ("hello", 10, 5, 0.001)
    assert client.meter.calls == 1


async def test_chat_parses_tool_calls():
    tc = [{"id": "c1", "type": "function", "function": {"name": "add", "arguments": json.dumps({"a": 1})}}]
    client = make_client(lambda req: reply("", tool_calls=tc))
    r = await client.chat([{"role": "user", "content": "x"}])
    assert r.tool_calls[0].name == "add" and r.tool_calls[0].arguments == {"a": 1}


async def test_retries_then_succeeds(monkeypatch):
    monkeypatch.setattr("asyncio.sleep", _no_sleep)
    calls = iter([httpx.Response(503, text="busy"), reply("ok")])
    client = make_client(lambda req: next(calls))
    assert (await client.chat([{"role": "user", "content": "x"}])).content == "ok"


async def test_gives_up_after_retries(monkeypatch):
    monkeypatch.setattr("asyncio.sleep", _no_sleep)
    client = make_client(lambda req: httpx.Response(429, text="slow down"))
    with pytest.raises(LLMError, match="3 attempts"):
        await client.chat([{"role": "user", "content": "x"}])


async def test_client_error_is_not_retried():
    seen = []
    client = make_client(lambda req: seen.append(1) or httpx.Response(400, text="bad"))
    with pytest.raises(LLMError, match="HTTP 400"):
        await client.chat([{"role": "user", "content": "x"}])
    assert len(seen) == 1


async def test_budget_cap_stops_calls():
    client = make_client(lambda req: reply(cost=0.6), llm_max_cost_usd=1.0)
    await client.chat([{"role": "user", "content": "x"}])
    await client.chat([{"role": "user", "content": "x"}])
    with pytest.raises(BudgetExceeded):
        await client.chat([{"role": "user", "content": "x"}])


def test_parse_json_handles_fences_and_prose():
    assert parse_json('Sure!\n```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('result: {"b": [1, 2]} done') == {"b": [1, 2]}
    with pytest.raises(LLMError):
        parse_json("no json here")


async def _no_sleep(_):
    return None
