"""Past calls, from the call log (app/calllog.py locally, app/supabase_log.py with Supabase: your own calls only)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request

from app.core.config import get_settings

router = APIRouter()


def _user_id(request: Request) -> str | None:
    user = getattr(request.state, "user", None)  # set by the gate when Supabase login is on
    return user.id if user else None


@router.get("/api/calls")
async def recent_calls(request: Request, limit: int = 50) -> list[dict[str, Any]]:
    return await request.app.state.call_log.recent_for(min(max(limit, 1), 200), _user_id(request))


@router.get("/api/calls/{call_id}")
async def one_call(call_id: str, request: Request) -> dict[str, Any]:
    call = await request.app.state.call_log.get_for(call_id, _user_id(request))
    if call is None:
        raise HTTPException(404, "no such call")
    return call


@router.get("/api/me")
async def me(request: Request) -> dict[str, Any]:
    """Who is logged in, and how many live calls they have left today (the page shows both)."""
    user = getattr(request.state, "user", None)
    if user is None:
        return {"email": None, "calls_today": 0, "daily_limit": None}
    used = await request.app.state.call_log.calls_today(user.id)
    return {"email": user.email, "calls_today": used, "daily_limit": get_settings().daily_call_limit}
