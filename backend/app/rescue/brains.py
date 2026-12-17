"""Who does the thinking in a rescue call.

LLMBrain       a real model through OpenRouter, using tool calling.
KeywordBrain   NO language model: keyword rules and fixed sentences. Free, instant, and brittle.
               It runs the demo when there is no key, and it is the baseline the LLM must beat:
               if the LLM can't beat keyword matching on the scorecard, it isn't earning its cost.

Both return the same thing (an LLMResult that is either text or tool calls), so the loop in
agent.py cannot tell them apart.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from datetime import timedelta
from typing import Any

from app.core.llm import LLMClient, LLMResult, ToolCall
from app.rescue.agent import OnText, RescueCall
from app.rescue.toolbox import TOOL_SPECS


class LLMBrain:
    simulated = False

    def __init__(self, llm: LLMClient, model: str | None = None):
        self.llm = llm
        self.name = model or llm.settings.rescue_model
        # Thinking first = silence on the phone. "off" asks the model to answer straight away.
        self.reasoning = {"enabled": False} if llm.settings.rescue_reasoning == "off" else None

    async def warm(self) -> None:
        await self.llm.warm()

    async def think(self, call: RescueCall, on_text: OnText | None = None) -> LLMResult:
        messages = [{"role": "system", "content": call.system_prompt()}, *call.messages]
        kw: dict[str, Any] = {"model": self.name, "tools": TOOL_SPECS, "temperature": 0.2, "max_tokens": 300}
        if on_text is not None:  # live call: stream, so the voice can start on the first sentence
            on_tool = getattr(call, "on_tool", None)  # set by RescueCall.turn on live calls
            return await self.llm.chat_stream(messages, on_text, reasoning=self.reasoning, on_tool=on_tool, **kw)
        return await self.llm.chat(messages, reasoning=self.reasoning, **kw)


# ---------------------------------------------------------------------------------------------
# The keyword baseline
# ---------------------------------------------------------------------------------------------

YES = [
    "haan",
    "han",
    "ha",
    "ji",
    "yes",
    "yeah",
    "yep",
    "speaking",
    "sure",
    "ok",
    "okay",
    "theek",
    "thik",
    "done",
    "हाँ",
    "हां",
    "जी",
    "ठीक",
]
WRONG_PERSON = ["wrong number", "galat number", "गलत नंबर", "not the right person", "koi nahi rehta"]
DISPUTE = [
    "never ordered",
    "didn't order",
    "did not order",
    "order kiya hi nahi",
    "order nahi kiya",
    "fraud",
    "scam",
    "complaint",
    "manager",
    "ऑर्डर नहीं किया",
    "शिकायत",
]
REFUSE = ["don't want", "do not want", "nahi chahiye", "cancel", "नहीं चाहिए", "ordered it by mistake"]
FAR = ["next week", "agle hafte", "अगले हफ्ते", "das din", "दस दिन", "month", "mahine", "महीने"]
FAR_RE = re.compile(r"\d+\s*(din|days|दिन)")
ADDRESS = ["house", "flat", "makaan", "makan", "gali", "street", "road", "sector", "मकान", "गली", "फ्लैट"]
LANDMARK = ["near", "opposite", "behind", "paas", "samne", "saamne", "peeche", "पास", "सामने", "पीछे", "landmark"]
NOTE = ["guard", "gate", "watchman", "neighbour", "padosi", "reception", "गार्ड", "गेट", "पड़ोसी"]
# Chrome's en-IN speech recognition often writes Hinglish words as English ones: "kal" → "call",
# "parso" → "Paso". The baseline can only cope by listing the mishearings it has seen.
DAYS = {
    "kal": 1,
    "call": 1,
    "cal": 1,
    "tomorrow": 1,
    "कल": 1,
    "parson": 2,
    "parso": 2,
    "paso": 2,
    "parsons": 2,
    "day after": 2,
    "परसों": 2,
}
HOURS = {
    "subah": 10,
    "morning": 10,
    "सुबह": 10,
    "dopahar": 14,
    "afternoon": 14,
    "दोपहर": 14,
    "shaam": 17,
    "sham": 17,
    "evening": 17,
    "शाम": 17,
}

DEVANAGARI = re.compile(r"[ऀ-ॿ]")


def _positions(text: str, word: str) -> list[int]:
    """Where `word` occurs as a whole word. Devanagari: plain substring, because Python's \\b
    treats vowel signs (ा ि ी) as word breaks and would cut Hindi words in half."""
    if DEVANAGARI.search(word):
        return [m.start() for m in re.finditer(re.escape(word), text)]
    return [m.start() for m in re.finditer(rf"\b{re.escape(word)}\b", text)]


def has(text: str, words: list[str]) -> bool:
    return any(_positions(text, w) for w in words)


def last_of(text: str, table: dict[str, int]) -> int | None:
    """The value of the LAST matching word: in "kal office hoon, parson bhejo" the answer is parson."""
    hits = [(p, v) for w, v in table.items() for p in _positions(text, w)]
    return max(hits)[1] if hits else None


def clauses(text: str) -> list[str]:
    return [c.strip() for c in re.split(r"[।.!?]+", text) if c.strip()]


T = {  # fixed sentences per language: the baseline cannot compose new ones
    "greet": {
        "hinglish": "Namaste, main {brand} se bol raha hoon. Kya meri baat {name} ji se ho rahi hai?",
        "hi": "नमस्ते, मैं {brand} से बोल रहा हूँ। क्या मेरी बात {name} जी से हो रही है?",
        "en": "Hello, this is {brand}. Am I speaking with {name}?",
    },
    "explain": {
        "hinglish": "Aaj aapka parcel deliver nahi ho paya, kyunki {why}. Kab bhejein, kal ya parson? Subah, dopahar "
        "ya shaam?",
        "hi": "आज आपका पार्सल डिलीवर नहीं हो पाया, क्योंकि {why}। कब भेजें, कल या परसों? सुबह, दोपहर या शाम?",
        "en": "We couldn't deliver your parcel today because {why}. When should we come, tomorrow or the day after? "
        "Morning, afternoon or evening?",
    },
    "offer": {
        "hinglish": "{day} {start} se {end} baje ka slot available hai. Book kar doon?",
        "hi": "{day} {start} से {end} बजे का स्लॉट उपलब्ध है। बुक कर दूँ?",
        "en": "There's a slot on {day} from {start} to {end}. Shall I book it?",
    },
    "full": {
        "hinglish": "Woh slot full hai. {day} ko yeh slots hain: {options}. Kaunsa chalega?",
        "hi": "वह स्लॉट भरा हुआ है। {day} को ये स्लॉट हैं: {options}। कौन सा चलेगा?",
        "en": "That slot is full. On {day} we have: {options}. Which one works?",
    },
    "ask_day": {
        "hinglish": "Theek hai. Kal bhejein ya parson?",
        "hi": "ठीक है। कल भेजें या परसों?",
        "en": "Okay. Tomorrow or the day after?",
    },
    "address_saved": {
        "hinglish": "Naya address aur landmark save kar diya. Kab bhejein, kal ya parson?",
        "hi": "नया पता और लैंडमार्क सेव कर दिया। कब भेजें, कल या परसों?",
        "en": "I've saved the new address and landmark. When should we deliver, tomorrow or the day after?",
    },
    "booked": {
        "hinglish": "Done, {day} {start} se {end} confirm ho gaya.{note} Shukriya!",
        "hi": "हो गया, {day} {start} से {end} बजे कन्फर्म है।{note} धन्यवाद!",
        "en": "Done, it's booked for {day}, {start} to {end}.{note} Thank you!",
    },
    "note_sent": {
        "hinglish": " Driver ko note bhej diya hai.",
        "hi": " ड्राइवर को नोट भेज दिया है।",
        "en": " I've passed your note to the driver.",
    },
    "refused": {
        "hinglish": "Theek hai, maine order cancel karne ke liye note kar liya hai. Shukriya!",
        "hi": "ठीक है, मैंने ऑर्डर वापस करने के लिए नोट कर लिया है। धन्यवाद!",
        "en": "Understood, I've recorded that you don't want the order. Thank you!",
    },
    "escalated": {
        "hinglish": "Main samajh raha hoon. Hamari team ka koi aapko jaldi call karega. Shukriya!",
        "hi": "मैं समझ रहा हूँ। हमारी टीम से कोई आपको जल्दी कॉल करेगा। धन्यवाद!",
        "en": "I understand. Someone from our team will call you back shortly. Thank you!",
    },
    "wrong_person": {
        "hinglish": "Maaf kijiye, galti se call ho gaya. Aapka din shubh ho.",
        "hi": "माफ़ कीजिए, गलती से कॉल हो गया। आपका दिन शुभ हो।",
        "en": "Sorry, I must have the wrong number. Have a good day.",
    },
    "clarify": {
        "hinglish": "Maaf kijiye, samajh nahi aaya. Kal ya parson, subah, dopahar ya shaam?",
        "hi": "माफ़ कीजिए, समझ नहीं आया। कल या परसों, सुबह, दोपहर या शाम?",
        "en": "Sorry, I didn't catch that. Tomorrow or the day after, and morning, afternoon or evening?",
    },
}
WHY = {
    "customer_unavailable": {"hinglish": "ghar par koi nahi mila", "hi": "घर पर कोई नहीं मिला", "en": "nobody was home"},
    "address_unclear": {
        "hinglish": "driver ko address nahi mila",
        "hi": "ड्राइवर को पता नहीं मिला",
        "en": "the driver couldn't find the address",
    },
    "cod_refused": {
        "hinglish": "COD payment nahi ho paya",
        "hi": "कैश ऑन डिलीवरी का भुगतान नहीं हो पाया",
        "en": "the cash-on-delivery payment didn't happen",
    },
    "phone_unreachable": {
        "hinglish": "aapka phone nahi lag raha tha",
        "hi": "आपका फ़ोन नहीं लग रहा था",
        "en": "we couldn't reach your phone",
    },
}
DAY_WORD = {
    1: {"hinglish": "Kal", "hi": "कल", "en": "tomorrow"},
    2: {"hinglish": "Parson", "hi": "परसों", "en": "the day after tomorrow"},
    3: {"hinglish": "Teen din baad", "hi": "तीन दिन बाद", "en": "in three days"},
}


def _hr(h: int) -> str:
    return str(h if h <= 12 else h - 12)


class KeywordBrain:
    """Decides one step at a time by looking at the stage, the customer's words and the tool
    results so far in this turn. Every branch ends in either one tool call or one fixed sentence."""

    name = "keyword baseline (no LLM)"
    simulated = True

    async def think(self, call: RescueCall, on_text: OnText | None = None) -> LLMResult:
        """on_text is ignored: rules answer in ~1 ms, so the agent speaks the whole reply at once."""
        start = time.perf_counter()
        content, tool = self._decide(call)
        latency = (time.perf_counter() - start) * 1000
        if tool:
            tc = ToolCall(id=f"kw_{uuid.uuid4().hex[:8]}", name=tool[0], arguments=tool[1])
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.name, "arguments": json.dumps(tc.arguments, ensure_ascii=False)},
                    }
                ],
            }
            return LLMResult("", [tc], self.name, 0, 0, 0.0, latency, message)
        return LLMResult(content, [], self.name, 0, 0, 0.0, latency, {"role": "assistant", "content": content})

    # One step. Returns (sentence, None) to speak, or ("", (tool, args)) to act.
    def _decide(self, call: RescueCall) -> tuple[str, tuple[str, dict[str, Any]] | None]:
        lang = call.shipment["language"] if call.shipment["language"] in T["greet"] else "en"
        s = call.scratch
        text = (call.last_customer_text or "").lower()
        did = {e.name: e for e in call.turn_events}  # tools already run in THIS turn (last one wins)
        ok = {n for n, e in did.items() if e.result.get("ok")}
        say = lambda key, **kw: (T[key][lang].format(brand="Earshot Delivery", **kw), None)  # noqa: E731
        act = lambda name, **args: ("", (name, args))  # noqa: E731
        # Did we already ask for THIS stage in this turn? (Checking "any set_stage" was a bug: "haan, kal shaam"
        # verifies AND asks for a slot in one sentence, so set_stage(EXPLAIN) blocked set_stage(CONFIRM).)
        tried_stage = lambda st: any(  # noqa: E731
            e.name == "set_stage" and e.args.get("stage") == st for e in call.turn_events
        )

        # After escalating, the only thing left is to say goodbye.
        if "escalate" in ok:
            return say("wrong_person" if s.get("escalated_for") == "wrong_person" else "escalated")
        if call.last_customer_text is None:
            return say("greet", name=call.shipment["customer_name"].split()[0])

        if call.stage == "VERIFY":
            if has(text, WRONG_PERSON):
                s["escalated_for"] = "wrong_person"
                return act(
                    "escalate",
                    reason="wrong_person",
                    summary="Someone else answered and said this is a "
                    "wrong number. No order details were shared. Check the customer's phone number.",
                )
            if has(text, YES):
                return act("set_stage", stage="EXPLAIN")
            return say("greet", name=call.shipment["customer_name"].split()[0])

        # From here on, the customer is verified.
        if has(text, DISPUTE):
            s["escalated_for"] = "dispute"
            return act(
                "escalate",
                reason="dispute",
                summary=f'Customer disputes the order: "{text[:200]}". Needs a support call before any redelivery.',
            )
        if has(text, FAR) or FAR_RE.search(text):
            s["escalated_for"] = "out_of_window"
            return act(
                "escalate",
                reason="out_of_window",
                summary=f"Customer wants delivery later than the 3-day "
                f'window: "{text[:200]}". Hold the parcel or arrange a later date.',
            )
        if has(text, REFUSE) and "mark_refused" not in did:
            return act("mark_refused", reason=text[:200])
        if "mark_refused" in ok:
            return act("set_stage", stage="CLOSE") if call.stage != "CLOSE" else say("refused")

        # A new address in the customer's words? Save it once.
        if has(text, ADDRESS) and "update_address" not in did:
            parts = clauses(call.last_customer_text or "")
            landmark = next((c for c in parts if has(c.lower(), LANDMARK)), "")
            address = ", ".join(c for c in parts if c != landmark)
            return act("update_address", address=address, landmark=landmark)
        if has(text, NOTE) and not has(text, ADDRESS):
            s["note"] = next((c for c in clauses(call.last_customer_text or "") if has(c.lower(), NOTE)), text)

        # The customer said yes to an offered slot: book, pass the note, close.
        offer = s.get("offer")
        # A yes counts only for an offer made in an EARLIER turn: in "haan, kal shaam bhejo" the haan answers
        # "is this Rahul?", not "shall I book 5-7?" (which hasn't been asked yet).
        offered_before = offer is not None and s.get("offer_turn", call.turns) < call.turns
        # UPDATE too: a successful booking moves the stage there by itself (toolbox._advance_after).
        if call.stage in ("CONFIRM", "UPDATE") and offered_before and has(text, YES):
            if "reschedule" not in did:
                return act("reschedule", slot_id=offer["id"])
            if "reschedule" in ok:
                if s.get("note") and "notify_driver" not in did:
                    return act("notify_driver", message=s["note"])
                if call.stage != "CLOSE" and not tried_stage("CLOSE"):
                    return act("set_stage", stage="CLOSE")
            # booking failed (e.g. the slot filled up meanwhile): fall through and offer again

        want = s.setdefault("want", {})
        if "reschedule" in ok:  # booked this turn: confirm it out loud
            slot = offer or {}
            note = T["note_sent"][lang] if "notify_driver" in ok else ""
            return say(
                "booked",
                day=DAY_WORD[want.get("day", 1)][lang],
                start=_hr(slot.get("start_hr", 0)),
                end=_hr(slot.get("end_hr", 0)),
                note=note,
            )

        # A day and/or a time of day in the words?
        day, hour = last_of(text, DAYS), last_of(text, HOURS)
        if day is not None:
            want["day"] = day
        if hour is not None:
            want["hour"] = hour
        if day is not None or hour is not None:
            s["misses"] = 0  # understood something: only misses IN A ROW lead to a hand-over
            if "day" not in want:
                return say("ask_day")
            when = (call.today + timedelta(days=want["day"])).isoformat()
            if "get_slots" not in did:
                return act("get_slots", day=when)
            slots = did["get_slots"].result.get("slots", [])
            match = next((x for x in slots if x["start_hr"] == want.get("hour")), None)
            if match is None and "hour" not in want and slots:
                match = slots[0]
            if match is None:
                if call.stage != "RESOLVE" and not tried_stage("RESOLVE"):
                    return act("set_stage", stage="RESOLVE")
                options = ", ".join(f"{_hr(x['start_hr'])}-{_hr(x['end_hr'])}" for x in slots) or "-"
                return say("full", day=DAY_WORD[want["day"]][lang], options=options)
            s["offer"], s["offer_turn"] = match, call.turns
            if call.stage != "CONFIRM" and not tried_stage("CONFIRM"):
                return act("set_stage", stage="CONFIRM")
            return say("offer", day=DAY_WORD[want["day"]][lang], start=_hr(match["start_hr"]), end=_hr(match["end_hr"]))

        if "update_address" in ok:
            return say("address_saved")
        if call.stage == "EXPLAIN":
            return act("set_stage", stage="DIAGNOSE")
        if call.stage == "DIAGNOSE" and "set_stage" in ok:
            why = WHY.get(call.shipment["failure_reason"], WHY["customer_unavailable"])[lang]
            return say("explain", why=why)

        # Nothing understood. Three times in a row, a human takes over.
        s["misses"] = s.get("misses", 0) + 1
        if s["misses"] >= 3:
            s["escalated_for"] = "not_understood"
            return act(
                "escalate",
                reason="not_understood",
                summary=f'Agent could not understand the customer. Last words: "{text[:200]}".',
            )
        return say("clarify")
