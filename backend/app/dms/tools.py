"""The tools the agent can use. Each one reads or changes the mock DMS (deliveries, and a small clinic).

Two rules every tool follows:
1. It never raises an error at the agent. It returns {"ok": False, "error": "..."},
   because the LLM reads the result and needs words it can act on
   ("that slot is full" → offer another slot).
2. Anything that changes data runs inside `with self.conn:`, a transaction:
   either every step is saved, or none is.
"""

from __future__ import annotations

import sqlite3
from typing import Any

Result = dict[str, Any]


def _fail(error: str) -> Result:
    return {"ok": False, "error": error}


class DMS:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    # ---- reading -------------------------------------------------------------

    def get_shipment(self, awb: str) -> Result:
        """Shipment + customer + driver in one dict. Called BEFORE dialling, so the agent starts with context."""
        row = self.conn.execute(
            """SELECT s.*, c.name AS customer_name, c.phone AS customer_phone, c.language,
                      d.name AS driver_name
               FROM shipments s
               JOIN customers c ON c.id = s.customer_id
               JOIN drivers d   ON d.id = s.driver_id
               WHERE s.awb = ?""",
            (awb,),
        ).fetchone()
        if row is None:
            return _fail(f"no shipment with AWB {awb}")
        return {"ok": True, "shipment": dict(row)}

    def get_slots(self, pincode: str, day: str) -> Result:
        """Slots on one day that still have room. day is 'YYYY-MM-DD'."""
        rows = self.conn.execute(
            """SELECT id, day, start_hr, end_hr, capacity - booked AS spaces_left
               FROM slots WHERE pincode = ? AND day = ? AND booked < capacity
               ORDER BY start_hr""",
            (pincode, day),
        ).fetchall()
        return {"ok": True, "slots": [dict(r) for r in rows]}

    # ---- changing ------------------------------------------------------------

    def reschedule(self, awb: str, slot_id: int, idempotency_key: str) -> Result:
        """Book a new slot. Safe to retry: the same key never books twice.

        Flow:
          key seen before? ── yes, same request ──► return the first result (replayed=True)
                          └─ yes, different request ► refuse (a bug in the caller)
                          └─ no ──► checks ──► free old slot, take new slot, save key
        """
        old = self.conn.execute(
            "SELECT awb, slot_id FROM bookings WHERE idempotency_key = ?", (idempotency_key,)
        ).fetchone()
        if old is not None:
            if (old["awb"], old["slot_id"]) != (awb, slot_id):
                return _fail("this idempotency key was already used for a different booking")
            return {"ok": True, "awb": awb, "slot_id": slot_id, "replayed": True}

        shipment = self.conn.execute("SELECT * FROM shipments WHERE awb = ?", (awb,)).fetchone()
        if shipment is None:
            return _fail(f"no shipment with AWB {awb}")
        if shipment["status"] in ("REFUSED", "ESCALATED"):
            return _fail(f"shipment is {shipment['status']}; it cannot be rescheduled")
        slot = self.conn.execute("SELECT * FROM slots WHERE id = ?", (slot_id,)).fetchone()
        if slot is None:
            return _fail(f"no slot with id {slot_id}")
        if slot["pincode"] != shipment["pincode"]:
            return _fail("that slot is for a different pincode")
        if slot["booked"] >= slot["capacity"]:
            return _fail("that slot is full; offer another one")

        with self.conn:
            if shipment["slot_id"] is not None:  # moving an earlier booking: give the old place back
                self.conn.execute("UPDATE slots SET booked = booked - 1 WHERE id = ?", (shipment["slot_id"],))
            self.conn.execute("UPDATE slots SET booked = booked + 1 WHERE id = ?", (slot_id,))
            self.conn.execute("UPDATE shipments SET slot_id = ?, status = 'RESCHEDULED' WHERE awb = ?", (slot_id, awb))
            self.conn.execute(
                "INSERT INTO bookings (idempotency_key, awb, slot_id) VALUES (?, ?, ?)",
                (idempotency_key, awb, slot_id),
            )
        return {
            "ok": True,
            "awb": awb,
            "slot_id": slot_id,
            "replayed": False,
            "day": slot["day"],
            "window": f"{slot['start_hr']}:00-{slot['end_hr']}:00",
        }

    def update_address(self, awb: str, address: str, landmark: str = "") -> Result:
        """Save a corrected address and landmark (the landmark is often what helps the driver most)."""
        address, landmark = address.strip(), landmark.strip()
        if len(address.split()) < 3:  # "near temple" is too vague; "House 7, Gali 4, Shakarpur" is fine
            return _fail("address is too short; ask for house number, street and area")
        with self.conn:
            cur = self.conn.execute(
                "UPDATE shipments SET address = ?, landmark = ? WHERE awb = ?", (address, landmark or None, awb)
            )
        if cur.rowcount == 0:
            return _fail(f"no shipment with AWB {awb}")
        return {"ok": True, "awb": awb, "address": address, "landmark": landmark}

    def mark_refused(self, awb: str, reason: str) -> Result:
        """The customer doesn't want the parcel. Record why: that data is useful to the brand."""
        if not reason.strip():
            return _fail("give a refusal reason")
        with self.conn:
            cur = self.conn.execute(
                "UPDATE shipments SET status = 'REFUSED', refusal_reason = ? WHERE awb = ?", (reason.strip(), awb)
            )
        if cur.rowcount == 0:
            return _fail(f"no shipment with AWB {awb}")
        return {"ok": True, "awb": awb, "status": "REFUSED"}

    def notify_driver(self, driver_id: int, message: str) -> Result:
        if not message.strip():
            return _fail("message is empty")
        if self.conn.execute("SELECT 1 FROM drivers WHERE id = ?", (driver_id,)).fetchone() is None:
            return _fail(f"no driver with id {driver_id}")
        with self.conn:
            self.conn.execute("INSERT INTO driver_notes (driver_id, message) VALUES (?, ?)", (driver_id, message))
        return {"ok": True, "driver_id": driver_id}

    def escalate(self, awb: str, reason: str, summary: str) -> Result:
        """Hand the case to a human, with enough context that they don't have to call again from scratch.
        awb: a shipment's AWB, or an appointment id (the clinic case)."""
        if not summary.strip():
            return _fail("a summary is required so the human has context")
        table = "appointments" if self._is_appointment(awb) else "shipments"
        key = "id" if table == "appointments" else "awb"
        if self.conn.execute(f"SELECT 1 FROM {table} WHERE {key} = ?", (awb,)).fetchone() is None:
            return _fail(f"no record {awb}")
        with self.conn:
            self.conn.execute("INSERT INTO escalations (awb, reason, summary) VALUES (?, ?, ?)", (awb, reason, summary))
            # Only an UNRESOLVED case becomes ESCALATED. A refusal or booking already made stays visible
            # to the human; the escalation row sits next to it instead of erasing it.
            open_ = "('FAILED_ATTEMPT', 'OUT_FOR_DELIVERY')" if table == "shipments" else "('BOOKED')"
            self.conn.execute(f"UPDATE {table} SET status = 'ESCALATED' WHERE {key} = ? AND status IN {open_}", (awb,))
        status = self.conn.execute(f"SELECT status FROM {table} WHERE {key} = ?", (awb,)).fetchone()["status"]
        return {"ok": True, "awb": awb, "status": status}

    def _is_appointment(self, ref: str) -> bool:
        return self.conn.execute("SELECT 1 FROM appointments WHERE id = ?", (ref,)).fetchone() is not None

    # ---- cash on delivery ------------------------------------------------------------------

    def confirm_cod(self, awb: str, amount: int) -> Result:
        """The customer will pay cash at the door. The amount must match: a wrong number said on the phone is
        exactly the mistake that ends in a refused parcel."""
        s = self.conn.execute("SELECT cod_amount, status FROM shipments WHERE awb = ?", (awb,)).fetchone()
        if s is None:
            return _fail(f"no shipment with AWB {awb}")
        if not s["cod_amount"]:
            return _fail("this order is prepaid; there is nothing to pay")
        if int(amount) != s["cod_amount"]:
            return _fail(
                f"the amount to pay is {s['cod_amount']} rupees, not {amount}; tell the customer the right amount"
            )
        if s["status"] in ("REFUSED", "ESCALATED"):
            return _fail(f"shipment is {s['status']}")
        with self.conn:
            self.conn.execute("UPDATE shipments SET status = 'COD_CONFIRMED' WHERE awb = ?", (awb,))
        return {"ok": True, "awb": awb, "status": "COD_CONFIRMED", "amount": s["cod_amount"]}

    def send_payment_link(self, awb: str) -> Result:
        """Pay online instead of cash (mock: nothing is really sent; the status records that a link went out)."""
        s = self.conn.execute(
            "SELECT s.cod_amount, s.status, c.phone FROM shipments s JOIN customers c ON c.id = s.customer_id"
            " WHERE s.awb = ?",
            (awb,),
        ).fetchone()
        if s is None:
            return _fail(f"no shipment with AWB {awb}")
        if not s["cod_amount"]:
            return _fail("this order is prepaid; there is nothing to pay")
        if s["status"] in ("REFUSED", "ESCALATED"):
            return _fail(f"shipment is {s['status']}")
        with self.conn:
            self.conn.execute("UPDATE shipments SET status = 'PAYMENT_LINK_SENT' WHERE awb = ?", (awb,))
        return {"ok": True, "awb": awb, "status": "PAYMENT_LINK_SENT", "sent_to": "the phone number on the order"}

    # ---- the clinic --------------------------------------------------------------------------

    def get_appointment(self, apt: str) -> Result:
        """Appointment + patient in one dict, shaped like a shipment where it can be (customer_name, language)."""
        row = self.conn.execute(
            """SELECT a.*, c.name AS customer_name, c.phone AS customer_phone, c.language, d.day, d.hour
               FROM appointments a
               JOIN customers c ON c.id = a.customer_id
               JOIN doctor_slots d ON d.id = a.slot_id
               WHERE a.id = ?""",
            (apt,),
        ).fetchone()
        if row is None:
            return _fail(f"no appointment {apt}")
        return {"ok": True, "appointment": dict(row)}

    def get_doctor_slots(self, doctor: str, day: str) -> Result:
        rows = self.conn.execute(
            "SELECT id, day, hour FROM doctor_slots WHERE doctor = ? AND day = ? AND taken = 0 ORDER BY hour",
            (doctor, day),
        ).fetchall()
        return {"ok": True, "slots": [dict(r) for r in rows]}

    def confirm_appointment(self, apt: str) -> Result:
        a = self.conn.execute("SELECT status FROM appointments WHERE id = ?", (apt,)).fetchone()
        if a is None:
            return _fail(f"no appointment {apt}")
        if a["status"] in ("CANCELLED", "ESCALATED"):
            return _fail(f"the appointment is {a['status']}")
        with self.conn:
            self.conn.execute("UPDATE appointments SET status = 'CONFIRMED' WHERE id = ?", (apt,))
        return {"ok": True, "appointment": apt, "status": "CONFIRMED"}

    def move_appointment(self, apt: str, slot_id: int, idempotency_key: str) -> Result:
        """Move to another free hour of the SAME doctor. Safe to retry, like reschedule."""
        old = self.conn.execute(
            "SELECT appointment_id, slot_id FROM appointment_moves WHERE idempotency_key = ?", (idempotency_key,)
        ).fetchone()
        if old is not None:
            if (old["appointment_id"], old["slot_id"]) != (apt, slot_id):
                return _fail("this idempotency key was already used for a different move")
            return {"ok": True, "appointment": apt, "slot_id": slot_id, "replayed": True}
        a = self.conn.execute("SELECT * FROM appointments WHERE id = ?", (apt,)).fetchone()
        if a is None:
            return _fail(f"no appointment {apt}")
        if a["status"] in ("CANCELLED", "ESCALATED"):
            return _fail(f"the appointment is {a['status']}")
        slot = self.conn.execute("SELECT * FROM doctor_slots WHERE id = ?", (slot_id,)).fetchone()
        if slot is None:
            return _fail(f"no slot with id {slot_id}")
        if slot["doctor"] != a["doctor"]:
            return _fail(f"that slot is with {slot['doctor']}, not {a['doctor']}")
        if slot["taken"]:
            return _fail("that time is taken; offer another one")
        with self.conn:
            self.conn.execute("UPDATE doctor_slots SET taken = 0 WHERE id = ?", (a["slot_id"],))
            self.conn.execute("UPDATE doctor_slots SET taken = 1 WHERE id = ?", (slot_id,))
            self.conn.execute("UPDATE appointments SET slot_id = ?, status = 'MOVED' WHERE id = ?", (slot_id, apt))
            self.conn.execute(
                "INSERT INTO appointment_moves (idempotency_key, appointment_id, slot_id) VALUES (?, ?, ?)",
                (idempotency_key, apt, slot_id),
            )
        return {"ok": True, "appointment": apt, "slot_id": slot_id, "day": slot["day"], "hour": slot["hour"]}

    def cancel_appointment(self, apt: str, reason: str) -> Result:
        if not reason.strip():
            return _fail("give a reason")
        a = self.conn.execute("SELECT slot_id, status FROM appointments WHERE id = ?", (apt,)).fetchone()
        if a is None:
            return _fail(f"no appointment {apt}")
        if a["status"] == "CANCELLED":
            return {"ok": True, "appointment": apt, "status": "CANCELLED", "replayed": True}
        with self.conn:
            self.conn.execute("UPDATE doctor_slots SET taken = 0 WHERE id = ?", (a["slot_id"],))  # the hour is free
            self.conn.execute(
                "UPDATE appointments SET status = 'CANCELLED', cancel_reason = ? WHERE id = ?", (reason.strip(), apt)
            )
        return {"ok": True, "appointment": apt, "status": "CANCELLED"}
