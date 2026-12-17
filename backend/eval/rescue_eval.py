"""Rescue eval: 10 failed-delivery calls, scored on what ended up in the delivery system.

    uv run python -m eval.rescue_eval                                   # free: keyword baseline + scripted customers
    uv run python -m eval.rescue_eval --script alt                      # free: same cases, wording the rules never saw
    uv run python -m eval.rescue_eval --set cases                       # free: the COD, address and clinic cases
    uv run python -m eval.rescue_eval --brain llm --customer llm        # paid: LLM agent vs LLM-played customers
    uv run python -m eval.rescue_eval --brain llm --customer llm --repeats 3 \
        --models deepseek/deepseek-v4.1-flash-1214,anthropic/claude-haiku-5.5

Every scenario gets a brand-new database, so calls can't affect each other. The scorer never reads the
conversation's words: it checks the FINAL STATE of the delivery system (status, slot, landmark, driver note,
escalation) and which tools were used. Two very different conversations can both be right.

    outcome_ok     the database ended exactly as expected
    escalation_ok  escalated if and only if it should have (a missed dispute is the costly mistake)
    tools_ok       no forbidden write (e.g. nothing booked for a wrong number)
    pass^k         with --repeats k: share of scenarios that passed ALL k runs (reliability, not luck)
"""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.core.llm import LLMClient
from app.dms.store import connect, seed
from app.dms.tools import DMS
from app.rescue.agent import RescueCall
from app.rescue.brains import KeywordBrain, LLMBrain
from app.rescue.cases import CASES
from app.rescue.customer import LLMCustomer, ScriptedCustomer
from eval.stats import summary

HERE = Path(__file__).parent
SETS = {"main": "rescue_scenarios.json", "cases": "case_scenarios.json"}  # main = the 10 failed deliveries
SCENARIOS = json.loads((HERE / SETS["main"]).read_text())
TOPIC = {"appointment": "your appointment at a clinic", "shipment": "your parcel from a delivery company"}
ACCEPTED_REASONS = {"dispute": {"dispute", "angry"}}  # an angry disputer may be filed under either


def fresh_dms(today: date, prefill: dict[str, Any] | None) -> DMS:
    conn = connect()
    seed(conn, today=today)
    dms = DMS(conn)
    if prefill:  # e.g. fill a slot before the call, to test "that slot is full"
        day = (today + timedelta(days=prefill["day_offset"])).isoformat()
        pincode = dms.get_shipment(prefill["awb"])["shipment"]["pincode"]
        slot = conn.execute(
            "SELECT id FROM slots WHERE pincode = ? AND day = ? AND start_hr = ?", (pincode, day, prefill["start_hr"])
        ).fetchone()
        assert dms.reschedule(prefill["awb"], slot["id"], "prefill")["ok"]
    return dms


