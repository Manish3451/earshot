← [Chapter 2: Life of one call](02-life-of-a-call.md) · [Contents](README.md) · Next → [Chapter 4: Streaming sentences](04-streaming-sentences.md)

# Chapter 3: Startup and wiring

> **In one sentence:** when the server starts, it reads settings from `.env`, builds the shared objects once (LLM client, brain, speech, call log), and the rest of the code only talks to them through fixed shapes called **ports**, so any model can be swapped without touching the call flow.

In [Chapter 2](02-life-of-a-call.md) the route used things like `ws.app.state.speech` and `ws.app.state.rescue_brain` without asking where they came from. This chapter answers that.

## 3.1 The picture

```
 .env ──► Settings (core/config.py)
              │
              ▼
 main.py lifespan()  ── builds once at startup ──►  app.state.llm             LLMClient           (Chapter 5)
                                                    app.state.rescue_brain    LLMBrain | KeywordBrain  ← make_brain
                                                    app.state.speech          SpeechClient | FakeSpeech ← make_speech
                                                    app.state.call_log        Supabase | SQLite        (Chapter 14)
                                                    app.state.make_endpointer factory              (Chapter 9)
              │
              ▼
 every request / WebSocket reads app.state.*  ──►  but only through PORTS (ports.py): Ears, Voice, Brain
```

## 3.2 Settings: one place for every knob

[backend/app/core/config.py](../../backend/app/core/config.py) uses **pydantic-settings**. Each field is a setting, with a type and a default. The values come from environment variables or the `.env` file:

