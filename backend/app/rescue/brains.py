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
from datetime import date, timedelta
from typing import Any

from app.core.llm import LLMClient, LLMResult, ToolCall
from app.rescue.agent import OnText, RescueCall, first_name, voiced
from app.rescue.toolbox import specs_for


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
        assert call.case is not None
        tools = specs_for(call.case.tools)  # only this case's tools: a clinic call never sees reschedule
        kw: dict[str, Any] = {"model": self.name, "tools": tools, "temperature": 0.2, "max_tokens": 300}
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
TODAY = {"aaj": 0, "today": 0, "आज": 0}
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

LINK = ["link", "online", "upi", "gpay", "paytm", "phonepe", "card", "लिंक", "ऑनलाइन"]
CASH = ["cash", "nakad", "naqad", "paise de", "de dunga", "de doongi", "नकद", "कैश"]
NO = ["nahi", "nahin", "no", "can't", "cannot", "busy", "नहीं", "नही"]
CANCEL = ["cancel", "radd", "nahi aana", "nahi aaunga", "रद्द", "कैंसल"]
MEDICAL = [
    "dawai",
    "dawa",
    "medicine",
    "tablet",
    "dose",
    "dard",
    "pain",
    "bukhar",
    "fever",
    "दवा",
    "दवाई",
    "दर्द",
    "बुखार",
]
DOCTOR_HOURS = {10: (10, 12), 14: (12, 16), 17: (16, 18)}  # morning / afternoon / evening → the doctor's hours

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
        "hinglish": "Namaste, main {brand} se bol rahi hoon. Kya meri baat {name} ji se ho rahi hai?",
        "hi": "नमस्ते, मैं {brand} से बोल रही हूँ। क्या मेरी बात {name} जी से हो रही है?",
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
    "no_today": {  # "आज भेज दीजिए": today's van has gone; the slots start tomorrow
        "hinglish": "Aaj ki delivery ab nahi ho payegi. Kal bhejein ya parson?",
        "hi": "आज की डिलीवरी अब नहीं हो पाएगी। कल भेजें या परसों?",
        "en": "Today's delivery is no longer possible. Tomorrow or the day after?",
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
        "hinglish": "Main samajh rahi hoon. Hamari team ka koi aapko jaldi call karega. Shukriya!",
        "hi": "मैं समझ रही हूँ। हमारी टीम से कोई आपको जल्दी कॉल करेगा। धन्यवाद!",
        "en": "I understand. Someone from our team will call you back shortly. Thank you!",
    },
    "wrong_person": {
        "hinglish": "Maaf kijiye, galti se call ho gaya. Aapka din shubh ho.",
        "hi": "माफ़ कीजिए, गलती से कॉल हो गया। आपका दिन शुभ हो।",
        "en": "Sorry, I must have the wrong number. Have a good day.",
    },
    "cod_explain": {
        "hinglish": "Aapka {amount} rupaye ka COD order {when} aa raha hai. Aap cash denge, ya payment link bhej doon?",
        "hi": "आपका {amount} रुपये का कैश ऑन डिलीवरी ऑर्डर {when} आ रहा है। आप नकद देंगे, या पेमेंट लिंक भेज दूँ?",
        "en": "Your cash-on-delivery order of {amount} rupees arrives {when}. Cash, or shall I send a payment link?",
    },
    "cod_done": {
        "hinglish": "Theek hai, {amount} rupaye cash ready rakhiyega.{note} Shukriya!",
        "hi": "ठीक है, {amount} रुपये नकद तैयार रखिएगा।{note} धन्यवाद!",
        "en": "Great, please keep {amount} rupees ready in cash.{note} Thank you!",
    },
    "link_sent": {
        "hinglish": "Payment link aapke number par bhej diya hai.{note} Shukriya!",
        "hi": "पेमेंट लिंक आपके नंबर पर भेज दिया है।{note} धन्यवाद!",
        "en": "I've sent the payment link to your number.{note} Thank you!",
    },
    "address_explain": {
        "hinglish": "Driver ko aapka address nahi mila. Poora address bata dijiye: makaan number, gali, area aur koi "
        "landmark.",
        "hi": "ड्राइवर को आपका पता नहीं मिला। पूरा पता बता दीजिए: मकान नंबर, गली, इलाका और कोई लैंडमार्क।",
        "en": "The driver couldn't find your address. Please tell me the full address: house number, street, area "
        "and a landmark.",
    },
    "apt_explain": {
        "hinglish": "Aapka {doctor} ke saath {when} appointment hai. Kya aap aa payenge?",
        "hi": "आपका {doctor} के साथ {when} अपॉइंटमेंट है। क्या आप आ पाएँगे?",
        "en": "You have an appointment with {doctor} {when}. Will you be able to come?",
    },
    "apt_confirmed": {
        "hinglish": "Badhiya, aapka appointment confirm hai. Shukriya!",
        "hi": "बढ़िया, आपका अपॉइंटमेंट कन्फर्म है। धन्यवाद!",
        "en": "Great, your appointment is confirmed. Thank you!",
    },
    "apt_ask_day": {
        "hinglish": "Koi baat nahi. Kal ya parson, kab aa payenge? Subah ya shaam?",
        "hi": "कोई बात नहीं। कल या परसों, कब आ पाएँगे? सुबह या शाम?",
        "en": "No problem. Tomorrow or the day after? Morning or evening?",
    },
    "apt_offer": {
        "hinglish": "{doctor} ke saath {day} {hour} baje ka time khaali hai. Kar doon?",
        "hi": "{doctor} के साथ {day} {hour} बजे का समय खाली है। कर दूँ?",
        "en": "{doctor} is free {day} at {hour}. Shall I move it?",
    },
    "apt_full": {
        "hinglish": "{day} ko yeh time khaali hain: {options}. Kaunsa chalega?",
        "hi": "{day} को ये समय खाली हैं: {options}। कौन सा चलेगा?",
        "en": "{day} these times are free: {options}. Which one works?",
    },
    "apt_moved": {
        "hinglish": "Ho gaya, appointment {day} {hour} baje kar diya. Shukriya!",
        "hi": "हो गया, अपॉइंटमेंट {day} {hour} बजे कर दिया। धन्यवाद!",
        "en": "Done, your appointment is now {day} at {hour}. Thank you!",
    },
    "apt_cancelled": {
        "hinglish": "Theek hai, appointment cancel kar diya. Shukriya!",
        "hi": "ठीक है, अपॉइंटमेंट रद्द कर दिया। धन्यवाद!",
        "en": "Okay, I've cancelled the appointment. Thank you!",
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


# The freight follow-up's keywords (English: the call is US English) and fixed sentences.
F_ANGRY = ["ridiculous", "angry", "stop calling", "lawyer", "sue", "fed up", "bullshit", "harassment", "supervisor",
           "manager", "scam", "unacceptable"]  # fmt: skip
F_WRONG = ["wrong person", "wrong number", "not the right person", "doesn't work here", "does not work here",
           "no longer works", "don't handle", "do not handle", "not my load", "who is this for"]  # fmt: skip
F_SEND = ["send it", "send you", "send the pod", "email it", "email you", "i'll send", "i will send", "will send",
          "send that", "fax it", "upload it"]  # fmt: skip
F_CALLBACK = ["call me back", "call back", "callback", "busy", "in a meeting", "driving", "not a good time", "bad time",
              "call me later", "call later"]  # fmt: skip
F_DISPUTE = ["dispute", "disagree", "not fine", "no way", "not accept", "won't accept", "can't accept",
             "cannot accept", "not right", "wrong amount", "we were there", "more than", "full amount",
             "not okay", "not ok"]  # fmt: skip
F_YES = ["yes", "yeah", "yep", "sure", "fine", "ok", "okay", "works", "agree", "accept", "deal", "sounds good",
         "go ahead", "correct", "that's right"]  # fmt: skip
# "Yeah, this is Chris" is NOT agreeing to $300: greetings, identity lines and hedges never count as a yes on
# their own. They only count when the same sentence also names an amount or uses a clear agreement word.
F_NOT_A_YES = ["this is", "speaking", "who is", "who's", "hello", "hey there", "maybe", "let me check", "i'll check",
               "not sure", "don't know", "dont know", "think about", "need to check", "ask my", "hold on"]  # fmt: skip
F_STRONG_YES = ["fine", "works", "agree", "accept", "deal", "sounds good", "go ahead", "confirm", "that's right",
                "correct"]  # fmt: skip
F_WHEN = ["tonight", "today", "tomorrow", "this afternoon", "this evening", "end of day", "in an hour", "next week",
          "monday", "tuesday", "wednesday", "thursday", "friday", "later"]  # fmt: skip
MONEY = re.compile(r"\$?\b(\d[\d,]*(?:\.\d+)?)\b")
F = {
    "ask": "Sorry, I didn't quite get that. {question}",
    "DETENTION_ACCEPTED": "Great, so that's ${amount:g} for the detention on load {load}. Thanks, {first}, have a "
    "good day!",
    "DETENTION_DISPUTED": "Understood, I've noted that you dispute it. Our billing team will review and follow up. "
    "Thanks!",
    "POD_WILL_SEND": "Perfect, I've noted you'll send the proof of delivery {by}. Thanks, {first}!",
    "CALLBACK": "No problem, we'll call you back {when}. Thanks!",
    "WRONG_CONTACT": "Sorry about that, I'll update our records. Have a good day!",
    "ESCALATE": "I understand. Someone from our team will follow up with you shortly. Thank you!",
    "thanks": "Thanks, {first}. Have a good day!",
    "escalated": "I understand. Someone from our team will follow up with you shortly. Thank you!",
}


def freight_question(job: dict[str, Any], facts: dict[str, Any]) -> str:
    """The ask as one question the carrier can answer with a yes, a promise, or a "call me later"."""
    load, allowed = job.get("load_id", "this load"), job.get("allowed", [])
    if "DETENTION_ACCEPTED" in allowed and isinstance(facts.get("allowed"), int | float):
        return f"Would ${facts['allowed']:g} work for the detention on load {load}?"
    if "POD_WILL_SEND" in allowed:
        return f"Could you send us the proof of delivery for load {load}, and by when?"
    return f"Could you help us with load {load}?"


def sentence(said: str, words: list[str]) -> str:
    """The customer's own sentence that holds the keyword: the quote, word for word."""
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", said.strip()) if p.strip()]
    return next((p for p in parts if has(p.lower(), words)), said.strip())


def last_word(text: str, words: list[str]) -> str | None:
    hits = [(p, w) for w in words for p in _positions(text, w)]
    return max(hits)[1] if hits else None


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
        if call.case is not None and call.case.kind == "chat":  # rules can't chat: say so, in the case's voice
            return ("मुझसे खुलकर बात करने के लिए ऊपर कोई AI मॉडल चुनिए। ये फ्री रूल्स सिर्फ़ तय वाक्य जानते हैं।", None)
        if call.case is not None and call.case.kind == "freight":
            return self._freight(call)
        lang = call.shipment["language"] if call.shipment["language"] in T["greet"] else "en"
        # Hinglish is SPOKEN in Devanagari, as in the LLM prompt (agent.py): Maya 2 reads Hindi in English letters
        # flat and accented ("Maaf kijiye, samajh nahi aaya" sounded wrong on a live call, 2026-12-18).
        lang = "hi" if lang == "hinglish" else lang
        s = call.scratch
        text = (call.last_customer_text or "").lower()
        did = {e.name: e for e in call.turn_events}  # tools already run in THIS turn (last one wins)
        ok = {n for n, e in did.items() if e.result.get("ok")}
        assert call.case is not None
        case = call.case
        brand = case.brand["hi" if lang == "hi" else "en"]
        say = lambda key, **kw: (voiced(T[key][lang].format(brand=brand, **kw), call.voice), None)  # noqa: E731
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
            return say("greet", name=first_name(call.shipment["customer_name"], lang))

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
            return say("greet", name=first_name(call.shipment["customer_name"], lang))

        # From here on, the customer is verified.
        if case.id == "clinic_reminder":
            return self._clinic(call, text, lang, did, ok, say, act)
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

        if case.id == "cod_confirm":
            settled = next((t for t in ("confirm_cod", "send_payment_link") if t in ok), None)
            if settled:
                if call.stage != "CLOSE" and not tried_stage("CLOSE"):
                    return act("set_stage", stage="CLOSE")
                amount = call.shipment["cod_amount"]
                return say("cod_done" if settled == "confirm_cod" else "link_sent", amount=amount, note="")
            asked = s.get("cod_asked") is not None and s["cod_asked"] < call.turns
            if asked and has(text, LINK) and "send_payment_link" not in did:
                return act("send_payment_link")
            if asked and (has(text, CASH) or has(text, YES)) and "confirm_cod" not in did:
                return act("confirm_cod", amount=call.shipment["cod_amount"])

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
        if day is None and last_of(text, TODAY) is not None:  # "आज" alone: not a miss, offer the real days
            s["misses"] = 0
            return say("no_today")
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
            if case.id == "cod_confirm":
                s["cod_asked"] = call.turns
                return say("cod_explain", amount=call.shipment["cod_amount"], when=self._when(call, lang))
            if case.id == "address_fix":
                return say("address_explain")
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

    # ---- the freight follow-up (a Continuity job): US English, one confirmation, then goodbye --------------

    def _freight(self, call: RescueCall) -> tuple[str, tuple[str, dict[str, Any]] | None]:
        """One step of a freight call. The order matters: anger first, then "wrong person", then a promise to send,
        a callback, a dispute, and only then a yes (so "$300 is NOT fine" is a dispute, not a yes)."""
        job, s = call.job or {}, call.scratch
        allowed, facts = job.get("allowed", []), job.get("facts") or {}
        said = call.last_customer_text or ""
        text = said.lower()
        did = {e.name: e for e in call.turn_events}
        ok = {n for n, e in did.items() if e.result.get("ok")}
        act = lambda name, **args: ("", (name, args))  # noqa: E731
        first = first_name(call.shipment["customer_name"], "en")

        if "escalate" in ok:
            return (F["escalated"], None)
        done = next((t for t in ("record_confirmation", "schedule_callback") if t in ok), None)
        if done:  # recorded: close the call, then say the goodbye that fits what was recorded
            if call.stage != "CLOSE" and not any(e.name == "set_stage" for e in call.turn_events):
                return act("set_stage", stage="CLOSE")
            c = did[done].result.get("confirmation") or {}
            v = c.get("value") or {}
            line = F.get(c.get("type", ""), F["thanks"])
            return (line.format(first=first, amount=v.get("amount", ""), by=v.get("by", "soon"),
                                when=v.get("when", "later"), load=job.get("load_id", "")), None)  # fmt: skip
        if not said:
            return (str(job.get("opening", "")), None)

        tried = set(did)  # a tool that failed this turn is not tried again: ask instead
        if has(text, F_ANGRY) and "escalate" not in tried:
            return act("escalate", reason="angry", summary=f'The carrier got upset: "{said[:200]}"')
        if has(text, F_WRONG) and "record_confirmation" not in tried:
            return act("record_confirmation", type="WRONG_CONTACT", value={}, quote=sentence(said, F_WRONG))
        if "POD_WILL_SEND" in allowed and has(text, F_SEND) and "record_confirmation" not in tried:
            by = last_word(text, F_WHEN) or "soon"
            return act("record_confirmation", type="POD_WILL_SEND", value={"by": by}, quote=sentence(said, F_SEND))
        if has(text, F_CALLBACK) and "schedule_callback" not in tried:
            when = last_word(text, F_WHEN) or "later"
            return act("schedule_callback", when=when, quote=sentence(said, F_CALLBACK))
        if "DETENTION_DISPUTED" in allowed and has(text, F_DISPUTE) and "record_confirmation" not in tried:
            value = {"reason": sentence(said, F_DISPUTE)}
            if has(text, ["proof", "logs", "eld", "timestamps", "paperwork"]):
                value["will_send_proof"] = True
            return act("record_confirmation", type="DETENTION_DISPUTED", value=value, quote=sentence(said, F_DISPUTE))
        clear_yes = has(text, F_YES) and (
            not has(text, F_NOT_A_YES) or has(text, F_STRONG_YES) or bool(MONEY.search(said)))
        if "DETENTION_ACCEPTED" in allowed and clear_yes and "record_confirmation" not in tried:
            amounts = [float(n.replace(",", "")) for n in MONEY.findall(said)]
            value = {"amount": amounts[-1]} if amounts else {}  # no number: the amount we proposed (toolbox fills it)
            return act("record_confirmation", type="DETENTION_ACCEPTED", value=value, quote=sentence(said, F_YES))

        s["misses"] = s.get("misses", 0) + 1
        if s["misses"] >= 3 and "escalate" not in tried:
            return act("escalate", reason="not_understood", summary=f'Could not understand the carrier: "{said[:200]}"')
        return (F["ask"].format(question=freight_question(job, facts)), None)

    @staticmethod
    def _when(call: RescueCall, lang: str) -> str:
        """The booked delivery, as said aloud: "kal 2 se 4 baje"."""
        slot = call.dms.conn.execute(
            "SELECT day, start_hr, end_hr FROM slots WHERE id = ?", (call.shipment["slot_id"],)
        ).fetchone()
        if slot is None:
            return ""
        offset = (date.fromisoformat(slot["day"]) - call.today).days
        word = DAY_WORD.get(offset, DAY_WORD[1])[lang]
        span = f"{_hr(slot['start_hr'])}-{_hr(slot['end_hr'])}"
        return {"en": f"{word}, {span}", "hi": f"{word} {span} बजे"}.get(lang, f"{word} {span} baje")

    def _clinic(self, call, text, lang, did, ok, say, act):  # noqa: ANN001, ANN205 - the same helpers as _decide
        """The clinic reminder, verified: remind → confirm / move to a free hour / cancel. Medical: a human."""
        s, a = call.scratch, call.shipment
        tried_close = any(e.name == "set_stage" and e.args.get("stage") == "CLOSE" for e in call.turn_events)
        done = next((t for t in ("confirm_appointment", "move_appointment", "cancel_appointment") if t in ok), None)
        if done:
            if call.stage != "CLOSE" and not tried_close:
                return act("set_stage", stage="CLOSE")
            if done == "move_appointment":
                offer = s["apt_offer"]
                return say("apt_moved", day=offer["day_word"], hour=_hr(offer["hour"]))
            return say("apt_confirmed" if done == "confirm_appointment" else "apt_cancelled")
        if has(text, MEDICAL):
            s["escalated_for"] = "medical"
            return act(
                "escalate",
                reason="medical",
                summary=f'Patient asked a medical question: "{text[:200]}". A doctor or nurse should call back.',
            )
        asked = s.get("apt_asked") is not None and s["apt_asked"] < call.turns
        if not asked:  # the turn they confirmed who they are: remind them now
            if call.stage == "EXPLAIN":
                return act("set_stage", stage="DIAGNOSE")
            s["apt_asked"] = call.turns
            when = date.fromisoformat(a["day"])
            day = DAY_WORD.get((when - call.today).days, DAY_WORD[1])[lang]
            at = {"en": f"{day} at {_hr(a['hour'])}", "hi": f"{day} {_hr(a['hour'])} बजे"}
            return say("apt_explain", doctor=a["doctor"], when=at.get(lang, f"{day} {_hr(a['hour'])} baje"))
        if has(text, CANCEL) and "cancel_appointment" not in did:
            return act("cancel_appointment", reason=text[:200])
        offer = s.get("apt_offer")
        if offer and offer["turn"] < call.turns and has(text, YES) and not has(text, NO):
            return act("move_appointment", slot_id=offer["id"])
        day, hour = last_of(text, DAYS), last_of(text, HOURS)
        if day is not None or (hour is not None and s.get("apt_day")):
            s["apt_day"] = day or s["apt_day"]
            free = call.dms.get_doctor_slots(a["doctor"], (call.today + timedelta(days=s["apt_day"])).isoformat())
            low, high = DOCTOR_HOURS.get(hour or 10, (10, 18)) if hour else (10, 18)
            match = next((x for x in free["slots"] if low <= x["hour"] <= high), None)
            day_word = DAY_WORD[s["apt_day"]][lang]
            if match is None:
                options = ", ".join(_hr(x["hour"]) for x in free["slots"]) or "-"
                return say("apt_full", day=day_word, options=options)
            s["apt_offer"] = {**match, "turn": call.turns, "day_word": day_word}
            return say("apt_offer", doctor=a["doctor"], day=day_word, hour=_hr(match["hour"]))
        if has(text, NO):
            return say("apt_ask_day")
        if has(text, YES) and "confirm_appointment" not in did:
            return act("confirm_appointment")
        s["misses"] = s.get("misses", 0) + 1
        if s["misses"] >= 3:
            s["escalated_for"] = "not_understood"
            return act(
                "escalate", reason="not_understood", summary=f'Could not understand the patient: "{text[:200]}".'
            )
        return say("clarify")
