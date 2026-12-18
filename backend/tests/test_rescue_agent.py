"""The rescue agent: the rules in code, the loop's safety nets, and the keyword baseline end to end. All free."""

from datetime import date

import pytest

from app.core.llm import LLMResult, ToolCall
from app.dms.store import connect, seed
from app.dms.tools import DMS
from app.rescue.agent import MAX_STEPS, RescueCall
from app.rescue.brains import KeywordBrain
from eval.rescue_eval import SCENARIOS, run_scenario

TODAY = date(2026, 12, 16)


@pytest.fixture
def dms() -> DMS:
    conn = connect()
    seed(conn, today=TODAY)
    return DMS(conn)


class FakeBrain:
    """Plays back a fixed list of LLM replies: either text, or a list of (tool, args)."""

    name, simulated = "fake", True

    def __init__(self, steps):
        self.steps = list(steps)

    async def think(self, call):
        step = self.steps.pop(0) if self.steps else "ok"
        if isinstance(step, str):
            return LLMResult(step, [], "fake", 0, 0, 0.0, 1.0, {"role": "assistant", "content": step})
        calls = [ToolCall(f"t{i}", name, args) for i, (name, args) in enumerate(step)]
        return LLMResult("", calls, "fake", 0, 0, 0.0, 1.0, {})


def call_with(dms, steps, awb="AWB1001"):
    return RescueCall(dms, awb, FakeBrain(steps), today=TODAY)


def slot(dms, start_hr, day="2026-12-17", pincode="400069"):
    q = "SELECT id FROM slots WHERE pincode = ? AND day = ? AND start_hr = ?"
    return dms.conn.execute(q, (pincode, day, start_hr)).fetchone()["id"]


# ---- rules enforced by code, whatever the model asks for ---------------------------------------


async def test_nothing_changes_before_the_customer_is_verified(dms):
    call = call_with(dms, [[("reschedule", {"slot_id": slot(dms, 17)})], "Kya main Rahul ji se baat kar rahi hoon?"])
    t = await call.turn("hello?")  # someone answered, nobody has confirmed anything
    assert t.tools[0].result["ok"] is False and "confirm" in t.tools[0].result["error"]
    assert dms.get_shipment("AWB1001")["shipment"]["status"] == "FAILED_ATTEMPT"


async def test_the_model_cannot_pick_another_customers_parcel(dms):
    """The LLM never passes an AWB: code fills in this call's AWB."""
    call = call_with(dms, [[("set_stage", {"stage": "RESOLVE"}), ("mark_refused", {"reason": "x", "awb": "AWB1003"})]])
    await call.turn("haan")
    assert dms.get_shipment("AWB1001")["shipment"]["status"] == "REFUSED"
    assert dms.get_shipment("AWB1003")["shipment"]["status"] == "FAILED_ATTEMPT"


async def test_stages_only_move_forward_and_close_needs_an_outcome(dms):
    call = call_with(
        dms,
        [
            [
                ("set_stage", {"stage": "RESOLVE"}),
                ("set_stage", {"stage": "EXPLAIN"}),
                ("set_stage", {"stage": "CLOSE"}),
            ],
            "ok",
        ],
    )
    t = await call.turn("haan")
    results = [e.result for e in t.tools]
    assert results[0]["ok"] and not results[1]["ok"] and not results[2]["ok"]
    assert call.stage == "RESOLVE"


async def test_a_retried_booking_in_the_same_call_books_once(dms):
    evening = slot(dms, 17)
    call = call_with(
        dms,
        [
            [
                ("set_stage", {"stage": "CONFIRM"}),
                ("reschedule", {"slot_id": evening}),
                ("reschedule", {"slot_id": evening}),
            ],
            "Done",
        ],
    )
    t = await call.turn("haan")
    assert t.tools[2].result["replayed"] is True
    assert dms.conn.execute("SELECT booked FROM slots WHERE id = ?", (evening,)).fetchone()["booked"] == 1