[core/config.py:12-15](../../backend/app/core/config.py#L12-L15)
```python
class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR.parent / ".env", BACKEND_DIR / ".env"),
        extra="ignore",
    )
```

A few fields worth knowing ([lines 22-65](../../backend/app/core/config.py#L22-L65)):

```python
llm_api_key: SecretStr | None = None      # SecretStr: never printed in logs or errors
llm_max_cost_usd: float = 2.0             # hard spending cap (Chapter 5)
rescue_brain: str = "keyword"             # free by default; "llm" only when asked AND a key exists
stt_provider: str = "service"             # which "ears"
tts_provider: str = "service"             # which "voice"
barge_in: bool = True                     # the caller may interrupt (Chapter 11)
endpointer: str = "silero"                # how we detect end of speech (Chapter 9)
daily_call_limit: int = 20                # per person per day (Chapter 14)
```

Three details interviewers like:
- **Types are checked.** `BARGE_IN=maybe` fails at startup instead of behaving strangely later.
- **`SecretStr`** hides keys. `print(settings)` shows `**********`, and you call `.get_secret_value()` only where the key is actually used.
- **Safe defaults.** With no `.env` at all, the app runs free: keyword brain, simulated model, local SQLite log.

`get_settings()` is wrapped in `@lru_cache` ([line 89-91](../../backend/app/core/config.py#L89-L91)), so the file is read **once** and everyone shares the same object.

## 3.3 Lifespan: build everything once

FastAPI's **lifespan** runs code at startup (before `yield`) and at shutdown (after it):

[backend/app/main.py:27-45](../../backend/app/main.py#L27-L45)
```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.llm = LLMClient(settings)
    # No key: run on the simulated model, and say so everywhere its numbers appear.
    app.state.model = OpenRouterModel(app.state.llm) if app.state.llm.configured else SimulatedModel()
    app.state.rescue_brain = make_brain(settings, app.state.llm)
    app.state.speech = make_speech(settings)
    app.state.call_log = (
        SupabaseCallLog(settings.supabase_url, settings.supabase_secret_key.get_secret_value())
        if settings.supabase_on and settings.supabase_secret_key
        else CallLog(settings.call_log_db)
    )
    app.state.make_endpointer = lambda: make_endpointer(settings.endpointer, settings.endpoint_silence_ms)
    yield
    await app.state.call_log.aclose()  # sends any call log writes still queued
    await app.state.speech.aclose()
    await app.state.llm.aclose()
```

Why build these **once**?
- `LLMClient` and `SpeechClient` hold **HTTP connection pools**. Making a new one per call would mean new TCP + TLS handshakes every time: slow ([Chapter 5](05-talking-to-the-llm.md)).
- The shutdown part (`aclose`) makes sure queued call-log writes are sent before the server stops ([Chapter 14](14-users-data-handoff.md)).

Note `make_endpointer` is a **factory** (a function that makes one), not one shared object. Each call needs its *own* endpointer, because it remembers that call's audio. Shared clients, per-call state: an important distinction.

After the lifespan, [main.py:48-78](../../backend/app/main.py#L48-L78) adds the access **Gate** middleware (login check on every request, [Chapter 14](14-users-data-handoff.md)), the routers (`/ws/talk`, `/ws/rescue`, `/ws/duplex`, `/api/calls`…), and finally `mount_frontend`, which serves the built React app from the same server ([core/web.py:28-39](../../backend/app/core/web.py#L28-L39)).

## 3.4 Ports: the fixed shapes

This is the most important idea in this chapter. Open [backend/app/ports.py](../../backend/app/ports.py) and read its docstring diagram:

```
                 ┌──────── core: call flow · agent loop · safety rules · tools ────────┐
                 └────┬─────────────────┬──────────────────┬──────────────────────────┘
                     Ears              Voice              Brain
                      │                 │                  │
   adapters ─►  service | fake    service | fake    llm (any model) | keyword
```

A **port** describes *what* something can do, not *how*:

[ports.py:30-48](../../backend/app/ports.py#L30-L48)
```python
class Ears(Protocol):
    async def stt(self, pcm16k: bytes, language: str = "Hindi") -> dict[str, Any]: ...
    async def stt_file(self, audio: bytes, language: str = "Hindi") -> dict[str, Any]: ...

class Voice(Protocol):
    def tts(self, text: str, language: str, voice: str | None = None) -> AsyncIterator[bytes]: ...

class Speech(Ears, Voice, Protocol):
    async def health(self, timeout: float = 5.0) -> dict[str, Any]: ...
    async def aclose(self) -> None: ...
```

`Protocol` means **structural typing**: any class with these methods *is* a `Speech`, with no inheritance needed. `DuplexSession` only knows it has "something with `stt` and `tts`". It never imports the GPU client.

That gives you three wins:
1. **Swap providers:** a hosted STT company instead of your GPU = one new class, zero changes to the call flow.
2. **Tests without a GPU:** `FakeSpeech` ([speech_client.py:74-93](../../backend/app/duplex/speech_client.py#L74-L93)) has the same methods and returns fixed text and silence. The 244 tests run free and fast ([Chapter 8](08-tests-and-evals.md)).
3. **A clear boundary:** the risky, changing parts (models, vendors) sit at the edge; the core rules stay still.

This pattern is called **ports and adapters** (or "hexagonal architecture"). It's a form of **dependency injection**: objects receive what they need instead of building it themselves.

## 3.5 Adapters: the only place that knows the real classes

[backend/app/adapters.py](../../backend/app/adapters.py) turns setting names into real objects:

[adapters.py:21-24](../../backend/app/adapters.py#L21-L24) and [51-62](../../backend/app/adapters.py#L51-L62)
```python
SPEECH_PROVIDERS: dict[str, Callable[[Settings], Speech]] = {
    "service": lambda s: SpeechClient(s.speech_url, s.speech_headers()),
    "fake": lambda s: FakeSpeech(),
}

def _provider(name: str, setting: str) -> Callable[[Settings], Speech]:
    if name not in SPEECH_PROVIDERS:  # a typo must fail at startup, not fall back to something else silently
        raise ValueError(f"{setting}={name!r}: choose one of {sorted(SPEECH_PROVIDERS)}")
    return SPEECH_PROVIDERS[name]

def make_speech(settings: Settings) -> Speech:
    ears_cls = _provider(settings.stt_provider, "STT_PROVIDER")
    voice_cls = _provider(settings.tts_provider, "TTS_PROVIDER")
    if settings.stt_provider == settings.tts_provider:
        return ears_cls(settings)  # one provider does both: one connection
    return MixedSpeech(ears_cls(settings), voice_cls(settings))
```

- **A registry dict**: adding a provider = one line here plus a class.
- **Fail loudly**: a typo like `STT_PROVIDER=sarvam` (not built yet) crashes at startup with a clear message. It never quietly falls back to something else. A silent fallback is the worst kind of bug: everything "works", with the wrong model.
- **`MixedSpeech`** ([lines 27-48](../../backend/app/adapters.py#L27-L48)): ears from one provider and voice from another. It's itself a `Speech`, so the call flow can't tell the difference.

### The brain: free unless you clearly ask to pay

[adapters.py:65-70](../../backend/app/adapters.py#L65-L70)
```python
def make_brain(settings: Settings, llm: LLMClient) -> Brain:
    """Free keyword baseline unless RESCUE_BRAIN asks for the LLM (paid) AND a key exists."""
    if settings.rescue_brain not in ("keyword", "llm", "auto"):
        raise ValueError(...)
    use_llm = settings.rescue_brain == "llm" or (settings.rescue_brain == "auto" and llm.configured)
    return LLMBrain(llm) if use_llm and llm.configured else KeywordBrain()
```
Spending money requires **two** things: the setting asks for the LLM **and** a key exists. Otherwise you get the free `KeywordBrain` ([Chapter 6](06-agent-loop.md)).

### Per-call model choice, with an allowlist

The page can pick a model for one call. [adapters.py:76-104](../../backend/app/adapters.py#L76-L104):
```python
MODEL_CHOICES = {
    "deepseek/deepseek-v4.1-flash-1214": {"label": "DeepSeek V4.1 Flash", "price": "$0.03 / $0.46", "tested": True},
    "anthropic/claude-haiku-5.5": {...},
    ...
}

def brain_for(model, default, llm):
    if not model:
        return default
    if model not in MODEL_CHOICES:
        raise ValueError(f"model {model!r} is not on this server's list")
    ...
```
Why a fixed list? The browser is not trusted. Without it, anyone could send `"model": "the-most-expensive-model"` and spend your money. The server decides what's allowed, and `LLM_MAX_COST_USD` caps the total anyway ([Chapter 5](05-talking-to-the-llm.md)).

## 3.6 The tests that guard the wiring

[backend/tests/test_adapters.py](../../backend/tests/test_adapters.py) holds the **contract test**: the same test runs against *every* speech adapter:

[test_adapters.py:47-59](../../backend/tests/test_adapters.py#L47-L59)
```python
SPEECH_ADAPTERS = {"service": fake_service, "fake": FakeSpeech}

@pytest.mark.parametrize("make", SPEECH_ADAPTERS.values(), ids=SPEECH_ADAPTERS.keys())
def test_every_speech_adapter_hears_speaks_and_reports_health(make):
    speech = make()
    one_second = b"\x00\x00" * 16_000
    assert isinstance(run(speech.stt(one_second))["text"], str)
    pcm = run(collect(speech, "नमस्ते"))
    assert len(pcm) > 0 and len(pcm) % 2 == 0  # whole 16-bit samples
```
A new adapter is "done" when it passes this test. Then comes the eval ([Chapter 8](08-tests-and-evals.md)): a swap is **measured, not hoped**.

## 3.7 What went wrong

| Problem | Fix |
|---|---|
| A test used `"whisper"` as an example of an *unknown* name. Then Whisper became a real backend, and the test broke | Changed the example to the typo `"whisperr"` ([speech/tests/test_adapters.py:61](../../speech/tests/test_adapters.py#L61)). Lesson: test data that looks real becomes real |
| The app could start "working" on the paid model by accident | The two-condition rule in `make_brain`, plus the cost cap |

## 3.8 Interview corner

**Q: How would you add Deepgram (a hosted STT) to this system?**
> Write a `DeepgramEars` class with `stt` and `stt_file`, register it in `SPEECH_PROVIDERS`, add it to the contract test, then set `STT_PROVIDER=deepgram`. The voice can stay on our GPU via `MixedSpeech`. Then run the eval to compare accuracy and latency. The call flow doesn't change at all.

**Q: Why `Protocol` and not an abstract base class?**
> A Protocol checks shape, not ancestry, so a class from another library or a test fake can fit without inheriting from my code. It keeps the core free of imports from the adapters.

**Q: What lives in app state versus per request?**
> Things that are expensive and shareable live in app state: HTTP clients with connection pools, the call log, the brain. Things that hold one conversation's state are made per call: the endpointer, the `RescueCall`, the `DuplexSession`.

**Q: How do you keep secrets safe?**
> They live only in `.env`, which git ignores. `SecretStr` keeps them out of logs, and the browser only ever gets public values (`/api/auth/config`, [main.py:57-62](../../backend/app/main.py#L57-L62)).

## 3.9 Check yourself

1. What happens if `.env` says `STT_PROVIDER=fakee`? When do you find out?
2. Why is `make_endpointer` a lambda in `app.state`, while `speech` is a single object?
3. Name two reasons `FakeSpeech` exists.

**Exercise (free, 5 minutes):** prove the fail-loudly rule.
```bash
cd backend && unset VIRTUAL_ENV
STT_PROVIDER=fakee uv run python -c "from app.adapters import make_speech; from app.core.config import Settings; make_speech(Settings())"
```
Read the error. Then run `uv run pytest tests/test_adapters.py -q` and find the test that guards this.

## Learn this

1. **Dependency injection:** pass in what an object needs; don't build it inside.
2. **Ports and adapters:** the core depends on shapes (ports); swappable pieces (adapters) live at the edge.
3. **Configuration as typed settings:** one validated place for every knob; secrets hidden.
4. **App lifecycle:** build shared resources at startup, close them at shutdown.

- Article: Alistair Cockburn, *"Hexagonal Architecture"* (the original "ports and adapters" article on his website). Read the first half.
- Docs: FastAPI, *"Lifespan Events"*; pydantic, *"Settings Management"*.
- PEP 544, *"Protocols: Structural subtyping (static duck typing)"*. Read the motivation section.

**Insight:** "fail loudly at startup" is one of the cheapest reliability wins there is. A crash in the first second, with a clear message, saves hours of debugging something that silently ran the wrong model.

⏱ About 45 minutes.

---
← [Chapter 2: Life of one call](02-life-of-a-call.md) · [Contents](README.md) · Next → [Chapter 4: Streaming sentences](04-streaming-sentences.md)
