from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from collectors import trade_stats


def _feed(titles, bozo=False):
    entries = []
    for t in titles:
        e = MagicMock()
        e.get = lambda k, d="", t=t: {"title": t, "link": f"http://n/{t}", "published": "2026-08-09"}.get(k, d)
        entries.append(e)
    feed = MagicMock(entries=entries, bozo=bozo)
    feed.bozo_exception = Exception("parse error") if bozo else None
    return feed


@pytest.mark.parametrize("today,expected", [
    (date(2026, 8, 9), [("2026-08-11", "관세청 1~10일 수출입 현황")]),
    (date(2026, 8, 11), [("2026-08-11", "관세청 1~10일 수출입 현황")]),
    (date(2026, 8, 14), [("2026-08-21", "관세청 1~20일 수출입 현황")]),
    (date(2026, 8, 25), [("2026-09-01", "관세청 전월 수출입동향 발표")]),   # month-end rollover
    (date(2026, 12, 28), [("2027-01-01", "관세청 전월 수출입동향 발표")]),  # year-end rollover
    (date(2026, 8, 2), []),
])
def test_scheduled_trade_events(today, expected):
    events = trade_stats.scheduled_trade_events(today)
    assert [(e["date"], e["name"]) for e in events] == expected
    assert all(e["source"] == "customs_schedule" for e in events)


def test_scheduled_trade_events_lookahead_bounds():
    # The window is inclusive: today + 7 days counts, today + 8 does not.
    assert [e["date"] for e in trade_stats.scheduled_trade_events(date(2026, 8, 4))] == ["2026-08-11"]
    assert trade_stats.scheduled_trade_events(date(2026, 8, 3)) == []
    assert [e["date"] for e in trade_stats.scheduled_trade_events(date(2026, 8, 1), lookahead_days=31)] == [
        "2026-08-01", "2026-08-11", "2026-08-21", "2026-09-01",
    ]
    assert trade_stats.scheduled_trade_events(date(2026, 8, 11), lookahead_days=-1) == []


def test_fetch_collects_up_to_three_headlines():
    with patch("collectors.trade_stats.feedparser.parse", return_value=_feed([f"h{i}" for i in range(5)])):
        result = trade_stats.fetch(today=date(2026, 8, 9))
    assert result["date"] == "2026-08-09"
    assert [h["title"] for h in result["headlines"]] == ["h0", "h1", "h2"]
    assert result["headlines"][0]["url"] == "http://n/h0"
    assert result["errors"] == []


@pytest.mark.parametrize("side_effect,return_value", [
    (ConnectionError("network down"), None),
    (None, _feed([], bozo=True)),
])
def test_trade_stats_records_rss_error_without_raising(side_effect, return_value):
    with patch("collectors.trade_stats.feedparser.parse", side_effect=side_effect, return_value=return_value):
        result = trade_stats.fetch(today=date(2026, 8, 10))
    assert result["headlines"] == []
    assert len(result["errors"]) == 1 and "trade_stats RSS" in result["errors"][0]
    assert [e["date"] for e in result["events"]] == ["2026-08-11"]