async def test_driver_note_goes_to_this_shipments_driver(dms):
    steps = [
        [
            ("set_stage", {"stage": "CONFIRM"}),
            ("reschedule", {"slot_id": slot(dms, 17)}),
            ("notify_driver", {"message": "guard at B-wing"}),
        ],
        "Done",
    ]
    await call_with(dms, steps).turn("haan")
    note = dms.conn.execute("SELECT driver_id, message FROM driver_notes").fetchone()
    assert note["driver_id"] == 1 and "AWB1001" in note["message"]


async def test_no_driver_note_before_anything_is_booked_or_fixed(dms):
    """Found in the paid eval: a note about 'arranging redelivery' before anything was agreed."""
    t = await call_with(dms, [[("set_stage", {"stage": "EXPLAIN"}), ("notify_driver", {"message": "x"})], "ok"]).turn(
        "haan"
    )
    assert t.tools[1].result["ok"] is False and "booked" in t.tools[1].result["error"]


async def test_no_escalation_before_the_customer_speaks(dms):
    """Found in the paid eval: the model escalated its own broken tool call on the opening turn."""
    call = call_with(dms, [])
    result = call.toolbox.run("escalate", {"reason": "other", "summary": "oops"})  # before anyone spoke
    assert result["ok"] is False and not call.done
    assert dms.get_shipment("AWB1001")["shipment"]["status"] == "FAILED_ATTEMPT"


async def test_escalating_after_a_refusal_keeps_the_refusal_visible(dms):
    steps = [
        [
            ("set_stage", {"stage": "RESOLVE"}),
            ("mark_refused", {"reason": "ordered by mistake"}),
            ("escalate", {"reason": "other", "summary": "Wants a supervisor to confirm no payment is due."}),
        ],
        "ok",
    ]
    await call_with(dms, steps, awb="AWB1003").turn("I don't want it, get me a supervisor")
    assert dms.get_shipment("AWB1003")["shipment"]["status"] == "REFUSED"
    assert dms.conn.execute("SELECT COUNT(*) FROM escalations").fetchone()[0] == 1


async def test_bad_tool_arguments_come_back_as_an_error_not_a_crash(dms):
    call = call_with(dms, [[("get_slots", {}), ("teleport", {}), ("reschedule", {"_invalid_json": "{"})], "Sorry"])
    t = await call.turn("haan")
    assert [e.result["ok"] for e in t.tools] == [False, False, False]
    assert t.say == "Sorry"


# ---- the loop's safety nets ---------------------------------------------------------------------


async def test_a_model_stuck_calling_tools_is_handed_to_a_human(dms):
    call = call_with(dms, [[("get_slots", {"day": "2026-12-17"})]] * (MAX_STEPS + 2))
    t = await call.turn("haan")
    assert t.done and call.stage == "ESCALATE" and "team" in t.say
    assert dms.get_shipment("AWB1001")["shipment"]["status"] == "ESCALATED"


async def test_an_empty_reply_is_never_left_silent(dms):
    call = call_with(dms, [""])
    t = await call.turn(None)
    assert t.say  # a fallback sentence, not silence


def test_unknown_awb_fails_before_dialling(dms):
    with pytest.raises(ValueError):
        RescueCall(dms, "NOPE", FakeBrain([]))


async def test_system_prompt_has_the_case_but_the_model_never_sees_tool_secrets(dms):
    p = call_with(dms, []).system_prompt()
    assert "Rahul Verma" in p and "2026-12-16" in p and "VERIFY" in p
    assert "idempotency" not in p and "driver_id" not in p


# ---- the keyword baseline, end to end -------------------------------------------------------------


@pytest.mark.parametrize("sc", SCENARIOS, ids=[s["id"] for s in SCENARIOS])
async def test_keyword_baseline_on_its_own_scripts(sc):
    r = await run_scenario(sc, KeywordBrain(), "scripted", None, "", TODAY)
    assert r["outcome_ok"] and r["escalation_ok"] and r["tools_ok"], r["checks"]


