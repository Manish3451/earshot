"""Free talk: a relaxed chat with Meera. No record, no bookings; one read-only tool (search_news)."""

import pytest
from fastapi.testclient import TestClient

from app.core.llm import LLMResult, ToolCall
from app.dms.store import connect, seed
from app.dms.tools import DMS
from app.main import app
from app.rescue import news
from app.rescue.agent import CHAT_CHECK, RescueCall
from app.rescue.brains import KeywordBrain
from app.rescue.cases import CASES, TALK, with_instructions
from app.rescue.toolbox import specs_for

FEED = """<?xml version="1.0"?><rss><channel>
<item><title>India win the series 3-1 - The Hindu</title><source>The Hindu</source>
<pubDate>Thu, 17 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>Heavy rain expected in Mumbai - Times of India</title><source>Times of India</source>
<pubDate>Fri, 18 Dec 2026 06:30:00 GMT</pubDate></item>
</channel></rss>"""


class Scripted:
    """Plays back LLM replies: text, or a list of (tool, args). A real (non-simulated) brain, like the LLM."""

    name, simulated = "scripted", False

    def __init__(self, steps):
        self.steps = list(steps)

    async def think(self, call, on_text=None):
        step = self.steps.pop(0)
        if isinstance(step, str):
            if on_text:
                await on_text(step)
            return LLMResult(step, [], "x", 0, 0, 0.0, 1.0, {"role": "assistant", "content": step})
        calls = [ToolCall(f"t{i}", n, a) for i, (n, a) in enumerate(step)]
        return LLMResult("", calls, "x", 0, 0, 0.0, 1.0, {"role": "assistant", "content": ""})


def chat_call(brain) -> RescueCall:
    conn = connect()
    seed(conn)
    return RescueCall(DMS(conn), TALK, brain, case=CASES["free_talk"])


def test_the_feed_is_turned_into_clean_headlines():
    items = news.parse(FEED)
    assert items[0] == {"title": "India win the series 3-1", "source": "The Hindu", "date": "17 Dec 2026"}
    assert len(items) == 2


def test_free_talk_has_only_the_read_only_news_tool():
    case = CASES["free_talk"]
    assert case.tools == ("search_news",) and case.kind == "chat"
    assert [s["function"]["name"] for s in specs_for(case.tools)] == ["search_news"]


async def test_meera_greets_and_her_prompt_has_the_rules():
    call = chat_call(Scripted([]))
    hello = (await call.turn(None)).say
    assert "मीरा" in hello
    prompt = call.system_prompt()
    assert "search_news FIRST" in prompt and "Never" in prompt and "112" in prompt and "AI voice" in prompt


async def test_she_checks_the_news_says_so_and_answers_from_it(monkeypatch):
    async def fake_search(query, http=None):
        assert query == "cricket"
        return {"ok": True, "headlines": news.parse(FEED)}

    monkeypatch.setattr(news, "search_news", fake_search)
    call = chat_call(Scripted([[("search_news", {"query": "cricket"})], "द हिंदू के हिसाब से इंडिया सीरीज़ जीत गया!"]))
    await call.turn(None)
    heard: list[str] = []

    async def on_say(piece):
        heard.append(piece)

    r = await call.turn("आज क्रिकेट में क्या हुआ?", on_say=on_say)
    assert heard[0] == CHAT_CHECK["hi"]  # "रुको, देखती हूँ।" while the search runs
    assert "सीरीज़" in r.say and r.tools[0].name == "search_news" and r.tools[0].result["ok"]


async def test_a_failed_search_is_reported_not_invented(monkeypatch):
    async def down(query, http=None):
        return {"ok": False, "error": "could not reach the news feed"}

    monkeypatch.setattr(news, "search_news", down)
    call = chat_call(Scripted([[("search_news", {"query": ""})], "अभी चेक नहीं कर पाई, सॉरी।"]))
    await call.turn(None)
    r = await call.turn("what's the news?")
    assert r.tools[0].result["ok"] is False


async def test_a_chat_cannot_use_booking_tools():
    call = chat_call(Scripted([[("reschedule", {"slot_id": 1, "customer_confirmed_identity": True})], "ठीक है।"]))
    await call.turn(None)
    r = await call.turn("कल भेज दो")
    assert r.tools[0].result == {"ok": False, "error": "reschedule is not a tool for this call"}


async def test_the_keyword_brain_says_it_cannot_chat():
    call = chat_call(KeywordBrain())
    await call.turn(None)
    assert "AI मॉडल" in (await call.turn("कैसी हो?")).say


def test_only_the_talk_record_fits_free_talk():
    with pytest.raises(ValueError, match="not a free talk record"):
        RescueCall(DMS(connect()), "AWB1001", KeywordBrain(), case=CASES["free_talk"])


def test_your_instructions_shape_the_personality_not_the_rules():
    case = with_instructions(CASES["free_talk"], "Be a cricket fan who loves Mumbai street food.")
    assert case.custom and "cricket fan" in case.steps and "VERIFY" not in case.steps
    assert "invent news" in case.steps


def test_the_page_lists_free_talk_and_warns_about_the_keyword_brain():
    with TestClient(app) as c:
        talk = next(x for x in c.get("/api/rescue/cases").json() if x["id"] == "free_talk")
        assert talk["records"] == [{"ref": TALK, "name": "You", "line": "just talk"}] and talk["steps"] == []
        with c.websocket_connect("/ws/rescue") as ws:
            ws.send_json({"type": "start", "awb": TALK, "case": "free_talk"})
            info = ws.receive_json()
    assert "Free talk needs an AI brain" in info["case"]["warning"]


def test_news_retries_once_on_429_and_remembers_the_answer(monkeypatch):
    import asyncio

    import httpx

    monkeypatch.setattr(news, "RETRY_WAIT_S", 0)
    news._cache.clear()
    calls = []
    feed = (
        "<rss><channel><item><title>Big news</title>"
        "<pubDate>Fri, 18 Dec 2026 08:00:00 GMT</pubDate></item></channel></rss>"
    )

    def handle(req):
        calls.append(1)
        return httpx.Response(429) if len(calls) == 1 else httpx.Response(200, text=feed)

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            first = await news.search_news("cricket", http)
            again = await news.search_news("Cricket", http)  # same topic: from memory
            return first, again

    first, again = asyncio.run(go())
    assert first["ok"] and first["headlines"][0]["title"] == "Big news"
    assert again == first and len(calls) == 2  # one 429, one retry, then nothing more
    news._cache.clear()
