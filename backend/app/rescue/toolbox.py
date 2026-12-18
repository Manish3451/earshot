"""The tools as the LLM sees them, and the rules that code (not the LLM) enforces.

The LLM only fills in what it can know from the conversation: a day, a slot, an address.
Everything that must be right every time is filled in by code:

    LLM asks for                    code actually calls
    reschedule(slot_id=7)     ──►   dms.reschedule(awb=<this call's AWB>, slot_id=7, idempotency_key=<made here>)
    notify_driver("guard")    ──►   dms.notify_driver(driver_id=<this shipment's driver>, "guard")

So the agent cannot touch another customer's parcel, cannot invent a driver id, and a retried
booking can never double-book. Rule of thumb: the LLM decides WHAT to say; code guards WHAT CHANGES.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from app.dms.tools import DMS

# What the model is shown (OpenAI-style "function" tools; OpenRouter passes them to any model).
TOOL_SPECS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "set_stage",
            "description": "End the call: CLOSE, once the case is resolved and you said goodbye. Other stages move "
            "by themselves from what you do; no tool is needed to move on.",
            "parameters": {
                "type": "object",
                "properties": {"stage": {"type": "string", "enum": ["CLOSE"]}},
                "required": ["stage"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_slots",
            "description": "List delivery slots that still have room on one day, for this shipment's pincode.",
            "parameters": {
                "type": "object",
                "properties": {"day": {"type": "string", "description": "YYYY-MM-DD"}},
                "required": ["day"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "reschedule",
            "description": "Book this shipment into a slot (use an id from get_slots). Only after the customer agreed.",
            "parameters": {
                "type": "object",
                "properties": {"slot_id": {"type": "integer"}},
                "required": ["slot_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_address",
            "description": "Save a corrected delivery address and a landmark the driver can find.",
            "parameters": {
                "type": "object",
                "properties": {"address": {"type": "string"}, "landmark": {"type": "string"}},
                "required": ["address"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "mark_refused",
            "description": "The customer clearly does not want the parcel. Record their reason.",
            "parameters": {"type": "object", "properties": {"reason": {"type": "string"}}, "required": ["reason"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "notify_driver",
            "description": "Send the delivery driver a short instruction from the customer (gate, guard, floor).",
            "parameters": {"type": "object", "properties": {"message": {"type": "string"}}, "required": ["message"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "escalate",
            "description": "Hand the case to a human: wrong person, dispute, anger, a request you cannot do.",
            "parameters": {
                "type": "object",
                "properties": {
                    "reason": {
                        "type": "string",
                        "enum": [
                            "wrong_person",
                            "dispute",
                            "angry",
                            "out_of_window",
                            "not_understood",
                            "medical",
                            "other",
                        ],
                    },
                    "summary": {
                        "type": "string",
                        "description": "2-3 sentences a human can act on without calling back",
                    },
                },
                "required": ["reason", "summary"],
            },
        },
    },
]

TOOL_SPECS += [
    {  # free talk only (cases.py): READ-only, so it needs no identity and changes nothing
        "type": "function",
        "function": {
            "name": "search_news",
            "description": "Latest news headlines (India edition) for a topic, e.g. 'IPL', 'Mumbai rain', 'stock "
            "market'. Empty query = today's top stories. Call it before talking about anything current.",
            "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "confirm_cod",
            "description": "The customer will pay cash at the door. amount = the COD amount in rupees, exactly.",
            "parameters": {"type": "object", "properties": {"amount": {"type": "integer"}}, "required": ["amount"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "send_payment_link",
            "description": "The customer wants to pay online: send a payment link to the phone number on the order.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_doctor_slots",
            "description": "List the doctor's free hours on one day.",
            "parameters": {
                "type": "object",
                "properties": {"day": {"type": "string", "description": "YYYY-MM-DD"}},
                "required": ["day"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "confirm_appointment",
            "description": "The patient said they will come at the booked time.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "move_appointment",
            "description": "Move the appointment to another free hour of the same doctor. Only after a clear yes.",
            "parameters": {"type": "object", "properties": {"slot_id": {"type": "integer"}}, "required": ["slot_id"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel_appointment",
            "description": "The patient does not want the appointment. Record their reason.",
            "parameters": {"type": "object", "properties": {"reason": {"type": "string"}}, "required": ["reason"]},
        },
    },
]

# Rule 1, the identity lock, travels WITH every tool that changes something: the model declares, at the moment it acts,
# that the person on the line confirmed who they are. (It used to be a separate set_stage(EXPLAIN) call: on a voice
# call that cost a whole round trip to the model, ~0.6 s of silence, on every turn where a customer confirmed.)
IDENTITY = "customer_confirmed_identity"
WRITES = (
    "reschedule",
    "update_address",
    "mark_refused",
    "notify_driver",
    "confirm_cod",
    "send_payment_link",
    "confirm_appointment",
    "move_appointment",
    "cancel_appointment",
)
for _spec in TOOL_SPECS:
    _fn = _spec["function"]
    if _fn["name"] in WRITES:
        _fn["parameters"]["properties"][IDENTITY] = {
            "type": "boolean",
            "description": "true only if the person on the line has said they are the customer",
        }
        _fn["parameters"]["required"].append(IDENTITY)

STAGES = ["VERIFY", "EXPLAIN", "DIAGNOSE", "RESOLVE", "CONFIRM", "UPDATE", "CLOSE"]
WRITE_TOOLS = set(WRITES)
# Any of these = the case has a result (notify_driver alone is not one).
OUTCOME_TOOLS = WRITE_TOOLS - {"notify_driver"} | {"escalate"}
SETTLES = {"reschedule", "update_address", "confirm_cod", "send_payment_link"}  # after one, a driver note makes sense
SPECS = {spec["function"]["name"]: spec for spec in TOOL_SPECS}


def specs_for(tools: tuple[str, ...]) -> list[dict[str, Any]]:
    """The tools ONE case may use, in the case's order: a clinic call never sees reschedule, and the reverse."""
    return [SPECS[name] for name in tools]