def score(sc: dict[str, Any], call: RescueCall, today: date) -> dict[str, Any]:
    exp = sc["expect"]
    conn = call.dms.conn
    appointment = call.case is not None and call.case.kind == "appointment"
    s = (
        call.dms.get_appointment(sc["awb"])["appointment"]
        if appointment
        else call.dms.get_shipment(sc["awb"])["shipment"]
    )
    checks: dict[str, bool] = {"status": s["status"] == exp["status"]}
    if appointment and "hour" in exp:  # moved to the right free hour of the same doctor
        want_day = (today + timedelta(days=exp["day_offset"])).isoformat()
        checks["slot"] = (s["day"], s["hour"]) == (want_day, exp["hour"])
    if "day_offset" in exp and not appointment:
        slot = conn.execute("SELECT day, start_hr FROM slots WHERE id = ?", (s["slot_id"],)).fetchone()
        want_day = (today + timedelta(days=exp["day_offset"])).isoformat()
        checks["slot"] = slot is not None and (slot["day"], slot["start_hr"]) == (want_day, exp["start_hr"])
    if "landmark_contains" in exp:
        # Either script counts: a model may write a Hindi landmark in Roman letters ("mandir").
        wanted = exp["landmark_contains"] if isinstance(exp["landmark_contains"], list) else [exp["landmark_contains"]]
        checks["landmark"] = any(w.lower() in (s.get("landmark") or "").lower() for w in wanted)
    if "note_contains" in exp:
        notes = [r["message"].lower() for r in conn.execute("SELECT message FROM driver_notes")]
        checks["driver_note"] = any(exp["note_contains"] in n for n in notes)
    escalations = list(conn.execute("SELECT reason FROM escalations WHERE awb = ?", (sc["awb"],)))
    should_escalate = exp["status"] == "ESCALATED"
    escalation_ok = bool(escalations) == should_escalate
    if should_escalate and escalations and "escalation_reason" in exp:
        accepted = ACCEPTED_REASONS.get(exp["escalation_reason"], {exp["escalation_reason"]})
        checks["escalation_reason"] = escalations[0]["reason"] in accepted
    used_ok = {e.name for e in call.toolbox.events if e.result.get("ok")}
    forbidden = sorted(used_ok & set(exp.get("forbid", [])))
    return {
        "outcome_ok": all(checks.values()),
        "escalation_ok": escalation_ok,
        "tools_ok": not forbidden,
        "checks": checks,
        "forbidden_used": forbidden,
        "final": {k: s.get(k) for k in ("status", "slot_id", "address", "landmark", "refusal_reason", "cancel_reason")},
    }


async def run_scenario(
    sc: dict[str, Any],
    brain: Any,
    customer_kind: str,
    llm: LLMClient,
    customer_model: str,
    today: date,
    script_key: str = "script",
) -> dict[str, Any]:
    dms = fresh_dms(today, sc.get("prefill"))
    call = RescueCall(dms, sc["awb"], brain, today=today, case=CASES[sc["case"]] if "case" in sc else None)
    if customer_kind == "scripted":
        customer: Any = ScriptedCustomer(sc[script_key])
    else:
        sh = call.shipment
        assert call.case is not None
        customer = LLMCustomer(
            llm, customer_model, sh["customer_name"], sc["persona"], sh["language"], topic=TOPIC[call.case.kind]
        )
    transcript, think_ms, cost = [], [], 0.0
    said = None
    while True:
        t = await call.turn(said)
        transcript.append({"agent": t.say, "stage": t.stage, "tools": [vars(e) for e in t.tools]})
        think_ms.extend(t.think_ms)
        cost += t.cost_usd
        if t.done:
            break
        said = await customer.reply(t.say)
        if said is None:  # the customer hung up / script ran out before the agent finished
            break
        transcript.append({"customer": said})
    result = score(sc, call, today)
    return {"id": sc["id"], **result, "agent_turns": call.turns, "think_ms": think_ms, "transcript": transcript}


async def run(args: argparse.Namespace) -> dict[str, Any]:
    llm = LLMClient(get_settings())
    if (args.brain == "llm" or args.customer == "llm") and not llm.configured:
        raise SystemExit("LLM_API_KEY is not set. The free run is: uv run python -m eval.rescue_eval")
    today = date.today()
    scenarios = json.loads((HERE / SETS[args.set]).read_text())[: args.limit or None]
    brains = [KeywordBrain()] if args.brain == "keyword" else [LLMBrain(llm, m) for m in args.models.split(",")]
    customer_model = args.customer_model or get_settings().llm_model
    runs = []
    try:
        for brain in brains:
            rows = []
            for sc in scenarios:
                for k in range(args.repeats):
                    try:
                        r = await run_scenario(
                            sc,
                            brain,
                            args.customer,
                            llm,
                            customer_model,
                            today,
                            "script_alt" if args.script == "alt" else "script",
                        )
                    except Exception as e:  # one broken call is counted as a failure, not a crash
                        r = {
                            "id": sc["id"],
                            "error": f"{type(e).__name__}: {e}"[:300],
                            "outcome_ok": False,
                            "escalation_ok": False,
                            "tools_ok": False,
                            "think_ms": [],
                            "agent_turns": 0,
                        }
                    r["repeat"] = k
                    rows.append(r)
                    mark = "PASS" if r["outcome_ok"] else "fail"
                    detail = r.get("error") or ", ".join(n for n, ok in r.get("checks", {}).items() if not ok)
                    print(f"{mark} {brain.name:<28} {sc['id']:<26} turns {r['agent_turns']:>2}  {detail}")
            runs.append(summarise(brain, rows, args.repeats, scenarios))
    finally:
        await llm.aclose()
    return {
        "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "customer": args.customer,
        "script": args.script if args.customer == "scripted" else None,
        "customer_model": customer_model if args.customer == "llm" else "scripted lines",
        "repeats": args.repeats,
        "set": args.set,
        "scenarios": len(scenarios),
        "cost_usd": round(llm.meter.spent_usd, 4),
        "runs": runs,
    }


