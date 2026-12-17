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
    """Demo data: 3 customers, 2 drivers, 5 failed shipments, 2 COD orders on their way, 1 more unclear address,
    delivery slots for the next 3 days, and 2 clinic appointments with the doctors' free hours.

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
                ("AWB1008", 1, 1, "Sai Complex, Andheri", None, "400069", 0, "address_unclear"),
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

        # Cash-on-delivery orders already booked for tomorrow (the "COD confirmation" case calls BEFORE delivery).
        tomorrow = (today + timedelta(days=1)).isoformat()
        for awb, customer, driver, address, pincode, amount, start in (
            ("AWB1006", 1, 1, "Flat 302, B-wing, Green Park Society, Andheri East", "400069", 1299, 14),
            ("AWB1007", 2, 2, "House 18, Sector 9", "110092", 649, 17),
        ):
            slot = conn.execute(
                "SELECT id FROM slots WHERE pincode = ? AND day = ? AND start_hr = ?", (pincode, tomorrow, start)
            ).fetchone()["id"]
            conn.execute(
                "INSERT INTO shipments (awb, customer_id, driver_id, address, pincode, cod_amount, status, slot_id)"
                " VALUES (?, ?, ?, ?, ?, ?, 'OUT_FOR_DELIVERY', ?)",
                (awb, customer, driver, address, pincode, amount, slot),
            )
            conn.execute("UPDATE slots SET booked = booked + 1 WHERE id = ?", (slot,))

        # The clinic: two doctors, free hours on the next 3 days, and one appointment each.
        hours = (10, 11, 12, 16, 17, 18)
        conn.executemany(
            "INSERT INTO doctor_slots (doctor, day, hour) VALUES (?, ?, ?)",
            [
                (doctor, (today + timedelta(days=offset)).isoformat(), hour)
                for doctor in ("Dr. Mehta", "Dr. Kapoor")
                for offset in (1, 2, 3)
                for hour in hours
            ],
        )
        for apt, customer, doctor, offset, hour in (
            ("APT2001", 1, "Dr. Mehta", 1, 11),
            ("APT2002", 2, "Dr. Kapoor", 2, 16),
        ):
            day = (today + timedelta(days=offset)).isoformat()
            slot = conn.execute(
                "SELECT id FROM doctor_slots WHERE doctor = ? AND day = ? AND hour = ?", (doctor, day, hour)
            ).fetchone()["id"]
            conn.execute("UPDATE doctor_slots SET taken = 1 WHERE id = ?", (slot,))
            conn.execute(
                "INSERT INTO appointments (id, customer_id, clinic, doctor, slot_id, status)"
                " VALUES (?, ?, ?, ?, ?, 'BOOKED')",
                (apt, customer, "Earshot Health, Andheri", doctor, slot),
            )
