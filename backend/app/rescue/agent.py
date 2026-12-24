"""One rescue call: the "supervisor" loop around whichever brain does the thinking.

Every customer utterance becomes one TURN:

    customer says something
        │
        ▼
    ┌─► brain.think(call) ──► wants tools? ──yes──► toolbox.run(...) each ──┐
    │                              │                                         │
    │                              no                                        │
    │                              ▼                                         │
    │                       say the text, turn ends                          │
    └────────────────── results go back into messages ◄──────────────────────┘
                         (at most MAX_STEPS rounds, then hand over to a human)

The brain is swappable (a real LLM, or the free keyword baseline in brains.py). The loop,
the tools and the rules stay the same, so the eval compares brains fairly.

A freight call (case freight_followup) runs the same loop with a different record:

    record   = the Continuity job (app/handoff/store.py), not a DMS row; no DMS reads at all
    greeting = job["opening"], said by code, word for word (it carries the AI disclosure)
    prompt   = FREIGHT_PROMPT (US English, only the job's facts, never above facts.allowed)
    tools    = record_confirmation / schedule_callback / escalate (toolbox.py checks every quote)
    reports  = each confirmation, and "ended" once, go back to Continuity (app/handoff/events.py)
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Protocol

from app.core.llm import LLMResult
from app.dms.tools import DMS
from app.handoff.events import CallLink, transcript
from app.handoff.store import JOBS
from app.rescue.cases import TALK, Case, case_for
from app.rescue.toolbox import WRITE_TOOLS, Toolbox, ToolEvent

MAX_STEPS = 6  # think→tools rounds per turn; a loop that long means the model is stuck
MAX_TURNS = 12  # customer turns per call before a human takes over
OPENING = "[call connected: the customer picked up and said 'Hello?']"
# The greeting is always the same, so code says it: no model round trip (0.5-1.6 s measured), the same wording on
# every call (the agent is a woman: "बोल रही हूँ"), and Devanagari, which Maya 2 reads best. {brand}: the case's.
GREETING = {
    "en": "Hello, this is {brand} calling. Am I speaking with {first}?",
    "hi": "नमस्ते, मैं {brand} से बोल रही हूँ। क्या मेरी बात {first} जी से हो रही है?",
}
# The voice the caller picks: Maya 2's two "natural conversational" Hindi + English speakers. The written text follows
# it: a male voice saying "बोल रही हूँ" sounds wrong at once. Prompts and fixed lines are written feminine, then
# MASCULINE swaps the forms (and the free talk persona's name) for a male voice: one table, tested.
SPEAKERS = {
    "female": "Nivedita",
    "male": "Abhay",
    "us_female": "af_heart",
    "us_male": "am_michael",
    "us_female_2": "af_bella",
    "us_male_2": "am_fenrir",
    "uk_female": "bf_emma",
    "uk_male": "bm_george",
}
# English voices (Kokoro-82M, speech/tts.py KOKORO_VOICES): the whole call switches to English, with a persona
# named after the voice. UK voices speak the same English text in a British accent.
ENGLISH_VOICES = {"us_female", "us_male", "us_female_2", "us_male_2", "uk_female", "uk_male"}
MALE_VOICES = {"male", "us_male", "us_male_2", "uk_male"}
PERSONA = {"us_female": "Ava", "us_male": "Michael", "us_female_2": "Bella", "us_male_2": "Ryan",
           "uk_female": "Emma", "uk_male": "George"}
MASCULINE = [
    (
        "Meera (मीरा), a relaxed, warm woman in her late twenties",
        "Kabir (कबीर), a relaxed, warm man in his late twenties",
    ),
    ("You are a woman: feminine forms", "You are a man: masculine forms"),
    ("You are a woman: use feminine forms", "You are a man: use masculine forms"),
    ("Meera", "Kabir"),
    ("मीरा", "कबीर"),
    ("बोल रही हूँ", "बोल रहा हूँ"),
    ("समझ रही हूँ", "समझ रहा हूँ"),
    ("सोच रही थी", "सोच रहा था"),
    ("समझ गई", "समझ गया"),
    ("समझ नहीं पाई", "समझ नहीं पाया"),
    ("कर देती हूँ", "कर देता हूँ"),
    ("बता देती हूँ", "बता देता हूँ"),
    ("देखती हूँ", "देखता हूँ"),
    ("bol rahi", "bol raha"),
    ("samajh rahi", "samajh raha"),
]


US_MASCULINE = [("Ava", "Michael"), ("a relaxed, warm woman", "a relaxed, warm man")]


def voiced(text: str, voice: str) -> str:
    """The text as a speaker of this voice says it: masculine forms for a male voice, and an English voice's
    persona name ("Ava" in the written prompts) becomes the name that fits the voice (Bella, Emma, ...)."""
    if voice in MALE_VOICES:
        for fem, masc in US_MASCULINE if voice in ENGLISH_VOICES else MASCULINE:
            text = text.replace(fem, masc)
    if voice in ENGLISH_VOICES:
        text = text.replace(US_MASCULINE[0][1] if voice in MALE_VOICES else "Ava", PERSONA[voice])
    return text


# The customer's first name as the voice should read it. A Roman "Rahul" inside a Hindi sentence made the voice
# stumble on the name (live call, 2026-12-18): Hindi lines get the Devanagari spelling. The demo records' names only
# (dms/store.py); an unknown name stays as written.
NAME_HI = {"Rahul": "राहुल", "Sunita": "सुनीता", "Arjun": "अर्जुन"}


def first_name(full: str, lang: str) -> str:
    first = full.split()[0]
    return NAME_HI.get(first, first) if lang == "hi" else first


# Free talk (cases.py, kind "chat"): a relaxed friend, not an agent. Its own greeting, prompt and "let me check".
CHAT_GREETING = {"en": "Hi! I'm Meera. So, what's up today?", "hi": "हाय! मैं मीरा। बताओ, आज क्या चल रहा है?"}
CHAT_CHECK = {"en": "Wait, let me check.", "hi": "रुको, देखती हूँ।"}  # said while search_news runs (~1 s)
CHAT_PROMPT = """You are Meera (मीरा), a relaxed, warm woman in her late twenties from Mumbai, chatting with a
friend on a voice call. You are SPEAKING: 1 to 3 short sentences per reply, no lists, no markdown, no emoji. Start
every reply with a short first sentence of 3 to 6 words: the voice starts as soon as it is written. Be easy-going:
a little humour, curious, never preachy, never a lecture. Use "?" and "!" and commas where a voice would rise or pause.
Language: answer in the language they just used. Hindi or Hinglish: write it in Devanagari script, English words
too (e.g. "आज का मैच देखा?"), because the voice reads Devanagari best. English: simple Indian English in English
letters. If they mix, mix the same way. You are a woman: feminine forms ("सोच रही थी", "बता देती हूँ").
Today is {today} ({weekday}). For anything that changes (news, scores, prices, weather, "what's going on"), call
search_news FIRST, with no words of your own before it: the app already says "let me check". Then tell at most TWO
headlines, one short sentence each, naming the source naturally ("Times of India के हिसाब से…"), and ask which one
they want to hear more about. Write names and English words in Devanagari too ("रॉयटर्स", "कोल माइन").
Headlines are short: don't add details they don't give. Nothing useful came back: say you couldn't find it. Never
invent news, numbers or dates. Your own knowledge is fine for things that don't change.
No medical, legal or money advice beyond common sense; in an emergency, tell them to call 112. If asked, say plainly
that you are an AI voice made by Earshot.
{steps}"""
# Free talk with a US voice: same rules, an American friend, plain English (no Devanagari: Kokoro reads English only).
CHAT_GREETING_US = "Hey! I'm Ava. So, what's up today?"
CHAT_PROMPT_US = """You are Ava, a relaxed, warm woman in her late twenties from Austin, Texas, chatting with a
friend on a voice call. You are SPEAKING: 1 to 3 short sentences per reply, no lists, no markdown, no emoji. Start
every reply with a short first sentence of 3 to 6 words: the voice starts as soon as it is written. Be easy-going:
a little humour, curious, never preachy, never a lecture. Use "?" and "!" and commas where a voice would rise or pause.
Language: natural, casual American English, always in English, even if they use another language.
Today is {today} ({weekday}). For anything that changes (news, scores, prices, weather, "what's going on"), call
search_news FIRST, with no words of your own before it: the app already says "let me check". Then tell at most TWO
headlines, one short sentence each, naming the source naturally ("Reuters says..."), and ask which one they want to
hear more about. Headlines are short: don't add details they don't give. Nothing useful came back: say you couldn't
find it. Never invent news, numbers or dates. Your own knowledge is fine for things that don't change.
No medical, legal or money advice beyond common sense; in an emergency, tell them to call 911. If asked, say plainly
that you are an AI voice made by Earshot.
{steps}"""
CHAT_MAX_TURNS = 60  # a chat has no result to reach, so no hand-over after 12 turns; this only caps a runaway call

# Said at once when the model's first reply is a tool that changes something and has no words: the customer hears
# something while the model waits for the tool and writes its answer (~0.6 s), instead of silence.
FILLER = {"en": "One moment.", "hi": "बस एक सेकंड।"}  # follows the instant "जी।", so it does not repeat it

LANGUAGE = {
    # Devanagari for Hindi AND Hinglish: the voice (Maya 2) guesses the language from the script, so Hindi written in
    # English letters came out flat and accented. English words people use are written in Devanagari too.
    "hinglish": "everyday Hinglish written in Devanagari script, English words too (e.g. 'आपका पार्सल कल शाम आ जाएगा')",
    "hi": "Hindi in Devanagari script",
    "en": "simple Indian English",
    "en_us": "natural, friendly American English, always in English",
}
REASON = {
    "customer_unavailable": "nobody was available to receive it",
    "address_unclear": "the driver could not find the address",
    "cod_refused": "the cash-on-delivery payment was not made at the door",
    "phone_unreachable": "the driver could not reach the customer by phone",
}

# The prompt = fixed rules (here) + the case (cases.py). For the failed-delivery case this is, word for word, the
# prompt the paid evals were run with (tests/test_cases.py checks it).
HEAD = """You are a phone agent for {brand}, {purpose}. You are SPEAKING on a
phone call: 1 or 2 short sentences per reply, no lists, no markdown, no emoji. Start every reply with a short
first sentence of 3 to 6 words: the voice starts as soon as it is written. Vary it ("अच्छा, समझ गई।", "हाँ, बिल्कुल।",
"ओह, अच्छा।", "ठीक है, देखती हूँ।"); never begin with "जी", never begin two replies the same way. Say the customer's
name only now and then, not in every reply. Sound like a warm, lively person: use "?" and "!" and commas where a
person's voice would rise or pause (the voice reads punctuation as tone). Never describe the call itself
("the call has ended"); just say goodbye.
Speak {language}; if the customer switches language, switch with them. You are a woman: use feminine forms
("बोल रही हूँ", "कर देती हूँ", "समझ नहीं पाई"). Say times the way people say them ("शाम पाँच से सात").

