"""Shared test setup."""

import os

os.environ.setdefault("CALL_LOG_DB", ":memory:")  # tests never write a real call-log file
