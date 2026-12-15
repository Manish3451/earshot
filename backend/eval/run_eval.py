"""Earshot eval: when could the speaker start, per model, if we stream sentences vs wait for the full reply?

    uv run python -m eval.run_eval                       # 20 prompts x 3 models = 60 short calls, about $0.01
    uv run python -m eval.run_eval --models anthropic/claude-haiku-5.5
    uv run python -m eval.run_eval --simulated           # free: checks the pipeline, numbers are NOT a model's

One streamed call per prompt gives both answers: "stream" could speak at first_sentence_ms,
"full" at total_ms. Same tokens, same network; only the release point differs.
Prompts run one at a time so calls do not slow each other down.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.core.llm import LLMClient
from app.voice.models import OpenRouterModel, ReplyModel, SimulatedModel
from app.voice.turn import run_turn, voice_checks
from eval.stats import summary

HERE = Path(__file__).parent
DEFAULT_MODELS = ["anthropic/claude-haiku-5.5", "openai/gpt-5-nano", "qwen/qwen3.7-flash"]


async def _sink(_: dict[str, Any]) -> None:
    return None


async def eval_model(model: ReplyModel, prompts: list[dict[str, str]]) -> dict[str, Any]:
    rows = []
    for p in prompts:
        reply: list[str] = []

        async def collect(event: dict[str, Any], reply: list[str] = reply) -> None:
            if event["type"] == "delta":
                reply.append(event["text"])

        try:
            t = await run_turn(model, [], p["text"], "stream", collect)
        except Exception as e:  # one bad call should not end the run; it is counted
            rows.append({"id": p["id"], "error": f"{type(e).__name__}: {e}"[:200]})
            print(f"ERR {model.name:<28} {p['id']} {e}")
            continue
        text = "".join(reply).strip()
        checks = voice_checks(text, p["script"])
        rows.append({"id": p["id"], "prompt": p["text"], "reply": text, "timings": t.to_dict(), "checks": checks})
        print(
            f"ok  {model.name:<28} {p['id']} first sentence {t.first_sentence_ms:>6.0f} ms, full {t.total_ms:>6.0f} ms"
        )
    good = [r for r in rows if "timings" in r]
    first = [r["timings"]["first_sentence_ms"] for r in good if r["timings"]["first_sentence_ms"] is not None]
    total = [r["timings"]["total_ms"] for r in good]
    saved = [
        r["timings"]["total_ms"] - r["timings"]["first_sentence_ms"] for r in good if r["timings"]["first_sentence_ms"]
    ]
    check_names = ["script_matches", "short", "no_markdown", "no_emoji"]
    return {
        "model": model.name,
        "simulated": model.simulated,
        "errors": len(rows) - len(good),
        "ttft_ms": summary([r["timings"]["ttft_ms"] for r in good if r["timings"]["ttft_ms"] is not None]),
        "first_sentence_ms": summary(first),
        "full_reply_ms": summary(total),
        "saved_ms": summary(saved),
        "checks": {c: sum(r["checks"][c] for r in good) / max(1, len(good)) for c in check_names},
        "all_checks": sum(all(r["checks"].values()) for r in good) / max(1, len(good)),
        "rows": rows,
    }


async def main_async(args: argparse.Namespace) -> None:
    prompts = json.loads((HERE / "prompts.json").read_text())[: args.limit or None]
    llm = LLMClient(get_settings())
    if args.simulated:
        models: list[ReplyModel] = [SimulatedModel()]
    else:
        if not llm.configured:
            raise SystemExit("LLM_API_KEY is not set. Use --simulated to check the pipeline for free.")
        models = [OpenRouterModel(llm, m) for m in args.models.split(",")]
    results = []
    try:
        for model in models:
            results.append(await eval_model(model, prompts))
    finally:
        await llm.aclose()
    out = {
        "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "prompts": len(prompts),
        "cost_usd": llm.meter.spent_usd,
        "models": results,
    }
    name = "results_simulated.json" if args.simulated else "results.json"
    (HERE / name).write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print()
    for m in results:
        f, full, s = m["first_sentence_ms"], m["full_reply_ms"], m["saved_ms"]
        print(
            f"{m['model']:<28} first sentence p50 {f['p50']:.0f} ms  full p50 {full['p50']:.0f} ms  "
            f"saved p50 {s['p50']:.0f} ms  voice checks {m['all_checks']:.0%}"
        )
    print(f"cost ${out['cost_usd']:.4f}; wrote eval/{name}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--models", default=",".join(DEFAULT_MODELS))
    p.add_argument("--simulated", action="store_true", help="no key, no cost; timings are the simulation's")
    p.add_argument("--limit", type=int, default=0)
    asyncio.run(main_async(p.parse_args()))


if __name__ == "__main__":
    main()
