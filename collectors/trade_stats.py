"""Korea export/import trend collector (FR-09).

Korea Customs Service publishes trade figures on a fixed rhythm — the 1st
(previous month), the 11th (1st–10th) and the 21st (1st–20th) — so the
schedule is computed locally, and the latest coverage comes from a keyless
news RSS search. Optional ECOS / public-data API figures are not wired yet.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta

import feedparser

log = logging.getLogger(__name__)

TRADE_RELEASE_DAYS = (
    (1, "관세청 전월 수출입동향 발표"),
    (11, "관세청 1~10일 수출입 현황"),
    (21, "관세청 1~20일 수출입 현황"),
)

TRADE_RSS_FEEDS = [
    ("Google News - 수출입동향",
     "https://news.google.com/rss/search?q=%EC%88%98%EC%B6%9C%EC%9E%85%EB%8F%99%ED%96%A5+OR+%EA%B4%80%EC%84%B8%EC%B2%AD+%EC%88%98%EC%B6%9C&hl=ko&gl=KR&ceid=KR:ko"),
]

MAX_HEADLINES = 3


def scheduled_trade_events(today: date | None = None, lookahead_days: int = 7) -> list[dict]:
    """Release dates falling within [today, today + lookahead_days], inclusive."""
    today = today or date.today()
    labels = dict(TRADE_RELEASE_DAYS)
    events = []
    for offset in range(max(lookahead_days, -1) + 1):
        target = today + timedelta(days=offset)
        label = labels.get(target.day)
        if label:
            events.append({"date": target.isoformat(), "name": label, "source": "customs_schedule"})
    return events


def fetch(today: date | None = None) -> dict:
    today = today or date.today()
    events = scheduled_trade_events(today)
    headlines: list[dict] = []
    errors: list[str] = []

    for source_name, url in TRADE_RSS_FEEDS:
        if len(headlines) >= MAX_HEADLINES:
            break
        try:
            feed = feedparser.parse(url)
            if feed.bozo and not feed.entries:
                raise feed.bozo_exception or ValueError("feed parse error")
            for entry in feed.entries[: MAX_HEADLINES - len(headlines)]:
                title = (entry.get("title", "") or "").strip()
                if not title:
                    continue
                headlines.append({
                    "title": title,
                    "url": entry.get("link", ""),
                    "published": entry.get("published", ""),
                })
        except Exception as e:
            log.warning("trade RSS %s failed: %s", source_name, e)
            errors.append(f"trade_stats RSS [{source_name}]: {e}")

    return {"date": str(today), "events": events, "headlines": headlines, "errors": errors}
