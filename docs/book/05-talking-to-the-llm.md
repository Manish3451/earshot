← [Chapter 4: Streaming sentences](04-streaming-sentences.md) · [Contents](README.md) · Next → [Chapter 6: The agent loop](06-agent-loop.md)

# Chapter 5: Talking to the LLM

> **In one sentence:** one small file, `core/llm.py`, sends every request to the language model over plain HTTP, streams the words back as they're written, glues tool calls back together, retries when it should, and refuses to spend past a hard dollar cap.

In [Chapter 4](04-streaming-sentences.md) we used `model.stream(...)`, and in [Chapter 2](02-life-of-a-call.md) the agent's words arrived through `on_say`. Both come from here.

## 5.1 The picture

```
 agent (Chapter 6)                      LLMClient (core/llm.py)                           OpenRouter → DeepSeek / Claude / …
 ─────────────────                      ───────────────────────                           ──────────────────────────────────
 messages + tool specs ──► chat_stream ─► meter.check() ── over budget? → BudgetExceeded
                                        ─► POST /chat/completions  {"stream": true, "tools": [...]} ──►
                                        ◄─ data: {"delta": {"content": "जी, "}}            ◄── server-sent events
          on_text("जी, ") ◄──────────────  (words go out AS THEY ARRIVE)
                                        ◄─ data: {"delta": {"tool_calls": [{"index":0,"name":"reschedule"}]}}
          on_tool("reschedule") ◄────────  (name first: the voice can react early)
                                        ◄─ data: {"delta": {"tool_calls": [{"index":0,"arguments":"{\"slot"}]}}
                                        ◄─ data: {... "usage": {"cost": 0.0002}}  ◄── last event: real cost
                                        ◄─ data: [DONE]
 LLMResult(content, tool_calls, cost, first_text_ms, message) ◄── glued back together, meter.add()
```

## 5.2 Why not the official SDK?

