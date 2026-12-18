"""The call log in Supabase Postgres (M3): the same job as calllog.CallLog, one owner per call.

    Recorder.see(msg) ─► start / add_line / update_line / finish   (instant: they only put a job in a queue)
                                     │
                         one background task ─► Supabase REST (PostgREST), in order, with the SECRET key
                                     (calls first, then its lines; a failed write is logged, never raised)

    "Past calls" tab ─► recent / get ─► only rows where user_id = the logged-in person
    a new live call  ─► calls_today ─► how many this person started since midnight, India time

Why a queue: the Recorder runs inside the live call. A network write there would make the agent wait (~100 ms
per line, us-east to Supabase); the queue makes logging cost the call nothing. Tables: supabase/migrations/.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import httpx

log = logging.getLogger(__name__)
IST = timezone(timedelta(hours=5, minutes=30))  # "a day" for the daily limit: India time


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def india_midnight_utc(at: datetime | None = None) -> str:
    """Today's 00:00 in India, as a UTC timestamp: calls started after it count toward today's limit."""
    local = (at or datetime.now(UTC)).astimezone(IST)
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC).isoformat(timespec="seconds")


class SupabaseCallLog:
    def __init__(self, url: str, secret_key: str, http: httpx.AsyncClient | None = None):
        self.rest = url.rstrip("/") + "/rest/v1"
        self.headers = {"apikey": secret_key, "Authorization": f"Bearer {secret_key}"}
        self.http = http or httpx.AsyncClient(timeout=10.0)
        self.queue: asyncio.Queue[tuple[str, str, dict[str, Any] | None, Any]] = asyncio.Queue()
        self.worker: asyncio.Task[None] | None = None
        self.lines: dict[int, tuple[str, int]] = {}  # line key -> (call_id, n): what update_line changes
        self.unowned: set[str] = set()  # calls with no logged-in user (should not happen behind the gate)

    # ---- writes: queued, in order -----------------------------------------------------------------------------
    def _put(self, method: str, path: str, params: dict[str, Any] | None, body: Any) -> None:
        if self.worker is None or self.worker.done():
            self.worker = asyncio.get_running_loop().create_task(self._run())
        self.queue.put_nowait((method, path, params, body))

    async def _run(self) -> None:
        while True:
            method, path, params, body = await self.queue.get()
            try:
                r = await self.http.request(
                    method,
                    self.rest + path,
                    params=params,
                    json=body,
                    headers=self.headers | {"Prefer": "return=minimal"},
                )
                if r.status_code >= 300:
                    log.warning("call log: %s %s -> %s %s", method, path, r.status_code, r.text[:200])
            except Exception as e:  # noqa: BLE001 - a logging problem must never break anything
                log.warning("call log: %s %s failed: %s", method, path, e)
            finally:
                self.queue.task_done()

    async def drain(self) -> None:
        """Wait until every queued write is sent (tests, and before shutting down)."""
        await self.queue.join()

    def start(self, awb: str, customer: str, language: str, brain: str, **extra: Any) -> str:
        call_id = uuid.uuid4().hex[:12]
        user_id = extra.get("user_id")
        if not user_id:
            self.unowned.add(call_id)
            return call_id
        row = {
            "id": call_id,
            "user_id": user_id,
            "started_at": now(),
            "awb": awb,
            "customer": customer,
            "language": language,
            "brain": brain,
            "case_id": extra.get("case_id"),
            "voice": extra.get("voice"),
        }
        self._put("POST", "/calls", None, row)
        return call_id

    def add_line(self, call_id: str, n: int, who: str, text: str, tools: list | None = None, heard=None) -> int:
        key = len(self.lines) + 1
        self.lines[key] = (call_id, n)
        if call_id not in self.unowned:
            row = {
                "call_id": call_id,
                "n": n,
                "who": who,
                "text": text,
                "heard": heard,
                "tools": tools or None,
                "at": now(),
            }
            self._put("POST", "/lines", None, row)
        return key

    def update_line(self, line_id: int, **fields: Any) -> None:
        assert set(fields) <= {"heard", "timings"}
        call_id, n = self.lines[line_id]
        if call_id not in self.unowned:
            self._put("PATCH", "/lines", {"call_id": f"eq.{call_id}", "n": f"eq.{n}"}, fields)

    def finish(self, call_id: str, **fields: Any) -> None:
        assert set(fields) <= {"outcome", "turns", "cost_usd", "interruptions", "median_answer_ms"}
        if call_id not in self.unowned:
            self._put("PATCH", "/calls", {"id": f"eq.{call_id}"}, {"ended_at": now(), **fields})

    # ---- reads: one person's own calls ------------------------------------------------------------------------
    async def recent_for(self, limit: int = 50, user_id: str | None = None) -> list[dict[str, Any]]:
        if not user_id:
            return []
        params = {"user_id": f"eq.{user_id}", "order": "started_at.desc", "limit": str(limit), "select": "*"}
        r = await self.http.get(self.rest + "/calls", params=params, headers=self.headers)
        r.raise_for_status()
        return r.json()

    async def get_for(self, call_id: str, user_id: str | None = None) -> dict[str, Any] | None:
        if not user_id:
            return None
        params = {"id": f"eq.{call_id}", "user_id": f"eq.{user_id}", "select": "*,lines(*)", "lines.order": "n.asc"}
        r = await self.http.get(self.rest + "/calls", params=params, headers=self.headers)
        r.raise_for_status()
        rows = r.json()
        if not rows:
            return None
        call = rows[0]
        for line in call["lines"]:
            line["tools"] = line.get("tools") or []
        return call

    async def calls_today(self, user_id: str) -> int:
        params = {"user_id": f"eq.{user_id}", "started_at": f"gte.{india_midnight_utc()}", "select": "id"}
        headers = self.headers | {"Prefer": "count=exact", "Range": "0-0"}
        r = await self.http.get(self.rest + "/calls", params=params, headers=headers)
        r.raise_for_status()
        return int(r.headers.get("content-range", "*/0").split("/")[-1])  # "0-0/7" -> 7

    async def aclose(self) -> None:
        if self.worker is not None:
            await self.drain()
            self.worker.cancel()
        await self.http.aclose()
