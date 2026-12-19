"""The two handoff endpoints.

    POST /api/handoff/jobs          Continuity → us, header X-Handoff-Secret   → {"job_id", "url"}
                                    (secret unset here: 503; missing or wrong: 401)
    GET  /api/handoff/jobs/{job_id} our own page (?job=<id>)                   → the job, minus callback_url,
                                                                                 plus status + confirmations
The POST passes the access-code gate (core/gate.py) because it carries its own secret; the GET does not.
"""

from __future__ import annotations

import secrets
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.handoff.store import JOBS

router = APIRouter(tags=["handoff"])
CALLBACK_PATH = "/api/integrations/earshot/events"  # Continuity's events endpoint (contract, section 3)


class Contact(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    company: str = Field(default="", max_length=120)
    phone: str = Field(default="", max_length=40)
    email: str = Field(default="", max_length=120)


class JobIn(BaseModel):
    # "J" + 12 hex in the contract; any short id of letters, digits, - and _ is accepted (StartIn.awb allows 20)
    job_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,20}$")
    task_id: str = Field(default="", max_length=120)
    load_id: str = Field(min_length=1, max_length=40)
    exception_code: str = Field(min_length=1, max_length=60)
    broker: str = Field(min_length=1, max_length=120)
    contact: Contact
    ask: str = Field(min_length=1, max_length=400)
    facts: dict[str, Any] = Field(default_factory=dict)
    allowed: list[str] = Field(min_length=1, max_length=20)
    opening: str = Field(min_length=1, max_length=600)
    callback_url: str = Field(default="", max_length=300)


def check_secret(given: str | None) -> None:
    secret = get_settings().handoff_secret
    if not secret or not secret.get_secret_value():
        raise HTTPException(503, "handoff not configured")
    if not given or not secrets.compare_digest(given.encode(), secret.get_secret_value().encode()):
        raise HTTPException(401, "wrong or missing X-Handoff-Secret")


def callback_for(job: JobIn) -> str:
    """Where the events go. With CONTINUITY_URL set, only there (so a caller cannot make us post anywhere)."""
    base = get_settings().continuity_url.rstrip("/")
    url = job.callback_url.strip()
    if not url:
        if not base:
            raise HTTPException(422, "callback_url is required (or set CONTINUITY_URL)")
        return base + CALLBACK_PATH
    if not url.startswith(("http://", "https://")):
        raise HTTPException(422, "callback_url must be an http(s) URL")
    if base and not url.startswith(base + "/"):
        raise HTTPException(422, f"callback_url must start with {base}/")
    return url


@router.post("/api/handoff/jobs")
def create_job(job: JobIn, request: Request, x_handoff_secret: str | None = Header(default=None)) -> dict[str, str]:
    check_secret(x_handoff_secret)
    data = job.model_dump()
    data["callback_url"] = callback_for(job)
    JOBS.create(data)
    origin = str(request.base_url).rstrip("/")
    return {"job_id": job.job_id, "url": f"{origin}/?job={job.job_id}#live%20call"}


@router.get("/api/handoff/jobs/{job_id}")
def get_job(job_id: str) -> dict[str, Any]:
    job = JOBS.get(job_id)
    if job is None:
        raise HTTPException(404, "no such follow-up job")
    return JOBS.public(job)
