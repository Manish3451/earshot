"""Who is calling? Checks a Supabase login token (a JWT) without asking Supabase each time.

    browser ── "Continue with Google" ──► Supabase ──► a signed token (JWT): {sub: user id, email, exp, aud, iss}
    browser ── token ──► Gate ──► Verifier.verify(token) ──► the user, or None
                                    │ checks the signature with Supabase's PUBLIC key (ES256, fetched once from
                                    │ /auth/v1/.well-known/jwks.json and cached), the expiry (1 hour), who issued it,
                                    └ and that it is a logged-in user's token ("authenticated"), not the public key

A token can't be forged without Supabase's private key, so a valid signature is proof enough: no network call
per request (fast), and no secret needed to check it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import jwt


@dataclass(frozen=True)
class User:
    id: str  # Supabase's user id (uuid): calls.user_id
    email: str


class Verifier:
    def __init__(self, supabase_url: str, jwks: Any = None):
        self.issuer = supabase_url.rstrip("/") + "/auth/v1"
        # PyJWKClient fetches the public keys once and caches them; a new key id (Supabase rotated) fetches again.
        self.jwks = jwks or jwt.PyJWKClient(self.issuer + "/.well-known/jwks.json", cache_keys=True, timeout=10)

    def verify(self, token: str) -> User | None:
        """The user this token belongs to, or None (bad signature, expired, wrong issuer, not a user's token).
        Blocking on the first call (it fetches the keys): call it in a thread from async code."""
        try:
            key = self.jwks.get_signing_key_from_jwt(token).key
            claims = jwt.decode(token, key, algorithms=["ES256", "RS256"], audience="authenticated", issuer=self.issuer)
        except (jwt.PyJWTError, ValueError):
            return None
        if not claims.get("sub"):
            return None
        return User(id=claims["sub"], email=claims.get("email") or "")
