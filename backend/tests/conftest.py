"""Shared test setup."""

import os

os.environ.setdefault("CALL_LOG_DB", ":memory:")  # tests never write a real call-log file
# Tests never use your real Supabase or access code, whatever .env says (an env var beats .env): the app stays open,
# and the login has its own tests with fake tokens (test_supabase.py).
for key in ("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY", "SUPABASE_SECRET_KEY", "ACCESS_CODE"):
    os.environ[key] = ""
