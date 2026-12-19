"""The follow-up jobs Continuity hands us: one dict per job, kept in memory and (optionally) in a small JSON file.

    job = what Continuity sent (load, contact, ask, facts, allowed types, opening line, callback_url)
        + "status":        waiting ──(a call starts)──► in_call ──(the call ends)──► ended
        + "confirmations": every confirmation the agent recorded, in order

A job is the call's RECORD for the freight case, the way a shipment row is for a delivery case. The JSON file means
a server restart does not lose a job Continuity already created (HANDOFF_DB=":memory:" turns the file off).
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from app.core.config import BACKEND_DIR, get_settings

log = logging.getLogger(__name__)
PRIVATE = ("callback_url",)  # never shown to the browser: only the server posts there
MAX_JOBS = 200  # oldest jobs are forgotten after this; a demo never gets close


class JobStore:
    def __init__(self, path: str | None = None):
        self.jobs: dict[str, dict[str, Any]] = {}
        self.lock = threading.Lock()  # the routes and the call loop may touch a job at the same time
        self.path: Path | None = None
        if path and path != ":memory:":
            self.path = Path(path) if Path(path).is_absolute() else BACKEND_DIR / path
            self._load()

    # ---- read ----------------------------------------------------------------------

    def get(self, job_id: str) -> dict[str, Any] | None:
        return self.jobs.get(job_id)

    def recent(self, limit: int = 10) -> list[dict[str, Any]]:
        """Newest first: the case picker lists these as the freight case's records."""
        return sorted(self.jobs.values(), key=lambda j: j.get("created_at", ""), reverse=True)[:limit]

    @staticmethod
    def public(job: dict[str, Any]) -> dict[str, Any]:
        """The job as the page may see it: everything except where the events go."""
        return {k: v for k, v in job.items() if k not in PRIVATE}

    # ---- write ---------------------------------------------------------------------

    def create(self, job: dict[str, Any]) -> dict[str, Any]:
        """Store a new job (the same job_id again replaces it: Continuity re-sending is harmless)."""
        stored = {**job, "status": "waiting", "confirmations": [], "created_at": now()}
        with self.lock:
            self.jobs[job["job_id"]] = stored
            while len(self.jobs) > MAX_JOBS:
                del self.jobs[min(self.jobs, key=lambda k: self.jobs[k]["created_at"])]
            self._save()
        return stored

    def set_status(self, job_id: str, status: str) -> None:
        with self.lock:
            if job_id in self.jobs:
                self.jobs[job_id]["status"] = status
                self._save()

    def add_confirmation(self, job_id: str, confirmation: dict[str, Any]) -> None:
        with self.lock:
            if job_id in self.jobs:
                self.jobs[job_id]["confirmations"].append(confirmation)
                self._save()

    def clear(self) -> None:
        """Tests only: start from nothing."""
        with self.lock:
            self.jobs.clear()

    # ---- the file ------------------------------------------------------------------

    def _load(self) -> None:
        assert self.path is not None
        try:
            self.jobs = json.loads(self.path.read_text()) if self.path.exists() else {}
        except (OSError, ValueError) as e:  # a broken file must not stop the server
            log.warning("handoff jobs file unreadable (%s): starting empty", e)
            self.jobs = {}

    def _save(self) -> None:
        if self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.jobs, indent=1))
            tmp.replace(self.path)  # write-then-rename: a crash never leaves half a file
        except OSError as e:
            log.warning("could not save handoff jobs: %s", e)


def now() -> str:
    """Local time to the second, as in the contract: 2026-12-19T17:02:11."""
    return datetime.now().isoformat(timespec="seconds")


JOBS = JobStore(get_settings().handoff_db)  # one store for the whole server