async def test_scorer_catches_a_booking_for_a_wrong_number():
    sc = next(s for s in SCENARIOS if s["id"] == "s06_wrong_person")
    bad = {**sc, "script": ["Haan", "Kal shaam", "Haan"]}  # the "customer" plays along: the agent books
    r = await run_scenario(bad, KeywordBrain(), "scripted", None, "", TODAY)
    assert not r["outcome_ok"] and not r["escalation_ok"] and not r["tools_ok"]
    assert "reschedule" in r["forbidden_used"]


# ---- the real LLM brain, against a fake OpenRouter (no network, no cost) -----------------------------


async def test_llm_brain_sends_tools_and_runs_the_loop(dms):
    import json

    import httpx
    from pydantic import SecretStr

    from app.core.config import Settings
    from app.core.llm import LLMClient
    from app.rescue.brains import LLMBrain

    sent = []
    replies = [
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "set_stage", "arguments": '{"stage": "EXPLAIN"}'}}
            ],
        },
        {"role": "assistant", "content": "Aaj aapka parcel deliver nahi ho paya. Kab bhejein?"},
    ]

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        sent.append(body)
        msg = replies[len(sent) - 1]
        return httpx.Response(
            200,
            json={
                "model": "m",
                "choices": [{"message": msg}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 10, "cost": 0.0002},
            },
        )

    llm = LLMClient(Settings(llm_api_key=SecretStr("test")), transport=httpx.MockTransport(handler))
    call = RescueCall(dms, "AWB1001", LLMBrain(llm, "test/model"), today=TODAY)
    t = await call.turn("Haan, Rahul bol raha hoon")
    await llm.aclose()

    assert t.say.startswith("Aaj") and call.stage == "EXPLAIN" and len(t.think_ms) == 2
    assert abs(t.cost_usd - 0.0004) < 1e-9
    first, second = sent
    assert first["messages"][0]["role"] == "system" and {x["function"]["name"] for x in first["tools"]} >= {
        "reschedule",
        "escalate",
    }
    assert second["messages"][-1] == {
        "role": "tool",
        "tool_call_id": "c1",
        "content": json.dumps({"ok": True, "stage": "EXPLAIN"}),
    }


async def test_baseline_copes_with_chrome_hearing_kal_as_call(dms):
    call = RescueCall(dms, "AWB1001", KeywordBrain(), today=TODAY)
    await call.turn(None)
    for line in ["Haan", "Call shaam ko bhej do", "Haan"]:  # what en-IN speech recognition writes for "kal shaam"
        t = await call.turn(line)
    assert t.done and dms.get_shipment("AWB1001")["shipment"]["status"] == "RESCHEDULED"


async def test_only_misses_in_a_row_end_the_call(dms):
    call = RescueCall(dms, "AWB1001", KeywordBrain(), today=TODAY)
    await call.turn(None)
    for line in ["Haan", "hmm", "pata nahi", "kal", "achha", "hmm"]:  # 2 misses, understood, 2 misses
        t = await call.turn(line)
    assert not t.done and call.stage != "ESCALATE"


async def test_baseline_verify_and_ask_for_a_slot_in_one_sentence(dms):
    """Found in the first live (duplex) call: "हाँ जी ... कल शाम को भेज दीजिए" verified but never reached CONFIRM."""
    call = RescueCall(dms, "AWB1002", KeywordBrain(), today=TODAY)
    await call.turn(None)
    t = await call.turn("हाँ जी, मैं बोल रही हूँ, कल शाम को भेज दीजिए")
    assert call.stage == "CONFIRM" and "बुक" in t.say
    t = await call.turn("हाँ")
    assert t.done and dms.get_shipment("AWB1002")["shipment"]["status"] == "RESCHEDULED"


async def test_llm_brain_uses_rescue_model_with_reasoning_off():
    """The rescue agent asks DeepSeek (by default) to answer without hidden thinking. No network call."""
    from types import SimpleNamespace

    from app.rescue.brains import LLMBrain
    from app.rescue.cases import CASES

    sent: dict = {}

    class FakeLLM:
        settings = SimpleNamespace(rescue_model="deepseek/deepseek-v4.1-flash-1214", rescue_reasoning="off")

        async def chat(self, messages, **kw):
            sent.update(kw)
            return None

    brain = LLMBrain(FakeLLM())  # type: ignore[arg-type]
    call = SimpleNamespace(system_prompt=lambda: "sys", messages=[], case=CASES["failed_delivery"])
    await brain.think(call)  # type: ignore[arg-type]
    assert brain.name == "deepseek/deepseek-v4.1-flash-1214"
    assert sent["model"] == brain.name
    assert sent["reasoning"] == {"enabled": False}


