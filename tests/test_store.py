import json
import pytest
from pathlib import Path
from unittest.mock import patch


def test_load_watchlist_creates_default(tmp_path, monkeypatch):
    monkeypatch.setattr("store.WATCHLIST_FILE", tmp_path / "watchlist.json")
    monkeypatch.setattr("store.RECIPIENTS_FILE", tmp_path / "recipients.json")
    from store import load_watchlist
    wl = load_watchlist()
    assert "us" in wl
    assert "kr" in wl
    assert isinstance(wl["us"], list)


def test_save_and_load_watchlist(tmp_path, monkeypatch):
    monkeypatch.setattr("store.WATCHLIST_FILE", tmp_path / "watchlist.json")
    monkeypatch.setattr("store.RECIPIENTS_FILE", tmp_path / "recipients.json")
    from store import save_watchlist, load_watchlist
    data = {"us": ["NVDA", "AAPL"], "kr": ["005930.KS"]}
    save_watchlist(data)
    assert load_watchlist() == data


def test_load_recipients_creates_default(tmp_path, monkeypatch):
    monkeypatch.setattr("store.WATCHLIST_FILE", tmp_path / "watchlist.json")
    monkeypatch.setattr("store.RECIPIENTS_FILE", tmp_path / "recipients.json")
    from store import load_recipients
    r = load_recipients()
    assert "emails" in r
    assert isinstance(r["emails"], list)


def test_save_and_load_recipients(tmp_path, monkeypatch):
    monkeypatch.setattr("store.WATCHLIST_FILE", tmp_path / "watchlist.json")
    monkeypatch.setattr("store.RECIPIENTS_FILE", tmp_path / "recipients.json")
    from store import save_recipients, load_recipients
    data = {"emails": ["a@test.com", "b@test.com"]}
    save_recipients(data)
    assert load_recipients() == data


def test_normalize_kr_6digit_code_and_display_name():
    from store import format_symbol_display, normalize_symbol
    sym = normalize_symbol("kr", "005930")
    assert sym == "005930.KS"
    assert format_symbol_display(sym) == "삼성전자 (005930.KS)"
    assert format_symbol_display("NVDA") == "NVIDIA (NVDA)"


@pytest.mark.parametrize("market,raw,expected", [
    ("kr", " 000660 ", "000660.KS"),
    ("kr", "035720.kq", "035720.KQ"),
    ("kr", "005930.KS", "005930.KS"),
    ("kr", "12345", "12345"),          # not 6 digits -> left as typed
    ("us", "005930", "005930"),        # only the KR market gets the suffix
    ("us", " aapl ", "AAPL"),
    ("us", "   ", ""),
    ("us", None, ""),
])
def test_normalize_symbol_cases(market, raw, expected):
    from store import normalize_symbol
    assert normalize_symbol(market, raw) == expected


def test_symbol_name_lookup_prefers_custom_and_falls_back_to_symbol():
    from store import format_symbol_display, get_symbol_name
    assert get_symbol_name("UNKNOWN") is None
    assert format_symbol_display("UNKNOWN") == "UNKNOWN"
    assert format_symbol_display("NVDA", {"NVDA": "엔비디아"}) == "엔비디아 (NVDA)"
