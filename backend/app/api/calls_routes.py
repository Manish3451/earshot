"""Past calls, from the call log (app/calllog.py)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request

router = APIRouter()


@router.get("/api/calls")
def recent_calls(request: Request, limit: int = 50) -> list[dict[str, Any]]:
    return request.app.state.call_log.recent(min(max(limit, 1), 200))


@router.get("/api/calls/{call_id}")
def one_call(call_id: str, request: Request) -> dict[str, Any]:
    call = request.app.state.call_log.get(call_id)
    if call is None:
        raise HTTPException(404, "no such call")
    return call
