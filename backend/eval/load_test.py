"""Many people talking at once: open N WebSocket sessions, each does K turns, measure from the client side.

    uv run uvicorn app.main:app --port 8105          # in one terminal (no key = simulated model, free)
    uv run python -m eval.load_test --sessions 1,20,100 --url ws://localhost:8105/ws/talk

With the simulated model, the model's own delay is fixed, so any growth in latency as sessions rise
is our server's doing (event loop, JSON, WebSocket writes). With a real key it also costs money,
so the script refuses unless you pass --allow-real.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from pathlib import Path
from typing import Any
from urllib.request import urlopen

import websockets

from eval.stats import summary

TEXTS = ["Mera order kab aayega?", "Paracetamol hai kya?", "Delivery charge kitna hai?"]


async def session(url: str, turns: int, out: dict[str, list[float]], errors: list[str]) -> None:
    try:
        async with websockets.connect(url, open_timeout=10) as ws:
            for i in range(turns):
                start = time.perf_counter()
                first = None
                await ws.send(json.dumps({"type": "turn", "text": TEXTS[i % len(TEXTS)], "mode": "stream"}))
                while True:
                    event = json.loads(await ws.recv())
                    if event["type"] == "sentence" and first is None:
                        first = (time.perf_counter() - start) * 1000
                    elif event["type"] == "done":
                        out["first_sentence_ms"].append(first or 0.0)
                        out["turn_ms"].append((time.perf_counter() - start) * 1000)
                        out["server_first_sentence_ms"].append(event["timings"]["first_sentence_ms"] or 0.0)
                        break
                    elif event["type"] == "error":
                        errors.append(event["message"])
                        break
    except (OSError, websockets.WebSocketException) as e:
        errors.append(f"{type(e).__name__}: {e}")


async def level(url: str, n: int, turns: int) -> dict[str, Any]:
    out: dict[str, list[float]] = {"first_sentence_ms": [], "turn_ms": [], "server_first_sentence_ms": []}
    errors: list[str] = []
    start = time.perf_counter()
    await asyncio.gather(*(session(url, turns, out, errors) for _ in range(n)))
    return {
        "sessions": n,
        "turns_each": turns,
        "wall_s": round(time.perf_counter() - start, 2),
        "errors": len(errors),
        "error_examples": errors[:3],
        **{k: summary(v) for k, v in out.items()},
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", default="ws://localhost:8105/ws/talk")
    p.add_argument("--sessions", default="1,20,100")
    p.add_argument("--turns", type=int, default=3)
    p.add_argument("--allow-real", action="store_true", help="allow a run against a real (paid) model")
    args = p.parse_args()

    http = args.url.replace("ws://", "http://").replace("wss://", "https://").rsplit("/ws/", 1)[0]
    config = json.loads(urlopen(f"{http}/api/config", timeout=5).read())
    if not config["simulated"] and not args.allow_real:
        raise SystemExit(f"Server uses a real model ({config['model']}); pass --allow-real to spend money on this.")
    levels = [asyncio.run(level(args.url, int(n), args.turns)) for n in args.sessions.split(",")]
    result = {"model": config["model"], "simulated": config["simulated"], "levels": levels}
    Path(__file__).with_name("load.json").write_text(json.dumps(result, indent=1))
    print(f"model: {config['model']}")
    for lv in levels:
        f, s = lv["first_sentence_ms"], lv["server_first_sentence_ms"]
        print(
            f"{lv['sessions']:>4} sessions: first sentence at client p50 {f['p50']:.0f} ms p95 {f['p95']:.0f} ms "
            f"(server-side p50 {s['p50']:.0f} ms), errors {lv['errors']}"
        )


if __name__ == "__main__":
    main()
