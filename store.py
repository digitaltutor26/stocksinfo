from __future__ import annotations

import json
from pathlib import Path

BASE = Path(__file__).parent
WATCHLIST_FILE = BASE / "watchlist.json"
RECIPIENTS_FILE = BASE / "recipients.json"

_DEFAULT_WATCHLIST = {"us": ["NVDA", "AAPL", "TSLA"], "kr": ["005930.KS", "000660.KS"]}
_DEFAULT_RECIPIENTS = {"emails": []}


def load_watchlist() -> dict:
    if not WATCHLIST_FILE.exists():
        save_watchlist(_DEFAULT_WATCHLIST)
    return json.loads(WATCHLIST_FILE.read_text(encoding="utf-8"))


def save_watchlist(data: dict):
    WATCHLIST_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_recipients() -> dict:
    if not RECIPIENTS_FILE.exists():
        save_recipients(_DEFAULT_RECIPIENTS)
    return json.loads(RECIPIENTS_FILE.read_text(encoding="utf-8"))


def save_recipients(data: dict):
    RECIPIENTS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


# ── 종목코드 정규화 및 종목명 매핑 (FR-06) ─────────────────────────────────

KR_SUFFIXES = (".KS", ".KQ")

DEFAULT_SYMBOL_NAMES = {
    "NVDA": "NVIDIA",
    "AAPL": "Apple",
    "TSLA": "Tesla",
    "MSFT": "Microsoft",
    "GOOGL": "Alphabet",
    "AMZN": "Amazon",
    "META": "Meta",
    "005930.KS": "삼성전자",
    "000660.KS": "SK하이닉스",
    "035420.KS": "NAVER",
    "005380.KS": "현대차",
    "069500.KS": "KODEX 200",
    "105560.KS": "KODEX 삼성그룹",
    "122630.KS": "KODEX 레버리지",
}


def normalize_symbol(market: str, raw: str) -> str:
    """Normalize user input: tickers are upper-cased, and a bare 6-digit Korean
    code (e.g. "005930") becomes the yfinance symbol "005930.KS".

    KOSDAQ codes cannot be told apart from KOSPI codes offline, so a bare code
    always maps to .KS; enter "XXXXXX.KQ" explicitly for KOSDAQ listings.
    """
    sym = (raw or "").strip().upper()
    if not sym:
        return ""
    if market == "kr" and sym.isdigit() and len(sym) == 6:
        return f"{sym}.KS"
    return sym


def get_symbol_name(symbol: str, custom_names: dict | None = None) -> str | None:
    return (custom_names or {}).get(symbol) or DEFAULT_SYMBOL_NAMES.get(symbol)


def format_symbol_display(symbol: str, custom_names: dict | None = None) -> str:
    name = get_symbol_name(symbol, custom_names)
    return f"{name} ({symbol})" if name else symbol
