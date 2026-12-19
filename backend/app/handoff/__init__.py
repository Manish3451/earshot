"""Continuity handoff: Continuity asks Earshot to make a follow-up call, Earshot reports back what was confirmed.

    Continuity ── POST /api/handoff/jobs ──► store.py (the job)        routes.py
    the page   ── ?job=<id> ── start call ──► RescueCall (case freight_followup)   rescue/agent.py, toolbox.py
    toolbox    ── confirmation / ended ─────► events.py ── POST callback_url ──► Continuity

The contract both apps follow: 07-continuity/docs/EARSHOT_HANDOFF.md.
"""
