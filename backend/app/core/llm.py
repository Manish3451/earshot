"""A small client for any OpenAI-compatible chat API (OpenRouter by default).

Why not the official SDK? Plain HTTP keeps every step visible: the request body,
retries, streaming and cost tracking are all in this one file.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import Settings, get_settings

log = logging.getLogger(__name__)

RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}


class LLMError(RuntimeError):
    """The model call failed after all retries, or the reply was unusable."""


class BudgetExceeded(LLMError):
    """Spending reached LLM_MAX_COST_USD; no further calls are made."""


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResult:
    content: str
    tool_calls: list[ToolCall]
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    latency_ms: float
    message: dict[str, Any] = field(repr=False, default_factory=dict)  # raw assistant message, for the next turn
    first_text_ms: float | None = None  # streaming only: when the first words arrived


@dataclass
class CostMeter:
    """Running total of tokens and dollars, with a hard cap."""

    limit_usd: float
    spent_usd: float = 0.0
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0

    def check(self) -> None:
        if self.spent_usd >= self.limit_usd:
            raise BudgetExceeded(f"spent ${self.spent_usd:.4f} of ${self.limit_usd:.2f} cap")

    def add(self, r: LLMResult) -> None:
        self.calls += 1
        self.spent_usd += r.cost_usd
        self.input_tokens += r.input_tokens
        self.output_tokens += r.output_tokens


class LLMClient:
    def __init__(self, settings: Settings | None = None, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings or get_settings()
        key = self.settings.llm_api_key.get_secret_value() if self.settings.llm_api_key else ""
        self.meter = CostMeter(limit_usd=self.settings.llm_max_cost_usd)
        self._http = httpx.AsyncClient(
            base_url=self.settings.llm_base_url,
            timeout=self.settings.llm_timeout_s,
            transport=transport,
            headers={"Authorization": f"Bearer {key}", "X-Title": self.settings.app_name},
            # httpx closes an idle connection after 5 s by default, and a customer often talks longer than that:
            # every turn then paid a fresh TCP + TLS handshake to OpenRouter. Keep it open for 2 minutes.
            limits=httpx.Limits(keepalive_expiry=120),
        )

    async def warm(self) -> None:
        """Open the connection now (the call just connected), so the first real request skips the handshake."""
        try:
            await self._http.head("/", timeout=5.0)
        except httpx.HTTPError:
            pass  # only a head start: the real request will connect if this did not

    @property
    def configured(self) -> bool:
        return self.settings.llm_api_key is not None

    async def aclose(self) -> None:
        await self._http.aclose()

    async def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        model: str | None = None,
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.0,
        max_tokens: int = 800,
        json_mode: bool = False,
        reasoning: dict[str, Any] | None = None,
    ) -> LLMResult:
        if not self.configured:
            raise LLMError("LLM_API_KEY is not set (see .env.example)")
        self.meter.check()
        payload: dict[str, Any] = {
            "model": model or self.settings.llm_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "usage": {"include": True},  # OpenRouter: return the real cost of this call
        }
        if tools:
            payload["tools"] = tools
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        if reasoning is not None:
            payload["reasoning"] = reasoning  # OpenRouter's switch for "thinking" models

        data, latency_ms = await self._post_with_retries(payload)
        try:
            choice = data["choices"][0]["message"]
        except (KeyError, IndexError) as e:
            raise LLMError(f"unexpected response: {str(data)[:300]}") from e

        calls = []
        for tc in choice.get("tool_calls") or []:
            try:
                args = json.loads(tc["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {"_invalid_json": tc["function"].get("arguments")}
            calls.append(ToolCall(id=tc["id"], name=tc["function"]["name"], arguments=args))

        usage = data.get("usage") or {}
        result = LLMResult(
            content=choice.get("content") or "",
            tool_calls=calls,
            model=data.get("model", payload["model"]),
            input_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
            cost_usd=float(usage.get("cost") or 0.0),
            latency_ms=latency_ms,
            message={k: v for k, v in choice.items() if k in ("role", "content", "tool_calls")},
        )
        self.meter.add(result)
        return result

    async def stream(
        self,
        messages: list[dict[str, Any]],
        *,
        model: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 400,
    ) -> AsyncIterator[str]:
        """Yield text pieces as the model writes them (server-sent events)."""
        if not self.configured:
            raise LLMError("LLM_API_KEY is not set (see .env.example)")
        self.meter.check()
        payload = {
            "model": model or self.settings.llm_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
            "usage": {"include": True},
        }
        async with self._http.stream("POST", "/chat/completions", json=payload) as r:
            if r.status_code >= 400:
                body = (await r.aread()).decode(errors="replace")
                raise LLMError(f"HTTP {r.status_code}: {body[:300]}")
            async for line in r.aiter_lines():
                if not line.startswith("data: "):
                    continue  # comments / keep-alives
                chunk = line[6:]
                if chunk == "[DONE]":
                    break
                event = json.loads(chunk)
                if event.get("usage"):
                    self.meter.spent_usd += float(event["usage"].get("cost") or 0.0)
                    self.meter.calls += 1
                for choice in event.get("choices") or []:
                    piece = (choice.get("delta") or {}).get("content")
                    if piece:
                        yield piece

    async def chat_stream(
        self,
        messages: list[dict[str, Any]],
        on_text: Callable[[str], Awaitable[None]],
        *,
        model: str | None = None,
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.0,
        max_tokens: int = 800,
        reasoning: dict[str, Any] | None = None,
        on_tool: Callable[[str], Awaitable[None]] | None = None,
    ) -> LLMResult:
        """Like chat(), but words go to on_text AS THEY ARE WRITTEN, so speech can start early.
        on_tool gets a tool's NAME the moment it appears, long before its arguments are finished.

        Server-sent events: each line "data: {...}" carries a small delta. Text arrives as delta.content;
        a tool call arrives in pieces (delta.tool_calls[i]: first id + name, then bits of the JSON arguments),
        which we glue back together by index. The last event carries usage and cost.
        """
        if not self.configured:
            raise LLMError("LLM_API_KEY is not set (see .env.example)")
        self.meter.check()
        payload: dict[str, Any] = {
            "model": model or self.settings.llm_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
            "usage": {"include": True},
        }
        if tools:
            payload["tools"] = tools
        if reasoning is not None:
            payload["reasoning"] = reasoning
        start = time.perf_counter()
        first_text_ms: float | None = None
        content, usage, model_used = "", {}, payload["model"]
        parts: dict[int, dict[str, str]] = {}  # tool call index -> {"id", "name", "arguments"}
        try:
            async with self._http.stream("POST", "/chat/completions", json=payload) as r:
                if r.status_code >= 400:
                    body = (await r.aread()).decode(errors="replace")
                    raise LLMError(f"HTTP {r.status_code}: {body[:300]}")
                async for line in r.aiter_lines():
                    if not line.startswith("data: "):
                        continue  # comments / keep-alives
                    if line[6:] == "[DONE]":
                        break
                    event = json.loads(line[6:])
                    if event.get("error"):
                        raise LLMError(f"stream error: {str(event['error'])[:300]}")
                    usage = event.get("usage") or usage
                    model_used = event.get("model", model_used)
                    for choice in event.get("choices") or []:
                        delta = choice.get("delta") or {}
                        if delta.get("content"):
                            if first_text_ms is None:
                                first_text_ms = (time.perf_counter() - start) * 1000
                            content += delta["content"]
                            await on_text(delta["content"])
                        for tc in delta.get("tool_calls") or []:
                            p = parts.setdefault(tc.get("index", 0), {"id": "", "name": "", "arguments": ""})
                            p["id"] = tc.get("id") or p["id"]
                            fn = tc.get("function") or {}
                            if fn.get("name") and not p["name"] and on_tool is not None:
                                await on_tool(fn["name"])  # e.g. "reschedule": the voice can react now
                            p["name"] = fn.get("name") or p["name"]
                            p["arguments"] += fn.get("arguments") or ""
        except httpx.HTTPError as e:
            raise LLMError(f"stream failed: {type(e).__name__}") from e
        calls, raw_calls = [], []
        for i in sorted(parts):
            p = parts[i]
            try:
                args = json.loads(p["arguments"] or "{}")
            except json.JSONDecodeError:
                args = {"_invalid_json": p["arguments"]}
            calls.append(ToolCall(id=p["id"], name=p["name"], arguments=args))
            fn = {"name": p["name"], "arguments": p["arguments"]}
            raw_calls.append({"id": p["id"], "type": "function", "function": fn})
        message: dict[str, Any] = {"role": "assistant", "content": content}
        if raw_calls:
            message["tool_calls"] = raw_calls
        result = LLMResult(
            content=content,
            tool_calls=calls,
            model=model_used,
            input_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
            cost_usd=float(usage.get("cost") or 0.0),
            latency_ms=(time.perf_counter() - start) * 1000,
            message=message,
            first_text_ms=first_text_ms,
        )
        self.meter.add(result)
        return result

    async def _post_with_retries(self, payload: dict[str, Any]) -> tuple[dict[str, Any], float]:
        attempts = self.settings.llm_max_retries + 1
        last_error = "unknown error"
        for attempt in range(attempts):
            start = time.perf_counter()
            try:
                r = await self._http.post("/chat/completions", json=payload)
                latency_ms = (time.perf_counter() - start) * 1000
                if r.status_code in RETRYABLE_STATUS:
                    last_error = f"HTTP {r.status_code}: {r.text[:200]}"
                elif r.status_code >= 400:
                    raise LLMError(f"HTTP {r.status_code}: {r.text[:300]}")
                else:
                    data = r.json()
                    if "error" in data:  # some providers return 200 with an error body
                        last_error = str(data["error"])[:300]
                    else:
                        return data, latency_ms
            except httpx.TransportError as e:
                last_error = f"{type(e).__name__}: {e}"
            if attempt < attempts - 1:
                delay = 0.5 * 2**attempt
                log.warning("LLM call failed (%s); retry %d in %.1fs", last_error, attempt + 1, delay)
                await asyncio.sleep(delay)
        raise LLMError(f"failed after {attempts} attempts: {last_error}")


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def parse_json(text: str) -> dict[str, Any]:
    """Read a JSON object from a model reply, tolerating ```json fences and extra prose."""
    m = _FENCE.search(text)
    if m:
        text = m.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise LLMError(f"no JSON object in reply: {text[:200]!r}")
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError as e:
        raise LLMError(f"invalid JSON in reply: {e}") from e
