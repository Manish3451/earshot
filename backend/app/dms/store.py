"""Opening the database and filling it with demo data.

This is the ONLY file that knows we use SQLite. Moving to Supabase (Postgres)
later means changing this file, not the tools or the agent.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")


def connect(path: str = ":memory:") -> sqlite3.Connection:
    """Open (or create) the database and make sure every table exists.

    ":memory:" gives a fresh, throwaway database: perfect for tests.
    """
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row  # rows behave like dicts: row["awb"]
    conn.execute("PRAGMA foreign_keys = ON")  # SQLite ignores REFERENCES unless told otherwise
    conn.executescript(SCHEMA.read_text())
    return conn


def seed(conn: sqlite3.Connection, today: date | None = None) -> None:
    """Demo data: 3 customers, 2 drivers, 5 failed shipments, slots for the next 3 days.

    All people and phone numbers are made up.
    """
    today = today or date.today()
    with conn:  # one transaction: all of it is saved, or none of it
        conn.executemany(
            "INSERT INTO customers (id, name, phone, language) VALUES (?, ?, ?, ?)",
            [
                (1, "Rahul Verma", "+91-90000-00001", "hinglish"),
                (2, "Sunita Devi", "+91-90000-00002", "hi"),
                (3, "Arjun Nair", "+91-90000-00003", "en"),
            ],
        )
        conn.executemany(
            "INSERT INTO drivers (id, name, phone) VALUES (?, ?, ?)",
            [(1, "Imran", "+91-90000-00101"), (2, "Suresh", "+91-90000-00102")],
        )
        conn.executemany(
            "INSERT INTO shipments (awb, customer_id, driver_id, address, landmark, pincode, cod_amount, status,"
            " failure_reason) VALUES (?, ?, ?, ?, ?, ?, ?, 'FAILED_ATTEMPT', ?)",
            [
                (
                    "AWB1001",
                    1,
                    1,
                    "Flat 302, B-wing, Green Park Society, Andheri East",
                    None,
                    "400069",
                    0,
                    "customer_unavailable",
                ),
                ("AWB1002", 2, 2, "Gali no. 4, near the temple", None, "110092", 1499, "address_unclear"),
                ("AWB1003", 3, 1, "12 MG Road, 3rd floor", "Opposite Metro pillar 41", "560001", 2999, "cod_refused"),
                (
                    "AWB1004",
                    1,
                    1,
                    "Flat 302, B-wing, Green Park Society, Andheri East",
                    None,
                    "400069",
                    799,
                    "customer_unavailable",
                ),
                ("AWB1005", 2, 2, "House 18, Sector 9", None, "110092", 0, "phone_unreachable"),
            ],
        )
        # Every pincode gets a morning, afternoon and evening slot on each of the next 3 days.
        # The 10-12 slot in 400069 tomorrow holds just 1 parcel, so tests can fill it up.
        rows = []
        for offset in (1, 2, 3):
            day = (today + timedelta(days=offset)).isoformat()
            for pincode in ("400069", "110092", "560001"):
                for start, end in ((10, 12), (14, 16), (17, 19)):
                    capacity = 1 if (offset, pincode, start) == (1, "400069", 10) else 20
                    rows.append((pincode, day, start, end, capacity))
        conn.executemany("INSERT INTO slots (pincode, day, start_hr, end_hr, capacity) VALUES (?, ?, ?, ?, ?)", rows)