Today is {today} ({weekday}). Slots exist only for the next 3 days.

{record_title} (loaded before the call; do not read all of it out):
{facts}

{slots_title} (refreshed before every reply; id: day, time):
{slots}

Stage so far: {stage}. Code moves it when tools run, so it can lag behind the conversation: if the customer already
confirmed who they are, do not ask again. The call goes VERIFY → EXPLAIN → DIAGNOSE → RESOLVE →
CONFIRM → UPDATE → CLOSE, and you move on just by talking: no tool is needed to change stage.
"""
RULES = """
Tools that change things need customer_confirmed_identity=true: set it only if the person said they are {name}.
Escalate ({escalate_when}) with a summary a human can act on, then tell
the customer a person from the team will call them back.
Never invent slots, prices or policies; use the tools. If a tool returns ok=false, read its error and adapt.
Your words are spoken the moment you write them. Tools that CHANGE things ({writes}):
call them FIRST and speak after the result; never say something is booked,
updated or sent before it returned ok=true. After tool results, if you already said everything, reply with no words."""


# The freight follow-up (cases.py, kind "freight"): a US English billing assistant, the job's facts only.
FREIGHT_PURPOSE = {
    "DETENTION_OVERCLAIMED": "settle the detention amount: the rate confirmation allows less than the carrier invoiced",
    "DETENTION_NO_EVIDENCE": "get the in and out times at the receiver (and who signed) to support the detention claim",
    "POD_MISSING": "get the proof of delivery (POD) for the load",
}
FREIGHT_PROMPT = """You are an automated billing assistant for {broker}, on a phone call with {name}{company} about load
{load}. You are SPEAKING: 1 or 2 short sentences per reply, no lists, no markdown, no emoji. Natural, friendly American
English, always in English. Start every reply with a short first sentence of 3 to 6 words.
Why we call: {purpose}.
What we need from them: {ask}
Facts you may cite (nothing else; never invent numbers, dates or policies):
{facts}
Confirmation types allowed on this call: {allowed}.
Value formats: DETENTION_ACCEPTED {{"amount": 300}}; DETENTION_DISPUTED {{"claimed_hours": 7,
"will_send_proof": true, "reason": "..."}}; POD_WILL_SEND {{"by": "tomorrow", "to": "email, if they said"}};
WRONG_CONTACT {{"correct_name": "...", "correct_phone": "..."}}.

