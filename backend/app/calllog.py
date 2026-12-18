"""The call log: every live call, saved for later (transcript, outcome, timings, cost).

It never touches the call itself. It listens to the messages the server sends the browser, and writes them down:

    session ─► send_json ─┬─► browser
                          └─► Recorder.see(msg) ─► calls.db   (CALL_LOG_DB; ":memory:" in tests)

Its own SQLite file, apart from the demo delivery database (that one is made fresh for every call).
Two tables:

    calls  one row per call     id, started_at, ended_at, awb, customer, language, brain, outcome,
                                turns, cost_usd, interruptions, median_answer_ms
    lines  one row per line     call_id, n, who (customer|agent), text, heard (if cut off), tools, timings, at
"""

from __future__ import annotations

import json
import sqlite3
import statistics
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS calls (
    id                TEXT PRIMARY KEY,
    started_at        TEXT NOT NULL,
    ended_at          TEXT,
    awb               TEXT NOT NULL,
    customer          TEXT NOT NULL,
    language          TEXT NOT NULL,
    brain             TEXT NOT NULL,
    outcome           TEXT NOT NULL DEFAULT 'IN_PROGRESS',  -- RESCHEDULED, REFUSED, ESCALATED, NO_RESULT, ...
    turns             INTEGER NOT NULL DEFAULT 0,          -- customer turns
    cost_usd          REAL NOT NULL DEFAULT 0,
    interruptions     INTEGER NOT NULL DEFAULT 0,          -- barge-ins
    median_answer_ms  REAL                                 -- customer stops talking -> agent's first sound
);
CREATE TABLE IF NOT EXISTS lines (
    id       INTEGER PRIMARY KEY,
    call_id  TEXT NOT NULL REFERENCES calls(id) ON DELETE CASCADE,
    n        INTEGER NOT NULL,          -- order within the call
    who      TEXT NOT NULL,             -- customer | agent
    text     TEXT NOT NULL,
    heard    TEXT,                      -- agent line cut off by the customer: the words they heard
    tools    TEXT,                      -- JSON: [{"name": "reschedule", "ok": true}]
    timings  TEXT,                      -- JSON: the turn's timings
    at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS lines_by_call ON lines(call_id, n);
"""
OUTCOMES = {"FAILED_ATTEMPT": "NO_RESULT"}  # the status never moved: nothing was resolved


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class CallLog:
    def __init__(self, path: str = ":memory:"):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        # One connection shared by all calls; the lock keeps writes from different calls apart.
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)
        self.lock = threading.Lock()

    def _write(self, sql: str, args: tuple[Any, ...]) -> int:
        with self.lock, self.db:
            return self.db.execute(sql, args).lastrowid or 0

    def start(self, awb: str, customer: str, language: str, brain: str, **extra: Any) -> str:
        # extra (user_id, case_id, voice): only the Supabase log (supabase_log.py) keeps them; this one is local
        call_id = uuid.uuid4().hex[:12]
        self._write(
            "INSERT INTO calls (id, started_at, awb, customer, language, brain) VALUES (?, ?, ?, ?, ?, ?)",
            (call_id, now(), awb, customer, language, brain),
        )
        return call_id

    def add_line(self, call_id: str, n: int, who: str, text: str, tools: list | None = None, heard=None) -> int:
        return self._write(
            "INSERT INTO lines (call_id, n, who, text, heard, tools, at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (call_id, n, who, text, heard, json.dumps(tools, ensure_ascii=False) if tools else None, now()),
        )

    def update_line(self, line_id: int, **fields: Any) -> None:
        for key, value in fields.items():
            assert key in ("heard", "timings")
            value = json.dumps(value) if key == "timings" else value
            self._write(f"UPDATE lines SET {key} = ? WHERE id = ?", (value, line_id))

    def finish(self, call_id: str, **fields: Any) -> None:
        cols = ("outcome", "turns", "cost_usd", "interruptions", "median_answer_ms")
        assert set(fields) <= set(cols)
        sets = ", ".join(f"{k} = ?" for k in fields)
        self._write(f"UPDATE calls SET ended_at = ?, {sets} WHERE id = ?", (now(), *fields.values(), call_id))

    def recent(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.db.execute("SELECT * FROM calls ORDER BY started_at DESC, rowid DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]

    # The same reads as SupabaseCallLog, so the routes need not know which log they have. Locally there is one
    # person (you), so user_id is not used, and there is no daily limit.
    async def recent_for(self, limit: int = 50, user_id: str | None = None) -> list[dict[str, Any]]:
        return self.recent(limit)

    async def get_for(self, call_id: str, user_id: str | None = None) -> dict[str, Any] | None:
        return self.get(call_id)

    async def calls_today(self, user_id: str) -> int:
        return 0

    async def aclose(self) -> None:
        return None

    def get(self, call_id: str) -> dict[str, Any] | None:
        row = self.db.execute("SELECT * FROM calls WHERE id = ?", (call_id,)).fetchone()
        if row is None:
            return None
        lines = self.db.execute("SELECT * FROM lines WHERE call_id = ? ORDER BY n", (call_id,))
        out = []
        for line in map(dict, lines):
            line["tools"] = json.loads(line["tools"]) if line["tools"] else []
            line["timings"] = json.loads(line["timings"]) if line["timings"] else None
            out.append(line)
        return {**dict(row), "lines": out}


class Recorder:
    """Watches one call's messages to the browser and writes the log. Never raises into the call."""

    def __init__(self, log: CallLog, call_id: str):
        self.log, self.call_id = log, call_id
        self.n = self.turns = self.interruptions = 0
        self.cost = 0.0
        self.answers: list[float] = []
        self.last_agent: int | None = None
        self.status = "FAILED_ATTEMPT"

    def see(self, msg: dict[str, Any]) -> None:
        try:
            self._see(msg)
        except Exception:  # noqa: BLE001 - a logging problem must never break a live call
            pass

    def _see(self, msg: dict[str, Any]) -> None:
        kind = msg.get("type")
        if kind == "transcript" and msg.get("text"):
            self.turns += 1
            self._line("customer", msg["text"])
        elif kind == "agent":
            turn = msg["turn"]
            self.cost += turn.get("cost_usd") or 0.0
            tools = [{"name": t["name"], "ok": bool(t["result"].get("ok"))} for t in turn.get("tools", [])]
            self.last_agent = self._line(
                "agent", turn["say"], tools, msg.get("heard") if msg.get("interrupted") else None
            )
        elif kind == "turn_timings" and self.last_agent is not None:
            t = msg["timings"]
            self.log.update_line(self.last_agent, timings=t)
            if t.get("endpoint_wait_ms") and t.get("first_audio_ms") is not None:
                self.answers.append(t["first_audio_ms"])  # customer turns only (the greeting waits for nobody)
        elif kind == "barge_in":
            self.interruptions += 1
            if msg.get("shown") and self.last_agent is not None:
                self.log.update_line(self.last_agent, heard=msg.get("heard", ""))
        elif kind == "dms":
            self.status = msg.get("shipment", {}).get("status", self.status)

    def _line(self, who: str, text: str, tools: list | None = None, heard: str | None = None) -> int:
        self.n += 1
        return self.log.add_line(self.call_id, self.n, who, text, tools, heard)

    def finish(self) -> None:
        self.log.finish(
            self.call_id,
            outcome=OUTCOMES.get(self.status, self.status),
            turns=self.turns,
            cost_usd=round(self.cost, 6),
            interruptions=self.interruptions,
            median_answer_ms=round(statistics.median(self.answers), 1) if self.answers else None,
        )