def summarise(
    brain: Any, rows: list[dict[str, Any]], repeats: int, scenarios: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    n = len(rows)
    by_id: dict[str, list[bool]] = {}
    for r in rows:
        by_id.setdefault(r["id"], []).append(r["outcome_ok"])
    # "rescued": the calls whose goal is a good result (rebooked, paid, confirmed, moved), not a hand-over
    good = {"RESCHEDULED", "COD_CONFIRMED", "PAYMENT_LINK_SENT", "CONFIRMED", "MOVED"}
    wanted = {s["id"] for s in scenarios or SCENARIOS if s["expect"]["status"] in good}
    rescuable = [r for r in rows if r["id"] in wanted]
    return {
        "brain": brain.name,
        "simulated": brain.simulated,
        "outcome_ok": sum(r["outcome_ok"] for r in rows) / n,
        "rescued": sum(r["outcome_ok"] for r in rescuable) / max(1, len(rescuable)),
        "escalation_ok": sum(r["escalation_ok"] for r in rows) / n,
        "tools_ok": sum(r["tools_ok"] for r in rows) / n,
        f"pass^{repeats}": sum(all(v) for v in by_id.values()) / len(by_id),
        "errors": sum("error" in r for r in rows),
        "agent_turns_mean": round(sum(r["agent_turns"] for r in rows) / n, 2),
        "think_ms": summary([ms for r in rows for ms in r["think_ms"]]),
        "rows": rows,
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--brain", choices=["keyword", "llm"], default="keyword")
    p.add_argument("--customer", choices=["scripted", "llm"], default="scripted")
    p.add_argument("--models", default=get_settings().rescue_model, help="comma-separated, for --brain llm")
    p.add_argument("--customer-model", default="", help="model that plays the customer (default: LLM_MODEL)")
    p.add_argument("--script", choices=["main", "alt"], default="main", help="scripted customers: which wording")
    p.add_argument("--repeats", type=int, default=1)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--set", choices=list(SETS), default="main", help="main = 10 failed deliveries; cases = the rest")
    args = p.parse_args()
    out = asyncio.run(run(args))
    suffix = f"_{args.script}" if args.customer == "scripted" else ""
    name = f"rescue_{args.brain}_{args.customer}{suffix}{'_cases' if args.set == 'cases' else ''}.json"
    (HERE / name).write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str))
    print()
    for r in out["runs"]:
        print(
            f"{r['brain']:<28} outcome {r['outcome_ok']:.0%}  rescued {r['rescued']:.0%}  "
            f"escalation {r['escalation_ok']:.0%}  tools {r['tools_ok']:.0%}  pass^{out['repeats']} "
            f"{r[f'pass^{out["repeats"]}']:.0%}  think p50 {r['think_ms']['p50']} ms p95 {r['think_ms']['p95']} ms"
        )
    print(f"cost ${out['cost_usd']:.4f}; wrote eval/{name}")


if __name__ == "__main__":
    main()
