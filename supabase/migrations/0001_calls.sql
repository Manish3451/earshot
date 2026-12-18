-- Earshot: the call log in Supabase Postgres, one owner per call (M3b, 2026-12-18).
-- Run once: Supabase dashboard -> SQL Editor -> New query -> paste this whole file -> Run.
--
--   browser (logged in) ──token──► app on Modal ──secret key──► calls, lines   (the server writes; RLS is bypassed)
--   browser ──publishable key + token──► calls, lines: SELECT only your own rows (row level security)
--
-- Same columns as backend/app/calllog.py (the SQLite log), plus user_id, case_id and voice.

create table if not exists public.calls (
    id                text primary key,
    user_id           uuid not null references auth.users (id) on delete cascade,
    started_at        timestamptz not null default now(),
    ended_at          timestamptz,
    case_id           text,                                  -- failed_delivery, free_talk, ...
    awb               text not null,                         -- the record: AWB, appointment id, or TALK
    customer          text not null,
    language          text not null,
    brain             text not null,                         -- the model, or "keyword"
    voice             text,                                  -- female | male
    outcome           text not null default 'IN_PROGRESS',   -- RESCHEDULED, REFUSED, ESCALATED, NO_RESULT, ...
    turns             integer not null default 0,
    cost_usd          double precision not null default 0,
    interruptions     integer not null default 0,
    median_answer_ms  double precision
);
-- "my calls, newest first" and "how many calls did I start today" both read this index.
create index if not exists calls_by_user_time on public.calls (user_id, started_at desc);

create table if not exists public.lines (
    id       bigint generated always as identity primary key,
    call_id  text not null references public.calls (id) on delete cascade,
    n        integer not null,
    who      text not null,              -- customer | agent
    text     text not null,
    heard    text,                       -- agent line cut off by the customer: the words they heard
    tools    jsonb,                      -- [{"name": "reschedule", "ok": true}]
    timings  jsonb,                      -- the turn's timings
    at       timestamptz not null default now()
);
create index if not exists lines_by_call on public.lines (call_id, n);

-- Row level security: ON with no write policies, so only the server (secret key) can write.
-- A logged-in user may read only their own calls, and the lines of those calls.
alter table public.calls enable row level security;
alter table public.lines enable row level security;

drop policy if exists "read my calls" on public.calls;
create policy "read my calls" on public.calls
    for select to authenticated
    using ((select auth.uid()) = user_id);

drop policy if exists "read lines of my calls" on public.lines;
create policy "read lines of my calls" on public.lines
    for select to authenticated
    using (exists (select 1 from public.calls c where c.id = call_id and c.user_id = (select auth.uid())));
