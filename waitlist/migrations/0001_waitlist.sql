-- The waitlist: one row per email. Filled by waitlist/worker.js from the forms on / and /india.
-- Apply: npx wrangler d1 migrations apply earshot-waitlist --remote   (use --local for wrangler dev)
CREATE TABLE IF NOT EXISTS waitlist (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  email        TEXT NOT NULL UNIQUE,            -- lowercased; signing up again updates the row
  name         TEXT NOT NULL,
  company      TEXT,
  use_case     TEXT,                            -- one of the form's options (worker.js USE_CASES)
  volume       TEXT,                            -- calls a month (worker.js VOLUMES)
  market       TEXT NOT NULL,                   -- 'us' = the main page, 'in' = /india
  country      TEXT,                            -- 2-letter country Cloudflare saw the visit from (the IP itself is not kept)
  utm_source   TEXT,                            -- which ad: copied from the link's utm_ tags
  utm_medium   TEXT,
  utm_campaign TEXT,
  utm_content  TEXT,
  created_at   TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at   TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS waitlist_created ON waitlist (created_at);