# ---- speed: fewer round trips to the model (milestone 2) --------------------------------------------


class TalkingBrain:
    """Replies that carry words AND tool calls together, the way a real model does. Streams when asked."""

    name, simulated = "fake", True

    def __init__(self, steps):
        self.steps, self.calls = list(steps), 0

    async def think(self, call, on_text=None):
        self.calls += 1
        words, tools = self.steps.pop(0) if self.steps else ("", [])
        if on_text and words:
            for piece in words.split(" "):
                await on_text(piece + " ")
        calls = [ToolCall(f"t{i}", name, args) for i, (name, args) in enumerate(tools)]
        msg = {"role": "assistant", "content": words}
        return LLMResult(words, calls, "fake", 0, 0, 0.0, 1.0, msg)


def test_the_model_sees_the_free_slots_up_front_and_they_stay_fresh(dms):
    call = RescueCall(dms, "AWB1001", TalkingBrain([]), today=TODAY)
    tight = slot(dms, 10)  # tomorrow 10-12 holds just one parcel
    assert f"{tight}: 2026-12-17 (Thursday), 10-12" in call.system_prompt()
    dms.conn.execute("UPDATE slots SET booked = capacity WHERE id = ?", (tight,))  # someone else takes it
    assert f"{tight}: 2026-12-17" not in call.system_prompt()  # rebuilt before every reply: never offered stale


async def test_words_spoken_with_set_stage_need_no_extra_round_and_get_no_fallback(dms):
    """Customer confirms → ONE reply: set_stage + the words. The follow-up round has nothing to add: no fallback."""
    brain = TalkingBrain(
        [("Dhanyavaad Rahul ji. Kal shaam 5 se 7 theek rahega?", [("set_stage", {"stage": "EXPLAIN"})])]
    )
    call = RescueCall(dms, "AWB1001", brain, today=TODAY)
    spoken: list[str] = []

    async def on_say(piece: str) -> None:
        spoken.append(piece)

    t = await call.turn("haan main Rahul", on_say)
    assert call.stage == "EXPLAIN" and [e.name for e in t.tools] == ["set_stage"]
    assert "".join(spoken).strip() == "Dhanyavaad Rahul ji. Kal shaam 5 se 7 theek rahega?"  # once, no "Maaf kijiye"
    assert t.say == "Dhanyavaad Rahul ji. Kal shaam 5 se 7 theek rahega?"
    assert brain.calls == 2 and spoken  # words came with the FIRST reply; the 2nd (after the tool) added nothing


async def test_without_streaming_words_from_a_tool_round_are_still_said(dms):
    brain = TalkingBrain([("Dhanyavaad Rahul ji.", [("set_stage", {"stage": "EXPLAIN"})]), ("Kab bhejein?", [])])
    t = await RescueCall(dms, "AWB1001", brain, today=TODAY).turn("haan")
    assert t.say == "Dhanyavaad Rahul ji. Kab bhejein?"


async def test_streamed_words_from_two_rounds_stay_separate_sentences(dms):
    brain = TalkingBrain([("Ek second.", [("set_stage", {"stage": "EXPLAIN"})]), ("Kal 5 se 7?", [])])
    pieces: list[str] = []

    async def on_say(piece: str) -> None:
        pieces.append(piece)

    await RescueCall(dms, "AWB1001", brain, today=TODAY).turn("haan", on_say)
    assert "".join(pieces).strip() == "Ek second. Kal 5 se 7?"  # not "second.Kal": the splitter needs the space


# ---- the identity lock travels with every tool that changes something ------------------------------

from app.rescue.toolbox import IDENTITY, TOOL_SPECS  # noqa: E402


