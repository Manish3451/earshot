"""The gate in front of the app when it is public (the RunPod proxy link): an access code, and an activity clock.

    request ─► Gate ─┬─ /api/health, /api/activity, the UI files ─► always open (nothing secret, nothing costly)
                     └─ other /api/*, /ws/* ─► code right? ─► the app      wrong ─► 401 / closed socket
                     (and every request moves the activity clock that idle_stop.sh reads)

The code comes as "Authorization: Bearer <code>" (fetch) or "?code=<code>" (a WebSocket cannot set headers).
ACCESS_CODE empty (local development): the gate is open. ASGI middleware, so it sees WebSockets too.
"""

from __future__ import annotations

import secrets
import time
from typing import Any
from urllib.parse import parse_qs

OPEN = ("/api/health", "/api/activity")


class Activity:
    """When the app was last used, and how many live calls are open right now."""

    def __init__(self) -> None:
        self.last = time.time()
        self.calls = 0

    def touch(self) -> None:
        self.last = time.time()

    def snapshot(self) -> dict[str, Any]:
        return {"idle_s": round(time.time() - self.last, 1), "active_calls": self.calls}


class Gate:
    def __init__(self, app: Any, code: str, activity: Activity):
        self.app, self.code, self.activity = app, code, activity

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        kind, path = scope["type"], scope.get("path", "")
        guarded = kind in ("http", "websocket") and (path.startswith("/ws/") or path.startswith("/api/"))
        if not guarded or path in OPEN:
            return await self.app(scope, receive, send)
        if self.code and not self._allowed(scope):
            if kind == "websocket":
                return await send({"type": "websocket.close", "code": 4401})
            await send(
                {"type": "http.response.start", "status": 401, "headers": [(b"content-type", b"application/json")]}
            )
            return await send({"type": "http.response.body", "body": b'{"detail":"access code needed"}'})
        self.activity.touch()
        if kind != "websocket":
            return await self.app(scope, receive, send)
        self.activity.calls += 1  # a live call: never idle while it is open
        try:
            await self.app(scope, receive, send)
        finally:
            self.activity.calls -= 1
            self.activity.touch()

    def _allowed(self, scope: dict) -> bool:
        headers = dict(scope.get("headers") or [])
        given = headers.get(b"authorization", b"").decode().removeprefix("Bearer ").strip()
        if not given:
            given = (parse_qs(scope.get("query_string", b"").decode()).get("code") or [""])[0]
        return bool(given) and secrets.compare_digest(given.encode(), self.code.encode())
