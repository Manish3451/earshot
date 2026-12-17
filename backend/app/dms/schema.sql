-- Mock delivery management system (DMS).
-- Plain SQL on purpose: SQLite today, Postgres (Supabase) in sprint 3.
-- Only change needed then: "INTEGER PRIMARY KEY" ids become "BIGINT GENERATED ALWAYS AS IDENTITY".

CREATE TABLE IF NOT EXISTS customers (
    id        INTEGER PRIMARY KEY,
    name      TEXT NOT NULL,
    phone     TEXT NOT NULL,
    language  TEXT NOT NULL            -- 'hi', 'hinglish' or 'en': the language the agent calls in
);

CREATE TABLE IF NOT EXISTS drivers (
    id     INTEGER PRIMARY KEY,
    name   TEXT NOT NULL,
    phone  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS slots (
    id        INTEGER PRIMARY KEY,
    pincode   TEXT NOT NULL,
    day       TEXT NOT NULL,           -- 'YYYY-MM-DD'
    start_hr  INTEGER NOT NULL,        -- 17 means 5 pm
    end_hr    INTEGER NOT NULL,
    capacity  INTEGER NOT NULL,
    booked    INTEGER NOT NULL DEFAULT 0,
    CHECK (booked <= capacity)          -- the database itself refuses overbooking
);

CREATE TABLE IF NOT EXISTS shipments (
    awb             TEXT PRIMARY KEY,  -- air waybill: the tracking number
    customer_id     INTEGER NOT NULL REFERENCES customers(id),
    driver_id       INTEGER NOT NULL REFERENCES drivers(id),
    address         TEXT NOT NULL,
    landmark        TEXT,
    pincode         TEXT NOT NULL,
    cod_amount      INTEGER NOT NULL DEFAULT 0,   -- rupees; 0 means prepaid
    status          TEXT NOT NULL,     -- FAILED_ATTEMPT, OUT_FOR_DELIVERY, RESCHEDULED, COD_CONFIRMED,
                                       -- PAYMENT_LINK_SENT, REFUSED, ESCALATED
    failure_reason  TEXT,              -- what the driver reported: 'customer_unavailable', 'address_unclear', ...
    slot_id         INTEGER REFERENCES slots(id),
    refusal_reason  TEXT
);

-- One row per idempotency key: a repeated reschedule finds its key here and books nothing new.
CREATE TABLE IF NOT EXISTS bookings (
    idempotency_key  TEXT PRIMARY KEY,
    awb              TEXT NOT NULL REFERENCES shipments(awb),
    slot_id          INTEGER NOT NULL REFERENCES slots(id),
    created_at       TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS driver_notes (
    id          INTEGER PRIMARY KEY,
    driver_id   INTEGER NOT NULL REFERENCES drivers(id),
    message     TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- One row per escalation. awb holds a shipment's AWB or an appointment id ('APT2001'): no foreign key, because
-- it can point into either table (the code checks the record exists before writing).
CREATE TABLE IF NOT EXISTS escalations (
    id          INTEGER PRIMARY KEY,
    awb         TEXT NOT NULL,
    reason      TEXT NOT NULL,
    summary     TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);


-- The clinic (the "clinic reminder" case): a doctor's free hours, and patients' appointments in them.
CREATE TABLE IF NOT EXISTS doctor_slots (
    id      INTEGER PRIMARY KEY,
    doctor  TEXT NOT NULL,
    day     TEXT NOT NULL,           -- 'YYYY-MM-DD'
    hour    INTEGER NOT NULL,        -- 16 means a 4 pm appointment
    taken   INTEGER NOT NULL DEFAULT 0 CHECK (taken IN (0, 1))   -- one patient per slot
);

CREATE TABLE IF NOT EXISTS appointments (
    id             TEXT PRIMARY KEY,  -- 'APT2001'
    customer_id    INTEGER NOT NULL REFERENCES customers(id),   -- the patient
    clinic         TEXT NOT NULL,
    doctor         TEXT NOT NULL,
    slot_id        INTEGER NOT NULL REFERENCES doctor_slots(id),
    status         TEXT NOT NULL,     -- BOOKED, CONFIRMED, MOVED, CANCELLED, ESCALATED
    cancel_reason  TEXT
);

-- Like bookings: a repeated move with the same key changes nothing.
CREATE TABLE IF NOT EXISTS appointment_moves (
    idempotency_key  TEXT PRIMARY KEY,
    appointment_id   TEXT NOT NULL REFERENCES appointments(id),
    slot_id          INTEGER NOT NULL REFERENCES doctor_slots(id)
);