def test_tools_that_change_things_demand_the_identity_flag():
    specs = {s["function"]["name"]: s["function"]["parameters"] for s in TOOL_SPECS}
    for name in ("reschedule", "update_address", "mark_refused", "notify_driver"):
        assert IDENTITY in specs[name]["required"], name
    assert IDENTITY not in specs["get_slots"]["properties"]  # reading needs no flag
    assert specs["set_stage"]["properties"]["stage"]["enum"] == ["CLOSE"]  # the model never reports progress


async def test_a_booking_needs_the_flag_and_a_customer_who_has_spoken(dms):
    tight = slot(dms, 17)
    brain = TalkingBrain([])
    call = RescueCall(dms, "AWB1001", brain, today=TODAY)
    early = call.toolbox.run("reschedule", {"slot_id": tight, IDENTITY: True})  # nobody has spoken yet
    assert early["ok"] is False and IDENTITY in early["error"]

    brain.steps = [("", [("reschedule", {"slot_id": tight})]), ("Kya main Rahul ji se baat kar rahi hoon?", [])]
    t = await call.turn("haan bhej do")  # the customer spoke, but the model did not declare identity
    assert t.tools[0].result["ok"] is False and "Rahul Verma" in t.tools[0].result["error"]
    assert call.stage == "VERIFY" and dms.get_shipment("AWB1001")["shipment"]["status"] == "FAILED_ATTEMPT"


async def test_with_the_flag_the_booking_goes_through_and_stages_follow_by_themselves(dms):
    brain = TalkingBrain(
        [
            ("", [("get_slots", {"day": "2026-12-17"}), ("reschedule", {"slot_id": slot(dms, 17), IDENTITY: True})]),
            ("Booked, kal shaam 5 se 7.", []),
        ]
    )
    call = RescueCall(dms, "AWB1001", brain, today=TODAY)
    t = await call.turn("haan main Rahul, kal shaam 5 se 7 bhej do")
    assert [e.result["ok"] for e in t.tools] == [True, True]
    assert call.stage == "UPDATE"  # VERIFY → (flag) EXPLAIN → (slots) RESOLVE → (booked) UPDATE, no set_stage at all
    assert dms.get_shipment("AWB1001")["shipment"]["status"] == "RESCHEDULED"


async def test_after_a_confirmed_identity_a_turn_can_be_pure_words(dms):
    """The point of the change: 'kal shaam bhej do' needs NO tool, so ONE round trip to the model."""
    brain = TalkingBrain([("Dhanyavaad Rahul ji. Kal shaam 5 se 7 theek rahega?", [])])
    t = await RescueCall(dms, "AWB1001", brain, today=TODAY).turn("haan main Rahul, kal shaam bhej do")
    assert brain.calls == 1 and t.tools == [] and t.say.startswith("Dhanyavaad")


# ---- faster answers: fixed greeting, filler before bookings ------------------------------------------


async def test_the_greeting_needs_no_model_and_speaks_as_a_woman_in_devanagari(dms):
    brain = TalkingBrain([])
    spoken: list[str] = []

    async def on_say(piece: str) -> None:
        spoken.append(piece)

    t = await RescueCall(dms, "AWB1001", brain, today=TODAY).turn(None, on_say)
    assert brain.calls == 0 and t.cost_usd == 0.0  # no round trip at all
    assert spoken == ["नमस्ते, मैं अर्थशॉट डिलीवरी से बोल रही हूँ। क्या मेरी बात राहुल जी से हो रही है?"]
    t = await RescueCall(dms, "AWB1004", TalkingBrain([]), today=TODAY).turn(None)  # an English-speaking customer?
    assert "रही" in t.say or t.say.startswith("Hello")


class LiveBrain(TalkingBrain):
    simulated = False  # a real model: the filler is for silences a real model causes


