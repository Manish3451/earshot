"""What's happening in the world, for the free-talk case: headlines from Google News' public RSS feed.

    the model calls search_news("India cricket") ─► Google News RSS (free, no key) ─► 5 headlines ─► the model
    retells them in 1-2 spoken sentences, naming the source ("Times of India के हिसाब से…")

Why RSS and not a paid web-search API: it costs nothing per call, needs no key, and headlines are what a
chat on the phone needs. Its limits: titles only (no full articles), and Google can change or rate-limit the feed.
On any failure the tool says so (ok=false) and the model tells the caller it couldn't check, instead of inventing.
"""

from __future__ import annotations

import asyncio
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

FEED = "https://news.google.com/rss/search"
TOP = "https://news.google.com/rss"
MAX_ITEMS = 5
TIMEOUT_S = 4.0  # spoken call: better "I couldn't check" than a long silence


def parse(xml: str, limit: int = MAX_ITEMS) -> list[dict[str, str]]:
    """RSS text → [{"title", "source", "date"}]. Google writes titles as "Headline - Source": split that off."""
    items = []
    for item in ET.fromstring(xml).iter("item"):
        title = (item.findtext("title") or "").strip()
        source = (item.findtext("source") or "").strip()
        if source and title.endswith(f" - {source}"):
            title = title[: -len(source) - 3]
        when = item.findtext("pubDate") or ""
        try:
            date = parsedate_to_datetime(when).strftime("%d %b %Y")
        except (TypeError, ValueError):
            date = ""
        if title:
            items.append({"title": title, "source": source, "date": date})
        if len(items) >= limit:
            break
    return items


# Google News sometimes answers 429 (too many requests) to automated readers (seen 2026-12-18). So: keep each
# answer for 10 minutes (news doesn't change by the second, and repeat questions cost Google nothing), and on a 429
# wait a moment and try once more.
CACHE_S = 600
RETRY_WAIT_S = 1.0
_cache: dict[str, tuple[float, list[dict[str, str]]]] = {}


async def search_news(query: str, http: httpx.AsyncClient | None = None) -> dict[str, Any]:
    """Latest headlines for a topic; an empty query gives today's top stories (India edition, English)."""
    query = query.strip()[:120]
    hit = _cache.get(query.lower())
    if hit and time.monotonic() - hit[0] < CACHE_S:
        return {"ok": True, "headlines": hit[1]}
    params = {"hl": "en-IN", "gl": "IN", "ceid": "IN:en"}
    url = FEED if query else TOP
    if query:
        params["q"] = query
    own = http is None
    client = http or httpx.AsyncClient(timeout=TIMEOUT_S, follow_redirects=True)
    try:
        r = await client.get(url, params=params)
        if r.status_code == 429:  # rate-limited: one more try after a pause
            await asyncio.sleep(RETRY_WAIT_S)
            r = await client.get(url, params=params)
        r.raise_for_status()
        items = parse(r.text)
    except (httpx.HTTPError, ET.ParseError) as e:
        return {"ok": False, "error": f"could not reach the news feed ({type(e).__name__}); say you couldn't check"}
    finally:
        if own:
            await client.aclose()
    if not items:
        return {"ok": True, "headlines": [], "note": "no headlines found for that; say so, don't guess"}
    _cache[query.lower()] = (time.monotonic(), items)
    return {"ok": True, "headlines": items}
