"""Every tool against a fresh in-memory mock DMS. No network, no LLM, no cost."""

from datetime import date

import pytest

from app.dms.store import connect, seed
from app.dms.tools import DMS

TODAY = date(2026, 12, 16)
TOMORROW = "2026-12-17"


@pytest.fixture
def dms() -> DMS:
    conn = connect()  # ":memory:" → a brand-new database for every test
    seed(conn, today=TODAY)
    return DMS(conn)


def slot_id(dms: DMS, pincode: str, day: str, start_hr: int) -> int:
    row = dms.conn.execute(
        "SELECT id FROM slots WHERE pincode = ? AND day = ? AND start_hr = ?", (pincode, day, start_hr)
    ).fetchone()
    return row["id"]


# ---- get_shipment / get_slots ----------------------------------------------------


def test_get_shipment_joins_customer_and_driver(dms):
    r = dms.get_shipment("AWB1001")
    assert r["ok"]
    assert r["shipment"]["customer_name"] == "Rahul Verma"
    assert r["shipment"]["language"] == "hinglish"
    assert r["shipment"]["driver_name"] == "Imran"


def test_get_shipment_bad_awb_fails_cleanly(dms):
    assert dms.get_shipment("NOPE") == {"ok": False, "error": "no shipment with AWB NOPE"}


def test_get_slots_lists_three_windows(dms):
    r = dms.get_slots("400069", TOMORROW)
    assert [s["start_hr"] for s in r["slots"]] == [10, 14, 17]


def test_get_slots_hides_full_slots(dms):
    morning = slot_id(dms, "400069", TOMORROW, 10)  # capacity 1
    assert dms.reschedule("AWB1001", morning, "k1")["ok"]
    r = dms.get_slots("400069", TOMORROW)
    assert [s["start_hr"] for s in r["slots"]] == [14, 17]


# ---- reschedule: the idempotency tests -------------------------------------------


def test_reschedule_books_the_slot(dms):
    evening = slot_id(dms, "400069", TOMORROW, 17)
    r = dms.reschedule("AWB1001", evening, "ndr-AWB1001-1")
    assert r["ok"] and r["replayed"] is False and r["window"] == "17:00-19:00"
    assert dms.get_shipment("AWB1001")["shipment"]["status"] == "RESCHEDULED"


def test_same_key_twice_books_only_once(dms):
    """The most important test in this file: a retry must not double-book."""
    evening = slot_id(dms, "400069", TOMORROW, 17)
    first = dms.reschedule("AWB1001", evening, "ndr-AWB1001-1")
    again = dms.reschedule("AWB1001", evening, "ndr-AWB1001-1")
    assert first["ok"] and again["ok"]
    assert again["replayed"] is True
    booked = dms.conn.execute("SELECT booked FROM slots WHERE id = ?", (evening,)).fetchone()["booked"]
    assert booked == 1
    assert dms.conn.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 1


def test_same_key_for_a_different_booking_is_refused(dms):
    evening = slot_id(dms, "400069", TOMORROW, 17)
    afternoon = slot_id(dms, "400069", TOMORROW, 14)
    assert dms.reschedule("AWB1001", evening, "k1")["ok"]
    r = dms.reschedule("AWB1001", afternoon, "k1")
    assert not r["ok"] and "different booking" in r["error"]


def test_moving_a_booking_frees_the_old_slot(dms):
    evening = slot_id(dms, "400069", TOMORROW, 17)
    afternoon = slot_id(dms, "400069", TOMORROW, 14)
    before = {r["id"]: r["booked"] for r in dms.conn.execute("SELECT id, booked FROM slots")}
    dms.reschedule("AWB1001", evening, "k1")
    dms.reschedule("AWB1001", afternoon, "k2")
    booked = {r["id"]: r["booked"] for r in dms.conn.execute("SELECT id, booked FROM slots")}
    # (the afternoon already holds a COD order from the demo data)
    assert booked[evening] == before[evening] and booked[afternoon] == before[afternoon] + 1


def test_full_slot_fails_cleanly(dms):
    morning = slot_id(dms, "400069", TOMORROW, 10)  # capacity 1
    assert dms.reschedule("AWB1001", morning, "k1")["ok"]
    r = dms.reschedule("AWB1004", morning, "k2")
    assert not r["ok"] and "full" in r["error"]


def test_wrong_pincode_slot_is_refused(dms):
    delhi = slot_id(dms, "110092", TOMORROW, 17)
    r = dms.reschedule("AWB1001", delhi, "k1")  # AWB1001 is in Mumbai, 400069
    assert not r["ok"] and "pincode" in r["error"]


def test_bad_awb_and_bad_slot_fail_cleanly(dms):
    assert not dms.reschedule("NOPE", 1, "k1")["ok"]
    assert not dms.reschedule("AWB1001", 99999, "k2")["ok"]


def test_refused_shipment_cannot_be_rescheduled(dms):
    dms.mark_refused("AWB1003", "ordered by mistake")
    r = dms.reschedule("AWB1003", slot_id(dms, "560001", TOMORROW, 17), "k1")
    assert not r["ok"] and "REFUSED" in r["error"]


# ---- update_address / mark_refused / notify_driver / escalate --------------------


def test_update_address_saves_landmark(dms):
    r = dms.update_address("AWB1002", "House 7, Gali no. 4, Shakarpur", "Behind Shiv Mandir, blue gate")
    assert r["ok"]
    s = dms.get_shipment("AWB1002")["shipment"]
    assert s["landmark"] == "Behind Shiv Mandir, blue gate"


def test_update_address_rejects_vague_address(dms):
    r = dms.update_address("AWB1002", "near temple")
    assert not r["ok"] and "too short" in r["error"]


def test_mark_refused_records_reason(dms):
    assert dms.mark_refused("AWB1003", "found it cheaper elsewhere")["ok"]
    s = dms.get_shipment("AWB1003")["shipment"]
    assert (s["status"], s["refusal_reason"]) == ("REFUSED", "found it cheaper elsewhere")


def test_notify_driver(dms):
    assert dms.notify_driver(1, "Give it to the guard at the B-wing gate")["ok"]
    assert not dms.notify_driver(99, "hello")["ok"]
    assert not dms.notify_driver(1, "   ")["ok"]


def test_escalate_needs_a_summary(dms):
    assert not dms.escalate("AWB1005", "dispute", "")["ok"]
    r = dms.escalate("AWB1005", "dispute", "Customer says they never ordered this; wants a call from support.")
    assert r["ok"]
    assert dms.get_shipment("AWB1005")["shipment"]["status"] == "ESCALATED"