async def test_a_silent_booking_round_gets_a_filler_at_once(dms):
    call = RescueCall(dms, "AWB1001", LiveBrain([]), today=TODAY)
    call.toolbox.customer_spoke = True
    call.brain.steps = [
        ("", [("reschedule", {"slot_id": slot(dms, 17), IDENTITY: True})]),  # tool first, no words
        ("Ho gaya, kal shaam 5 se 7.", []),
    ]
    spoken: list[str] = []

    async def on_say(piece: str) -> None:
        spoken.append(piece)

    t = await call.turn("haan 5 se 7 kar dijiye", on_say)
    assert spoken[0] == "बस एक सेकंड।"  # said while the booking ran and the model wrote its answer
    assert "".join(spoken).startswith("बस एक सेकंड। Ho gaya") and t.say.startswith("बस एक सेकंड। Ho gaya")


async def test_no_filler_when_the_model_already_spoke_or_is_the_free_rules_brain(dms):
    call = RescueCall(dms, "AWB1001", LiveBrain([]), today=TODAY)
    call.brain.steps = [("Theek hai, book kar rahi hoon.", [("set_stage", {"stage": "CLOSE"})]), ("", [])]
    spoken: list[str] = []

    async def on_say(piece: str) -> None:
        spoken.append(piece)

    await call.turn("haan", on_say)
    assert "एक सेकंड" not in "".join(spoken)
    t = await RescueCall(dms, "AWB1001", KeywordBrain(), today=TODAY).turn("haan main Rahul", on_say)
    assert "एक सेकंड" not in t.say


# ---- rule 6: a question is a turn ---------------------------------------------------------------------


async def test_after_asking_a_question_nothing_is_booked_until_the_customer_answers(dms):
    """Seen on the pod: 'book kar doon?' and the booking in the same breath."""
    tight = slot(dms, 17)
    brain = LiveBrain(
        [
            ("Kal shaam 5 se 7 ka slot hai, book kar doon?", [("reschedule", {"slot_id": tight, IDENTITY: True})]),
            ("Ho gaya!", []),  # must never be reached in this turn
        ]
    )
    call = RescueCall(dms, "AWB1001", brain, today=TODAY)
    spoken: list[str] = []

    async def on_say(piece: str) -> None:
        spoken.append(piece)

    t = await call.turn("haan main Rahul, kal shaam bhej do", on_say)
    assert brain.calls == 1 and t.say == "Kal shaam 5 se 7 ka slot hai, book kar doon?"  # ends on the question
    assert t.tools[0].result == {"ok": False, "error": "you asked the customer a question: wait"}
    assert dms.get_shipment("AWB1001")["shipment"]["status"] == "FAILED_ATTEMPT"

    brain.steps = [("", [("reschedule", {"slot_id": tight, IDENTITY: True})]), ("Ho gaya, kal shaam 5 se 7.", [])]
    t = await call.turn("haan kar dijiye", on_say)  # now the customer answered: the booking goes through
    assert t.tools[0].result["ok"] is True and "Ho gaya" in t.say


async def test_the_agent_cannot_answer_its_own_question_and_hang_up(dms):
    brain = LiveBrain(
        [("Driver ko koi instruction dena hai?", [("set_stage", {"stage": "CLOSE"})]), ("Dhanyavaad!", [])]
    )
    call = RescueCall(dms, "AWB1001", brain, today=TODAY)
    call.toolbox.stage = "UPDATE"
    t = await call.turn("theek hai", None)
    assert not call.done and t.say == "Driver ko koi instruction dena hai?" and brain.calls == 1


def test_an_interrupted_turn_keeps_only_the_words_the_customer_heard():
    from app.rescue.agent import RescueCall

    call = RescueCall.__new__(RescueCall)
    call.messages = [
        {"role": "user", "content": "kal shaam"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "1"}]},
        {"role": "tool", "tool_call_id": "1", "content": "{}"},
        {"role": "assistant", "content": "Kal shaam 5 se 7 ka slot hai. Book kar doon?"},
    ]
    call.interrupted("Kal shaam 5 se 7")
    assert call.messages[-1]["content"] == "Kal shaam 5 se 7 … [the customer interrupted you here]"
    assert call.messages[1]["tool_calls"] and call.messages[2]["role"] == "tool"  # tool call + result kept as a pair
    assert "Book kar doon" not in str(call.messages)