@dataclass
class ToolEvent:
    """One tool call, kept for the UI, the logs and the eval scorer."""

    name: str
    args: dict[str, Any]
    result: dict[str, Any]
    ms: float


@dataclass
class Toolbox:
    dms: DMS
    shipment: dict[str, Any]  # the record, loaded BEFORE dialling: a shipment, or an appointment (clinic case)
    call_id: str
    allowed: tuple[str, ...] = tuple(SPECS)  # the case's tools; anything else is refused
    stage: str = "VERIFY"
    events: list[ToolEvent] = field(default_factory=list)
    customer_spoke: bool = False  # set by the agent loop once the customer has said anything

    @property
    def awb(self) -> str:
        """The record's id: an AWB, or an appointment id."""
        return self.shipment.get("awb") or self.shipment["id"]

    @property
    def outcome_recorded(self) -> bool:
        return any(e.name in OUTCOME_TOOLS and e.result.get("ok") for e in self.events)

    @property
    def finished(self) -> bool:
        return self.stage in ("CLOSE", "ESCALATE")

    def run(self, name: str, args: dict[str, Any], by_system: bool = False) -> dict[str, Any]:
        """by_system=True: our own code calling (e.g. the hand-over safety net). The rules guard the MODEL."""
        start = time.perf_counter()
        result = (
            self._dispatch(name, args) if by_system else (self._check_rules(name, args) or self._dispatch(name, args))
        )
        if result.get("ok"):
            self._advance_after(name)
        self.events.append(ToolEvent(name, args, result, round((time.perf_counter() - start) * 1000, 2)))
        return result

    async def search(self, args: dict[str, Any]) -> dict[str, Any]:
        """search_news: the one tool that waits on the internet, so it is async (a sync call would freeze the voice
        for its ~1 s). Same Rule 0 and the same log as every other tool."""
        start = time.perf_counter()
        if "search_news" not in self.allowed:
            result: dict[str, Any] = {"ok": False, "error": "search_news is not a tool for this call"}
        else:
            from app.rescue.news import search_news

            result = await search_news(str(args.get("query", "")))
        self.events.append(ToolEvent("search_news", args, result, round((time.perf_counter() - start) * 1000, 2)))
        return result

    def refuse(self, name: str, args: dict[str, Any], why: str) -> dict[str, Any]:
        """A rule the agent loop enforces (it sees the words, the toolbox does not). Logged like any other call."""
        result = {"ok": False, "error": why}
        self.events.append(ToolEvent(name, args, result, 0.0))
        return result

    def _dispatch(self, name: str, a: dict[str, Any]) -> dict[str, Any]:
        if "_invalid_json" in a:
            return {"ok": False, "error": "your tool arguments were not valid JSON; try again"}
        if self.finished:
            return {"ok": False, "error": "the call is over"}
        try:
            if name == "set_stage":
                return self._set_stage(str(a.get("stage", "")))
            if name == "get_slots":
                return self.dms.get_slots(self.shipment["pincode"], str(a["day"]))
            if name == "reschedule":
                slot_id = int(a["slot_id"])
                # Same call + same slot → same key, so a retry is harmless. A different slot is a new booking.
                return self.dms.reschedule(self.awb, slot_id, f"{self.call_id}:{self.awb}:{slot_id}")
            if name == "update_address":
                return self.dms.update_address(self.awb, str(a["address"]), str(a.get("landmark") or ""))
            if name == "mark_refused":
                return self.dms.mark_refused(self.awb, str(a["reason"]))
            if name == "notify_driver":
                return self.dms.notify_driver(self.shipment["driver_id"], f"[{self.awb}] {a['message']}")
            if name == "confirm_cod":
                return self.dms.confirm_cod(self.awb, int(a["amount"]))
            if name == "send_payment_link":
                return self.dms.send_payment_link(self.awb)
            if name == "get_doctor_slots":
                return self.dms.get_doctor_slots(self.shipment["doctor"], str(a["day"]))
            if name == "confirm_appointment":
                return self.dms.confirm_appointment(self.awb)
            if name == "move_appointment":
                slot_id = int(a["slot_id"])
                return self.dms.move_appointment(self.awb, slot_id, f"{self.call_id}:{self.awb}:{slot_id}")
            if name == "cancel_appointment":
                return self.dms.cancel_appointment(self.awb, str(a["reason"]))
            if name == "escalate":
                result = self.dms.escalate(self.awb, str(a["reason"]), str(a["summary"]))
                if result["ok"]:
                    self.stage = "ESCALATE"
                return result
        except (KeyError, TypeError, ValueError) as e:
            return {"ok": False, "error": f"bad arguments for {name}: {e}"}
        return {"ok": False, "error": f"unknown tool {name}"}

    def _check_rules(self, name: str, args: dict[str, Any]) -> dict[str, Any] | None:
        """Rules the model cannot break. None = allowed."""
        # Rule 0: only this case's tools (the model was never shown the others; this catches it inventing one).
        if name not in self.allowed:
            return {"ok": False, "error": f"{name} is not a tool for this call"}
        # Rule 1: nothing changes until we know we are talking to the right person: the customer must have spoken,
        # and the model must declare they confirmed (once is enough: after that the stage is past VERIFY).
        if name in WRITE_TOOLS and self.stage == "VERIFY":
            if not self.customer_spoke or args.get(IDENTITY) is not True:
                return {
                    "ok": False,
                    "error": f"first confirm you are speaking to {self.shipment['customer_name']}, "
                    f"then call again with {IDENTITY}=true",
                }
            self.stage = "EXPLAIN"  # identity confirmed: the lock opens for the rest of the call
        # Rule 4: nothing to escalate before the customer has said a word. (Found in the paid eval: the model
        # escalated its own malformed tool call on the opening turn.)
        if name == "escalate" and not self.customer_spoke:
            return {"ok": False, "error": "the customer has not spoken yet; greet them first"}
        # Rule 5: a driver note only makes sense once a delivery is booked, the address fixed or the payment settled.
        # (Found in the paid eval: a note saying "arranging redelivery" before anything was agreed.)
        if name == "notify_driver" and not any(e.name in SETTLES and e.result.get("ok") for e in self.events):
            return {"ok": False, "error": "nothing is booked or fixed yet; tell the driver after that"}
        return None

    def _advance_after(self, name: str) -> None:
        """Stages follow what actually happened, so the model needs no extra round trip to report progress."""
        # Not update_address or mark_refused: after an address fix the customer may still pick a slot.
        after = {
            "get_slots": "RESOLVE",
            "get_doctor_slots": "RESOLVE",
            "reschedule": "UPDATE",
            "move_appointment": "UPDATE",
            "confirm_cod": "UPDATE",
            "send_payment_link": "UPDATE",
            "confirm_appointment": "UPDATE",
        }
        stage = after.get(name)
        if (
            stage
            and self.stage not in ("VERIFY", "CLOSE", "ESCALATE")
            and STAGES.index(stage) > STAGES.index(self.stage)
        ):
            self.stage = stage

    def _set_stage(self, stage: str) -> dict[str, Any]:
        """Rule 2: stages only move forward. Rule 3: no CLOSE until something was actually done."""
        if stage not in STAGES:
            return {"ok": False, "error": f"unknown stage {stage}"}
        if STAGES.index(stage) < STAGES.index(self.stage):
            return {"ok": False, "error": f"cannot go back from {self.stage} to {stage}"}
        if stage == "CLOSE" and not self.outcome_recorded:
            return {"ok": False, "error": "nothing is settled, refused or escalated yet; resolve or escalate"}
        self.stage = stage
        return {"ok": True, "stage": stage}
