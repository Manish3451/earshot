"""Smoke test a deployed Earshot: free (no AI call), about 10 seconds.

    uv run --project backend python scripts/smoke_test.py https://<pod>-8000.proxy.runpod.net CODE

Checks: health → the code is required → the voice service answers → a live call connects and the fixed greeting
(no AI) arrives as audio → the call log is readable. Exit code 0 = all good.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time

import httpx
import websockets


async def main(base: str, code: str) -> int:
    base = base.rstrip("/")
    auth = {"Authorization": f"Bearer {code}"}
    ok = True

    def report(name: str, passed: bool, detail: str = "") -> None:
        nonlocal ok
        ok &= passed
        print(f"{'PASS' if passed else 'FAIL'}  {name}{'  ' + detail if detail else ''}")

    async with httpx.AsyncClient(timeout=20) as http:
        r = await http.get(f"{base}/api/health")
        report("health", r.status_code == 200)
        r = await http.get(f"{base}/api/calls")
        report("access code required", r.status_code == 401, f"(without code: {r.status_code})")
        r = await http.get(f"{base}/api/rescue/speech", headers=auth)
        report("voice service", r.status_code == 200 and r.json().get("ok"), r.text[:120])

    ws_url = base.replace("https://", "wss://").replace("http://", "ws://") + f"/ws/duplex?code={code}"
    t0, audio, call_id = time.perf_counter(), 0, None
    try:
        async with websockets.connect(ws_url, max_size=None) as ws:
            await ws.send(json.dumps({"type": "start", "awb": "AWB1001"}))
            first_audio = None
            while True:
                m = await asyncio.wait_for(ws.recv(), 30)
                if isinstance(m, bytes):
                    audio += len(m)
                    first_audio = first_audio or (time.perf_counter() - t0)
                    continue
                e = json.loads(m)
                call_id = e.get("call_id", call_id)
                if e["type"] == "error":
                    raise RuntimeError(e["message"])
                if e["type"] == "state" and e["state"] == "listening":
                    break
        report(
            "live call + greeting audio",
            audio > 0,
            f"({audio / 48_000:.1f} s of audio, first after {first_audio:.2f} s)",
        )
    except Exception as e:  # noqa: BLE001
        report("live call + greeting audio", False, repr(e)[:160])

    async with httpx.AsyncClient(timeout=20) as http:
        await asyncio.sleep(1)
        r = await http.get(f"{base}/api/calls", headers=auth)
        found = r.status_code == 200 and any(c["id"] == call_id for c in r.json())
        report("call log", found)
    print("ALL GOOD" if ok else "SOMETHING FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(asyncio.run(main(sys.argv[1], sys.argv[2])))