The file explains itself ([llm.py:1-5](../../backend/app/core/llm.py#L1-L5)):
> *Why not the official SDK? Plain HTTP keeps every step visible: the request body, retries, streaming and cost tracking are all in this one file.*

It talks to any **OpenAI-compatible** API: OpenRouter by default, or a self-hosted server like vLLM later. You just change `LLM_BASE_URL` ([config.py:22](../../backend/app/core/config.py#L22)). One client, many models. That's also how `brain_for` can switch models per call ([Chapter 3](03-startup-and-wiring.md)).

## 5.3 The client and its connection

[core/llm.py:76-96](../../backend/app/core/llm.py#L76-L96)
```python
class LLMClient:
    def __init__(self, settings=None, transport=None):
        ...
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
```

Two latency lessons in ten lines:
- **Keep-alive.** Opening a secure connection (TCP + TLS) costs several network round trips. httpx closes idle connections after 5 seconds, but a customer often talks for longer than that, so every turn paid the handshake again. `keepalive_expiry=120` keeps the connection open for 2 minutes.
- **Warm-up.** `warm()` is called during the greeting ([Chapter 2, step ③](02-life-of-a-call.md)), so the connection already exists when the first real question arrives.

`transport=` is for tests: they pass an `httpx.MockTransport` that answers like OpenRouter, with no network (5.8).

## 5.4 The spending cap

[core/llm.py:31-74](../../backend/app/core/llm.py#L31-L74)
```python
class BudgetExceeded(LLMError): ...

@dataclass
class CostMeter:
    """Running total of tokens and dollars, with a hard cap."""
    limit_usd: float
    spent_usd: float = 0.0
    ...
    def check(self) -> None:
        if self.spent_usd >= self.limit_usd:
            raise BudgetExceeded(f"spent ${self.spent_usd:.4f} of ${self.limit_usd:.2f} cap")

    def add(self, r: LLMResult) -> None:
        self.calls += 1
        self.spent_usd += r.cost_usd
        ...
```

- **Every** request calls `self.meter.check()` first ([line 118](../../backend/app/core/llm.py#L118), [172](../../backend/app/core/llm.py#L172), [221](../../backend/app/core/llm.py#L221)).
- The cost is **real**, not estimated: the request asks OpenRouter for it with `"usage": {"include": True}` ([line 124](../../backend/app/core/llm.py#L124)), and the reply carries `usage.cost`.
- The cap (`LLM_MAX_COST_USD`, default $2) is per server process. When it's hit, the call gets a clear message, "spending cap reached on this server" ([session.py:323-324](../../backend/app/duplex/session.py#L323-L324)), instead of silently running up a bill.

That's why the 30-call evaluation could report its exact cost: **$0.089** ([Chapter 8](08-tests-and-evals.md)).

## 5.5 `chat()`: one request, with retries

[core/llm.py:105-159](../../backend/app/core/llm.py#L105-L159), the important parts:
```python
payload = {
    "model": model or self.settings.llm_model,
    "messages": messages,
    "temperature": temperature,      # 0.0 for the agent: same situation → same decision
    "max_tokens": max_tokens,
    "usage": {"include": True},
}
if tools:
    payload["tools"] = tools          # the tool specs (Chapter 7)
data, latency_ms = await self._post_with_retries(payload)
choice = data["choices"][0]["message"]
for tc in choice.get("tool_calls") or []:
    try:
        args = json.loads(tc["function"].get("arguments") or "{}")
    except json.JSONDecodeError:
        args = {"_invalid_json": tc["function"].get("arguments")}   # don't crash: let the toolbox refuse it
    calls.append(ToolCall(id=tc["id"], name=tc["function"]["name"], arguments=args))
```

Note the `_invalid_json` trick. Models sometimes write broken JSON for tool arguments. Instead of crashing the call, the bad arguments are kept and passed on, the toolbox refuses them with a reason, and the model can try again ([Chapter 7](07-tools-and-dms.md)).

### Retries: which errors, and how long to wait

[core/llm.py:297-321](../../backend/app/core/llm.py#L297-L321)
```python
RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}     # line 24
...
for attempt in range(attempts):
    try:
        r = await self._http.post("/chat/completions", json=payload)
        if r.status_code in RETRYABLE_STATUS:
            last_error = f"HTTP {r.status_code}: ..."          # timeout, rate limit, server trouble: try again
        elif r.status_code >= 400:
            raise LLMError(...)                                # 400/401/403: OUR mistake, retrying won't help
        else:
            data = r.json()
            if "error" in data:                                # some providers return 200 with an error body
                last_error = ...
            else:
                return data, latency_ms
    except httpx.TransportError as e:
        last_error = ...                                       # network blip
    if attempt < attempts - 1:
        await asyncio.sleep(0.5 * 2**attempt)                  # 0.5 s, 1 s, 2 s: exponential backoff
raise LLMError(f"failed after {attempts} attempts: {last_error}")
```

Interviewers love this block:
- **Retry only what can get better.** 429 (rate limit) and 5xx (server problems) might work next time. 400 (bad request) or 401 (bad key) never will, so fail fast.
- **Exponential backoff:** wait longer each time, so you don't hammer a struggling server.
- **Is retrying safe?** Yes, because the LLM call has **no side effects**. The model only *proposes* tool calls; *our* code runs them, once ([Chapter 7](07-tools-and-dms.md)). Retrying a request that books something would be dangerous. That's why the booking tools themselves use idempotency keys.

## 5.6 `chat_stream()`: words out early, tool calls glued back

This is what the live agent uses. The words go out **while the model is still writing**, which is what feeds the sentence splitter ([Chapter 4](04-streaming-sentences.md)).

The response is **server-sent events (SSE)**: a long HTTP response where each line `data: {...}` carries a small piece.

[core/llm.py:243-267](../../backend/app/core/llm.py#L243-L267)
```python
async for line in r.aiter_lines():
    if not line.startswith("data: "):
        continue  # comments / keep-alives
    if line[6:] == "[DONE]":
        break
    event = json.loads(line[6:])
    usage = event.get("usage") or usage                       # the LAST event carries the cost
    for choice in event.get("choices") or []:
        delta = choice.get("delta") or {}
        if delta.get("content"):
            if first_text_ms is None:
                first_text_ms = (time.perf_counter() - start) * 1000
            content += delta["content"]
            await on_text(delta["content"])                    # ← straight to the splitter
        for tc in delta.get("tool_calls") or []:
            p = parts.setdefault(tc.get("index", 0), {"id": "", "name": "", "arguments": ""})
            p["id"] = tc.get("id") or p["id"]
            fn = tc.get("function") or {}
            if fn.get("name") and not p["name"] and on_tool is not None:
                await on_tool(fn["name"])  # e.g. "reschedule": the voice can react now
            p["name"] = fn.get("name") or p["name"]
            p["arguments"] += fn.get("arguments") or ""        # JSON arrives in fragments: glue them
```

The tricky part is **tool calls arrive in pieces**:
```
 event 1: tool_calls[index 0]: id "c1", name "get_slots"
 event 2: tool_calls[index 0]: arguments '{"da'
 event 3: tool_calls[index 0]: arguments 'y": 1}'
                         ─────────────────────────
 glued by index:         get_slots({"day": 1})
```
The model can call several tools at once, so pieces are grouped **by `index`**. Only after the stream ends is each argument string parsed as JSON ([lines 270-279](../../backend/app/core/llm.py#L270-L279)).

### `on_tool`: filling the silence

When the model starts a **booking** tool, its arguments take about half a second more to arrive, and then the tool runs. The agent uses `on_tool` to say a filler right away:

[rescue/agent.py:552-555](../../backend/app/rescue/agent.py#L552-L555)
```python
async def on_tool(name: str) -> None:
    # The model has STARTED writing a booking (its arguments take ~0.5 s more): fill the silence now.
    if name in WRITE_TOOLS and not streamed and not self.brain.simulated:
        await on_text(FILLER[lang])     # "बस एक सेकंड।" / "One moment."
```
The caller hears "बस एक सेकंड।" instead of silence. It's the same idea as the instant "जी।" ([Chapter 2](02-life-of-a-call.md)): **hide the wait with something natural**.

### The message for the next turn

The result keeps `message`, the assistant message exactly as the API expects it back, including `tool_calls` ([lines 280-282](../../backend/app/core/llm.py#L280-L282)). The agent appends it to the conversation, then adds each tool's result, then calls the model again. That loop is [Chapter 6](06-agent-loop.md).

## 5.7 What went wrong

| Problem | Fix | Where |
|---|---|---|
| First turn after a pause was slow | Keep-alive 120 s + `warm()` during the greeting | [llm.py:86-96](../../backend/app/core/llm.py#L86-L96) |
| Model wrote broken JSON in tool arguments | Keep it as `_invalid_json`; the toolbox refuses it with a reason | [llm.py:141-144](../../backend/app/core/llm.py#L141-L144) |
| Some providers return HTTP 200 with an error inside | Check for `"error"` in the body too | [llm.py:311-312](../../backend/app/core/llm.py#L311-L312) |
| Silence while the model wrote a booking | `on_tool` fires on the tool's *name*, before its arguments | [llm.py:264-265](../../backend/app/core/llm.py#L264-L265) |

## 5.8 How it's tested (no key, no cost)

[backend/tests/test_llm_client.py](../../backend/tests/test_llm_client.py) fakes OpenRouter with `httpx.MockTransport`. The best test builds a real SSE stream, with words and a tool call split into fragments, and checks everything comes back right:

[test_llm_client.py:87-115](../../backend/tests/test_llm_client.py#L87-L115)
```python
events = [
    {"choices": [{"delta": {"content": "Ek "}}]},
    {"choices": [{"delta": {"content": "minute। "}}]},
    {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c1", "function": {"name": "get_slots"}}]}}]},
    {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": '{"da'}}]}}]},
    {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": 'y": 1}'}}]}}]},
    {"model": "m", "choices": [], "usage": {"prompt_tokens": 10, "completion_tokens": 7, "cost": 0.0003}},
]
...
assert pieces == ["Ek ", "minute। ", "<get_slots started>"]  # once, before its arguments arrived
assert [(t.id, t.name, t.arguments) for t in r.tool_calls] == [("c1", "get_slots", {"day": 1})]
assert r.cost_usd == 0.0003 and llm.meter.spent_usd == 0.0003
```
Other tests: retries then success, giving up after retries, a 400 is **not** retried, and the budget cap stops the third call ([lines 46-74](../../backend/tests/test_llm_client.py#L46-L74)).

## 5.9 Interview corner

**Q: How does tool calling work at the API level?**
> You send tool specs (name, description, JSON-schema parameters) with the messages. The model replies with either text or `tool_calls` (name + JSON arguments). Your code runs the tool, appends the result as a `tool` message with the same id, and calls the model again until it answers in text.

**Q: How do you stream tool calls?**
> In SSE deltas, a tool call arrives in fragments keyed by index: id and name first, then pieces of the JSON arguments. Accumulate per index and parse the JSON only when the stream ends.

**Q: How do you control LLM cost in production?**
> A hard per-process cap checked before every request, real cost reported by the provider on every response, a server-side allowlist of models, a free default brain, and small `max_tokens`. And evals report their exact cost.

**Q: Which errors do you retry?**
> Timeouts, 429 and 5xx, with exponential backoff. Never 4xx client errors. Retrying is safe because the model call has no side effects; tool execution is ours and idempotent.

## 5.10 Check yourself

1. What does `keepalive_expiry=120` save, and on which turns?
2. Why is a 401 not retried but a 503 is?
3. Why are tool-call fragments grouped by `index` and not just appended in order?
4. Where does the "बस एक सेकंड।" filler come from, and why does it fire on the tool's name?

**Exercise (free):** run the client tests and read the streaming one line by line.
```bash
cd backend && unset VIRTUAL_ENV && uv run pytest tests/test_llm_client.py -q
```
Then change `"cost": 0.0003` in that test to `0.0004` and see exactly which assertion fails and why. Put it back afterwards.

## Learn this

1. **Server-sent events (SSE):** one long HTTP response, many small `data:` events.
2. **Tool / function calling:** the model proposes; your code executes and reports back.
3. **Retries with exponential backoff:** retry only transient errors, and wait longer each time.
4. **Cost guardrails:** cap, measure, allowlist.
5. **Connection reuse:** keep-alive and warm-up remove handshake latency.

- Docs: OpenAI, *"Function calling"* guide. Read the flow diagram and the streaming section. OpenRouter's *"Tool calling"* docs show the same format.
- Docs: MDN, *"Using server-sent events"*. Read the event stream format.
- Article: AWS Architecture Blog, *"Exponential Backoff And Jitter"* (Marc Brooker). Read it all; it's short.
- Paper: Schick et al., *"Toolformer: Language Models Can Teach Themselves to Use Tools"* (2023). Read the abstract and figure 1 for the idea of tool use.

**Insight:** retries and idempotency are a pair. You can only retry freely when the thing you retry has no side effects, or when the side effect is protected by an idempotency key. Earshot does both: the model call is side-effect free, and the booking tools take idempotency keys ([Chapter 7](07-tools-and-dms.md)).

⏱ About 50 minutes.

---
← [Chapter 4: Streaming sentences](04-streaming-sentences.md) · [Contents](README.md) · Next → [Chapter 6: The agent loop](06-agent-loop.md)
