"""X-ray of one rescue call: see exactly what the AI receives and returns, round by round. Free (no API calls).

    uv run python -m scripts.xray                                      # AWB1001, default lines
    uv run python -m scripts.xray AWB1002 "हाँ जी" "कल शाम" "हाँ"
    uv run python -m scripts.xray --prompt                             # also print the full system prompt
    uv run python -m scripts.xray --tools                              # also print the tool specs (JSON)

It uses the free keyword brain to decide, but prints the request an LLM brain WOULD get each round
(system prompt + messages + tools), because both brains see the same conversation.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from typing import Any

from app.core.llm import LLMResult
from app.dms.store import connect, seed
from app.dms.tools import DMS
from app.rescue.agent import RescueCall
from app.rescue.brains import KeywordBrain
from app.rescue.toolbox import TOOL_SPECS

GREY, BOLD, CYAN, GREEN, RED, YELLOW, END = (
    "\033[90m",
    "\033[1m",
    "\033[36m",
    "\033[32m",
    "\033[31m",
    "\033[33m",
    "\033[0m",
)


def short(m: dict[str, Any]) -> str:
    """One message, in one line."""
    if m["role"] == "tool":
        return f"tool      {m['content'][:110]}"
    if m.get("tool_calls"):
        calls = ", ".join(f"{c['function']['name']}({c['function']['arguments']})" for c in m["tool_calls"])
        return f"assistant asks for: {calls}"[:130]
    return f"{m['role']:<10}{(m['content'] or '')[:110]}"


class XrayBrain(KeywordBrain):
    """The keyword brain, plus a printout of what it was shown and what it answered."""

    def __init__(self) -> None:
        self.round = 0

    async def think(self, call: RescueCall) -> LLMResult:
        self.round += 1
        n = len(call.messages) + 1  # + the system prompt
        print(
            f"  {CYAN}round {self.round}{END}: the brain is shown the system prompt (stage {call.stage}) + "
            f"{n - 1} messages + {len(TOOL_SPECS)} tool specs"
        )
        for m in call.messages[-3:]:
            print(f"      {GREY}… {short(m)}{END}")
        r = await super().think(call)
        if r.tool_calls:
            tc = r.tool_calls[0]
            args_json = json.dumps(tc.arguments, ensure_ascii=False)
            print(f"    {YELLOW}→ answers with a TOOL CALL:{END} {tc.name}({args_json})")
        else:
            print(f"    {GREEN}→ answers with TEXT (the turn ends):{END} {r.content}")
        return r


async def main(args: argparse.Namespace) -> None:
    conn = connect()
    seed(conn)
    dms = DMS(conn)
    brain = XrayBrain()
    call = RescueCall(dms, args.awb, brain)
    if args.tools:
        print(f"{BOLD}TOOL SPECS (sent with every LLM request){END}\n{json.dumps(TOOL_SPECS, indent=1)[:4000]}\n")
    if args.prompt:
        print(f"{BOLD}SYSTEM PROMPT (rebuilt every round; the stage line changes){END}\n{call.system_prompt()}\n")

    lines: list[str | None] = [None, *args.lines]
    for line in lines:
        if call.done:
            print(f"{GREY}(call is over; '{line}' is not sent){END}")
            break
        print(f"\n{BOLD}TURN {call.turns + 1}{END}  customer: {line if line else '(picks up the phone)'}")
        brain.round = 0
        t = await call.turn(line)
        for e in t.tools:
            colour = GREEN if e.result.get("ok") else RED
            print(f"    {colour}tool ran{END} {e.name} → {json.dumps(e.result, ensure_ascii=False)[:120]}  ({e.ms} ms)")
        print(f"  {BOLD}agent says:{END} {t.say}   {GREY}[stage {t.stage}, {len(t.think_ms)} rounds]{END}")

    s = dms.get_shipment(args.awb)["shipment"]
    print(f"\n{BOLD}DATABASE AFTER THE CALL{END}  status={s['status']} slot_id={s['slot_id']} landmark={s['landmark']}")
    print(
        f"{BOLD}MESSAGES LIST AT THE END{END} ({len(call.messages)} messages; an LLM would get ALL of them next time):"
    )
    for i, m in enumerate(call.messages, 1):
        print(f"  {i:>2}. {short(m)}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("awb", nargs="?", default="AWB1001")
    p.add_argument("lines", nargs="*", default=["Haan, main Rahul", "Kal shaam ko bhej do", "Haan"])
    p.add_argument("--prompt", action="store_true")
    p.add_argument("--tools", action="store_true")
    asyncio.run(main(p.parse_args()))
