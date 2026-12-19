"""Settings come from environment variables (or a .env file). Nothing secret lives in code."""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR.parent / ".env", BACKEND_DIR / ".env"),
        extra="ignore",
    )

    app_name: str = "Earshot"
    environment: str = "development"

    # Any OpenAI-compatible endpoint works: OpenRouter (default), Ollama, vLLM, ...
    llm_base_url: str = "https://openrouter.ai/api/v1"
    llm_api_key: SecretStr | None = None
    llm_model: str = "anthropic/claude-haiku-5.5"
    llm_timeout_s: float = 60.0
    llm_max_retries: int = 2
    # Hard stop for one process (an eval run or the server): never spend more than this.
    llm_max_cost_usd: float = 2.0

    # Rescue agent brain: "keyword" (free, no AI), "llm" (paid calls), or "auto" (llm if a key is set).
    rescue_brain: str = "keyword"
    # The model the rescue agent thinks with (pinned to a dated snapshot, so results don't change under us).
    rescue_model: str = "deepseek/deepseek-v4.1-flash-1214"
    # "off" = answer straight away. On a phone call, the model's hidden thinking is silence on the line.
    rescue_reasoning: str = "off"
    # Who hears and who speaks (adapters, see app/ports.py): "service" = our speech service at SPEECH_URL,
    # "fake" = no speech at all (hears fixed words, speaks silence). They may differ: ears from one, voice from another.
    stt_provider: str = "service"
    tts_provider: str = "service"
    # The speech service (speech/ folder): Maya Transcribe now, Maya 2 Native later. Your Mac now, RunPod later.
    speech_url: str = "http://localhost:8100"
    # Live call: who decides "the customer finished"? silero (neural VAD) or energy (loudness), and after how
    # much silence. Empty = the endpointer's own default (silero 400 ms, energy 700 ms).
    # Say "जी।" the instant the customer stops talking (cached audio), while hearing and thinking run.
    instant_ack: bool = True
    access_code: SecretStr | None = None  # public deploy: callers need this code (empty = open, for local use)
    call_log_db: str = "data/calls.db"  # every live call is saved here (":memory:" = forget on restart)
    # Supabase (M3): Google login (invite-only) + the call log in Postgres. All three set: the login replaces the
    # access code and calls are saved per user in Supabase. Empty: the code (or nothing) and the SQLite log above.
    supabase_url: str = ""
    supabase_publishable_key: str = ""  # public by design: the browser uses it for the Google login
    supabase_secret_key: SecretStr | None = None  # NOT public: the server writes the call log with it
    daily_call_limit: int = 20  # live calls one person may start per day (India time); text calls are not counted

    @property
    def supabase_on(self) -> bool:
        return bool(self.supabase_url and self.supabase_publishable_key and self.supabase_secret_key)

    smart_turn: bool = True  # an unfinished-sounding sentence ("…और") waits up to 1.2 s instead of 400 ms
    # Words on screen while the customer speaks. Off: each live transcription shares the GPU with the one that ends
    # the turn (pod, 2026-12-17: that one took 625 ms with live words, 258 ms without). LIVE_WORDS=true turns it on.
    live_words: bool = False
    barge_in: bool = True  # the customer can interrupt the agent (BARGE_IN=false: agent always finishes)
    endpointer: str = "silero"
    endpoint_silence_ms: int | None = None
    # Shared secret for the speech service (must match SPEECH_TOKEN on the pod). Empty = local, no token.
    speech_token: SecretStr | None = None

    def speech_headers(self) -> dict[str, str]:
        return {"x-speech-token": self.speech_token.get_secret_value()} if self.speech_token else {}

    # Continuity handoff (app/handoff/): Continuity creates a follow-up job here, Earshot runs the call and posts each
    # confirmation back. Both apps share HANDOFF_SECRET (header X-Handoff-Secret). Empty = the handoff is switched off.
    handoff_secret: SecretStr | None = None
    continuity_url: str = ""  # e.g. http://localhost:8010; set = callbacks may only go to this origin
    handoff_db: str = "data/handoff_jobs.json"  # jobs survive a restart (":memory:" = forget them)

    cors_origins: list[str] = ["http://localhost:5173"]

    @property
    def static_dir(self) -> Path | None:
        """Built React app: inside the Docker image, or frontend/dist when running locally."""
        for candidate in (BACKEND_DIR / "static", BACKEND_DIR.parent / "frontend" / "dist"):
            if (candidate / "index.html").exists():
                return candidate
        return None


@lru_cache
def get_settings() -> Settings:
    return Settings()