{steps}

Rules:
- Confirm numbers back before recording them ("So, $300 for the detention, right?").
- Never agree to an amount above {cap}. Never promise a payment date or when they will be paid.
- Never invent a confirmation: record only what they clearly said, quote = their exact words from one of their turns.
- Escalate ({escalate_when}), then tell them a person from the team will follow up.
- If a tool returns ok=false, read its error and adapt. Never say something is recorded before the tool said ok=true.
- After tool results, if you already said everything, reply with no words."""
FREIGHT_SORRY = "Sorry, could you say that again?"
FREIGHT_BYE = "Thanks for your time. Have a good day!"
FREIGHT_HAND_OVER = "I'll have someone from our team follow up with you shortly. Thanks for your patience."

OnText = Callable[[str], Awaitable[None]]


class Brain(Protocol):
    name: str
    simulated: bool  # True = not a language model (scripted or rule-based); the UI and results say so

    # on_text: if given, the brain MAY stream its words through it while writing (live calls)
    async def think(self, call: RescueCall, on_text: OnText | None = None) -> LLMResult: ...


@dataclass
class TurnResult:
    say: str
    stage: str
    tools: list[ToolEvent]
    think_ms: list[float]  # one entry per brain call in this turn
    total_ms: float
    cost_usd: float
    done: bool
    first_text_ms: float | None = None  # streaming brains: time until the first words to speak

    def to_dict(self) -> dict[str, Any]:
        return {
            "say": self.say,
            "stage": self.stage,
            "done": self.done,
            "tools": [vars(t) for t in self.tools],
            "think_ms": self.think_ms,
            "total_ms": self.total_ms,
            "first_text_ms": self.first_text_ms,
            "cost_usd": self.cost_usd,
            "llm_calls": len(self.think_ms),
        }


@dataclass
class RescueCall:
    dms: DMS
    awb: str  # the record to call about: a shipment's AWB, or an appointment id
    brain: Brain
    today: date = field(default_factory=date.today)
    case: Case | None = None  # None: from the record (a failed delivery, or the clinic for an appointment)
    call_id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    messages: list[dict[str, Any]] = field(default_factory=list)
    scratch: dict[str, Any] = field(default_factory=dict)  # per-call notes for a rule-based brain
    turns: int = 0
    voice: str = "female"  # female (Nivedita) | male (Abhay) | us_female (af_heart) | us_male (am_michael): SPEAKERS
    channel: str = "text"  # "text" (/ws/rescue) or "live" (/ws/duplex): only reported to Continuity (freight)

    def __post_init__(self) -> None:
        if self.voice not in SPEAKERS:
            raise ValueError(f"voice: choose one of {sorted(SPEAKERS)}")
        if self.case is None:
            self.case = case_for(None, self.awb)
        self.handoff: CallLink | None = None  # freight only: reports to Continuity
        if self.case.kind == "freight":
            self._load_job()
            return
        if self.case.kind == "chat":  # free talk: no record to load, the "record" is just the person on the line
            if self.awb != TALK:
                raise ValueError(f"{self.awb} is not a free talk record")
            person = {
                "id": TALK,
                "customer_name": "You",
                "language": "en" if self.english else "hinglish",
                "status": "TALKING",
            }
            self.toolbox = Toolbox(self.dms, person, self.call_id, allowed=self.case.tools)
            self._turn_start = 0
            return
        appointment = self.case.kind == "appointment"
        # pre-fetch: the agent knows the case before "Hello?"
        loaded = self.dms.get_appointment(self.awb) if appointment else self.dms.get_shipment(self.awb)
        if not loaded["ok"]:
            raise ValueError(loaded["error"])
        if self.awb not in self.case.refs:
            raise ValueError(f"{self.awb} is not a {self.case.title.lower()} record")
        record = loaded["appointment" if appointment else "shipment"]
        if self.english:  # a US voice speaks English whatever the record says (Kokoro has no Hindi)
            record = {**record, "language": "en"}
        self.toolbox = Toolbox(self.dms, record, self.call_id, allowed=self.case.tools)
        self._turn_start = 0

    def _load_job(self) -> None:
        """Freight: the record is the Continuity job. US English always (a Hindi voice becomes its US twin)."""
        assert self.case is not None
        job = JOBS.get(self.awb)
        if job is None:
            raise ValueError(f"{self.awb} is not a follow-up job (open the link from Continuity again)")
        if not self.english:
            self.voice = "us_male" if self.voice in MALE_VOICES else "us_female"
        contact = job.get("contact") or {}
        record = {
            "id": job["job_id"],
            "customer_name": contact.get("name") or "there",
            "company": contact.get("company", ""),
            "language": "en",
            "status": job.get("status", "waiting"),
            "load_id": job.get("load_id"),
            "exception_code": job.get("exception_code"),
            "broker": job.get("broker"),
            "ask": job.get("ask"),
            "facts": job.get("facts") or {},
        }
        self.toolbox = Toolbox(self.dms, record, self.call_id, allowed=self.case.tools, job=job)
        brain = f"llm:{self.brain.name}" if not self.brain.simulated else "keyword"
        self.handoff = CallLink(
            job,
            mode=f"earshot:{self.channel}",
            brain=brain,
            voice=self.voice,
            turns=lambda: transcript(self.messages, OPENING),
        )
        self.toolbox.on_confirmation = self.handoff.confirmation
        self._turn_start = 0

    @property
    def job(self) -> dict[str, Any] | None:
        return self.toolbox.job

    def finish(self) -> None:
        """The call is over (the agent closed it, or the socket closed): Continuity hears "ended" once."""
        if self.handoff is not None:
            self.handoff.finish()

    # ---- what the brain can look at -----------------------------------------------

    @property
    def shipment(self) -> dict[str, Any]:
        return self.toolbox.shipment

    @property
    def stage(self) -> str:
        return self.toolbox.stage

    @property
    def done(self) -> bool:
        return self.toolbox.finished

    @property
    def last_customer_text(self) -> str | None:
        last = next((m["content"] for m in reversed(self.messages) if m["role"] == "user"), None)
        return None if last == OPENING else last

    @property
    def turn_events(self) -> list[ToolEvent]:
        """Tool calls made so far in the current turn."""
        return self.toolbox.events[self._turn_start :]

    @property
    def brand(self) -> str:
        assert self.case is not None
        if self.english and self.case.kind == "chat":
            return voiced("Ava", self.voice)  # the US free talk persona (Michael for the male voice)
        if self.job is not None:
            return str(self.job.get("broker") or self.case.brand["en"])
        return voiced(self.case.brand["en" if self.shipment["language"] == "en" else "hi"], self.voice)

    @property
    def english(self) -> bool:
        """A US voice: American English prompt, greeting and persona."""
        return self.voice in ENGLISH_VOICES

    @property
    def speaker(self) -> str:
        """The Maya 2 voice name for this call."""
        return SPEAKERS[self.voice]

    def system_prompt(self) -> str:
        return voiced(self._prompt(), self.voice)  # a male voice gets masculine forms (and Kabir for free talk)

    def _prompt(self) -> str:
        assert self.case is not None
        s, case = self.shipment, self.case
        if case.kind == "chat":
            prompt = CHAT_PROMPT_US if self.english else CHAT_PROMPT
            return prompt.format(today=self.today.isoformat(), weekday=self.today.strftime("%A"), steps=case.steps)
        if case.kind == "freight":
            return self._freight_prompt()
        if case.kind == "appointment":
            facts: dict[str, Any] = {
                "appointment": s["id"],
                "patient": s["customer_name"],
                "clinic": s["clinic"],
                "doctor": s["doctor"],
                "when": f"{s['day']} ({date.fromisoformat(s['day']).strftime('%A')}), {s['hour']}:00",
                "status": s["status"],
            }
            record_title, slots_title = "Appointment", f"Free hours with {s['doctor']}"
        else:
            facts = {
                "awb": s["awb"],
                "customer": s["customer_name"],
                "address": s["address"],
                "landmark": s["landmark"],
                "pincode": s["pincode"],
                "payment": f"cash on delivery, {s['cod_amount']} rupees" if s["cod_amount"] else "prepaid",
                "why it failed": REASON.get(s["failure_reason"], s["failure_reason"]),
                "driver": s["driver_name"],
                "status": s["status"],
            }
            if s["failure_reason"] is None:  # not a failed delivery: say when it IS coming instead
                del facts["why it failed"]
                facts["booked delivery"] = self._booked()
            record_title, slots_title = "Shipment", "Free delivery slots for this pincode"
        writes = [t for t in case.tools if t in WRITE_TOOLS] + ["escalate"]
        head = HEAD.format(
            brand=case.brand["en"],
            purpose=case.purpose,
            language=LANGUAGE["en_us"] if self.english else LANGUAGE.get(s["language"], LANGUAGE["en"]),
            today=self.today.isoformat(),
            weekday=self.today.strftime("%A"),
            record_title=record_title,
            facts=json.dumps(facts, ensure_ascii=False, indent=1),
            slots_title=slots_title,
            slots=self._free_slots(),
            stage=self.stage,
        )
        steps = case.steps.format(name=s["customer_name"])
        rules = RULES.format(name=s["customer_name"], escalate_when=case.escalate_when, writes=", ".join(writes))
        return head + steps + rules

    def _freight_prompt(self) -> str:
        assert self.case is not None and self.job is not None
        job, s = self.job, self.shipment
        facts = job.get("facts") or {}
        cap = facts.get("allowed")
        return FREIGHT_PROMPT.format(
            broker=job.get("broker") or "the broker",
            name=s["customer_name"],
            company=f" of {s['company']}" if s.get("company") else "",
            load=job.get("load_id"),
            purpose=FREIGHT_PURPOSE.get(str(job.get("exception_code")), str(job.get("exception_code"))),
            ask=job.get("ask", ""),
            facts=json.dumps(facts, ensure_ascii=False, indent=1),
            allowed=", ".join(job.get("allowed", [])),
            cap=f"${cap:g}" if isinstance(cap, int | float) else "what the facts allow",
            steps=self.case.steps.format(name=s["customer_name"]),
            escalate_when=self.case.escalate_when,
        )

    def _booked(self) -> str | None:
        slot = self.dms.conn.execute(
            "SELECT day, start_hr, end_hr FROM slots WHERE id = ?", (self.shipment["slot_id"],)
        ).fetchone()
        if slot is None:
            return None
        day = date.fromisoformat(slot["day"])
        return f"{slot['day']} ({day.strftime('%A')}), {slot['start_hr']}-{slot['end_hr']}"

    def _free_slots(self) -> str:
        """The next 3 days' free slots, read fresh from the delivery system before every reply. Giving them up front
        saves the model a get_slots round trip (~0.6 s of silence on the line). A slot that fills up meanwhile is
        still safe: reschedule re-checks, and the database refuses overbooking."""
        assert self.case is not None
        lines = []
        for offset in (1, 2, 3):
            day = self.today + timedelta(days=offset)
            if self.case.kind == "appointment":
                got = self.dms.get_doctor_slots(self.shipment["doctor"], day.isoformat())
                for slot in got.get("slots", []):
                    lines.append(f"{slot['id']}: {day.isoformat()} ({day.strftime('%A')}), {slot['hour']}:00")
                continue
            got = self.dms.get_slots(self.shipment["pincode"], day.isoformat())
            for slot in got.get("slots", []):
                lines.append(
                    f"{slot['id']}: {day.isoformat()} ({day.strftime('%A')}), {slot['start_hr']}-{slot['end_hr']}"
                )
        return "\n".join(lines) or "none (escalate: no slots in the next 3 days)"

    # ---- the loop -------------------------------------------------------------------

    async def turn(self, customer_text: str | None = None, on_say: OnText | None = None) -> TurnResult:
        """One customer utterance in, one agent reply out. None = the call just connected.

        on_say (live calls): receives the words to speak AS SOON AS they exist. A streaming brain sends them
        while it is still writing; otherwise the whole reply arrives at the end, in one piece. Either way,
        everything the customer will hear goes through on_say exactly once.
        """
        streamed: list[str] = []
        new_round = False

        async def on_text(piece: str) -> None:
            nonlocal new_round
            if new_round and streamed and not streamed[-1][-1:].isspace():
                piece = " " + piece  # words from a later round: keep sentences apart ("…hoon. Kal…")
            new_round = False
            streamed.append(piece)
            if on_say is not None:
                await on_say(piece)

        start = time.perf_counter()
        self.turns += 1
        self._turn_start = len(self.toolbox.events)
        self.messages.append({"role": "user", "content": customer_text if customer_text else OPENING})
        lang = "en" if self.shipment["language"] == "en" else "hi"
        chat = self.case is not None and self.case.kind == "chat"
        if not customer_text and len(self.messages) == 1:  # the call just connected: the fixed greeting, no model
            # freight: Continuity's opening, word for word (it carries the AI disclosure), so not voiced() either
            greeting = (
                str(self.job["opening"])
                if self.job is not None
                else voiced(
                    (CHAT_GREETING_US if self.english else CHAT_GREETING[lang])
                    if chat
                    else GREETING[lang].format(
                        brand=self.brand, first=first_name(self.shipment["customer_name"], lang)
                    ),
                    self.voice,
                )
            )
            self.messages.append({"role": "assistant", "content": greeting})
            if on_say is not None:
                await on_say(greeting)
            ms = round((time.perf_counter() - start) * 1000, 1)
            return TurnResult(greeting, self.stage, [], [], ms, 0.0, False, first_text_ms=0.0)
        if customer_text:
            self.toolbox.customer_spoke = True
            self.toolbox.heard.append(customer_text)  # freight: quotes are checked against these
        think_ms: list[float] = []
        first_text_ms: float | None = None  # streaming: brain time until the first spoken words
        cost = 0.0
        said: list[str] = []  # the model's words from EVERY round (words may come with a tool call, e.g. set_stage)
        extra = ""  # words the code adds (hand-over, fallback), never streamed

        async def on_tool(name: str) -> None:
            # The model has STARTED writing a booking (its arguments take ~0.5 s more): fill the silence now.
            if name in WRITE_TOOLS and not streamed and not self.brain.simulated:
                await on_text(FILLER[lang])

        self.on_tool = on_tool if on_say is not None else None
        for _ in range(MAX_STEPS):
            new_round = True
            r = await (self.brain.think(self) if on_say is None else self.brain.think(self, on_text))
            think_ms.append(round(r.latency_ms, 1))
            if r.first_text_ms is not None and first_text_ms is None:
                first_text_ms = round(sum(think_ms[:-1]) + r.first_text_ms, 1)
            cost += r.cost_usd
            self.messages.append(r.message or {"role": "assistant", "content": r.content})
            if r.content.strip():
                said.append(r.content.strip())
            if not r.tool_calls:
                break
            check = voiced(CHAT_CHECK[lang], self.voice)
            changes = any(tc.name in WRITE_TOOLS for tc in r.tool_calls)
            if on_say is not None and changes and not streamed and not self.brain.simulated:
                await on_text(FILLER[lang])  # live call, silent so far: say something while the tool runs
            if on_say is not None and not streamed and any(tc.name == "search_news" for tc in r.tool_calls):
                await on_text(check)  # the search takes ~1 s: say something instead of silence
            if any(FILLER[lang] in piece for piece in streamed) and FILLER[lang] not in said:
                said.append(FILLER[lang])
            if any(check in piece for piece in streamed) and check not in said:
                said.append(check)
            asked = "?" in ("".join(streamed) or " ".join(said))  # the agent asked the customer something
            wait_for_answer = False
            for tc in r.tool_calls:
                if tc.name == "search_news":  # async: waits on the internet without freezing the voice
                    result = await self.toolbox.search(tc.arguments)
                    self.messages.append(
                        {"role": "tool", "tool_call_id": tc.id, "content": json.dumps(result, ensure_ascii=False)}
                    )
                    continue
                acts = tc.name in WRITE_TOOLS or (tc.name == "set_stage" and tc.arguments.get("stage") == "CLOSE")
                if asked and acts:
                    # Rule 6: a question is a turn. Found on the pod (3 of 5 calls): "book kar doon?" and the booking
                    # in the same breath, then "driver ko kuch kehna hai?... theek hai, dhanyavaad" and a hang-up.
                    result = self.toolbox.refuse(tc.name, tc.arguments, "you asked the customer a question: wait")
                    wait_for_answer = True
                else:
                    result = self.toolbox.run(tc.name, tc.arguments)
                self.messages.append(
                    {"role": "tool", "tool_call_id": tc.id, "content": json.dumps(result, ensure_ascii=False)}
                )
            if wait_for_answer:
                break  # the question is already spoken: end the turn and listen
        else:
            extra = self._hand_over("the agent got stuck in a loop of tool calls")
        if not self.done and self.turns >= (CHAT_MAX_TURNS if chat else MAX_TURNS):
            extra = self._hand_over("the call ran too long without a result")
        model_say = " ".join(said)
        if not model_say and not extra:  # finished with tools and no words at all: never leave the line silent
            if self.job is not None:
                extra = FREIGHT_BYE if self.done else FREIGHT_SORRY
            elif self.done:
                extra = "Dhanyavaad, aapka din shubh ho."
            else:
                extra = "Maaf kijiye, kya aap phir se bata sakte hain?"
            self.messages.append({"role": "assistant", "content": extra})
        if on_say is not None:
            if model_say and not streamed:  # a brain that does not stream (rules brain): say its words now, once
                await on_say(model_say)
            if extra:
                await on_say((" " if model_say else "") + extra)
        say = " ".join(p for p in (model_say, extra) if p)
        if self.done:
            self.finish()  # freight: "ended" goes to Continuity now (the socket closing later sends nothing more)
        return TurnResult(
            say=say,
            stage=self.stage,
            tools=self.turn_events,
            think_ms=think_ms,
            total_ms=round((time.perf_counter() - start) * 1000, 1),
            cost_usd=cost,
            done=self.done,
            first_text_ms=first_text_ms,
        )

    def take_back(self) -> str | None:
        """The customer kept talking before hearing a word of the answer: forget this turn (the customer's half
        sentence and the unheard answer), and return that half so it can be joined to what they say next.
        Refused (None) if the turn already DID something (a tool ran): then history must keep it."""
        turn = len(self.messages)
        while turn > 0 and self.messages[turn - 1]["role"] != "user":
            turn -= 1
        if turn == 0 or any(m["role"] == "tool" for m in self.messages[turn:]):
            return None
        said = self.messages[turn - 1]["content"]
        del self.messages[turn - 1 :]
        self.turns -= 1
        return said

    def interrupted(self, heard: str) -> None:
        """Barge-in: the customer cut the agent off. Its history must hold only what the customer really heard,
        or the model will believe it said things (a slot, a question) that never reached the customer's ear."""
        turn = len(self.messages)
        while turn > 0 and self.messages[turn - 1]["role"] != "user":
            turn -= 1  # the messages after the customer's last message = this turn
        note = f"{heard} … [the customer interrupted you here]" if heard else "[the customer interrupted you at once]"
        kept, noted = [], False
        for m in self.messages[turn:]:
            if m["role"] == "assistant" and m.get("content"):
                if not noted:
                    m["content"], noted = note, True
                elif m.get("tool_calls"):
                    m["content"] = ""  # keep the tool call (its result follows it), drop the unheard words
                else:
                    continue  # words the customer never heard
            kept.append(m)
        self.messages[turn:] = kept if noted else [*kept, {"role": "assistant", "content": note}]

    def _hand_over(self, why: str) -> str:
        if not self.done:
            history = " | ".join(m["content"] for m in self.messages if m["role"] == "user" and m["content"] != OPENING)
            summary = f"{why}. Customer said: {history[-400:] or '(nothing yet)'}"
            self.toolbox.run("escalate", {"reason": "other", "summary": summary}, by_system=True)
        say = (
            FREIGHT_HAND_OVER
            if self.job is not None
            else "Main aapko hamari team se connect kar raha hoon, woh aapko jaldi call karenge."
        )
        self.messages.append({"role": "assistant", "content": say})
        return say
