"""USD/KRW rate for converting US holdings into KRW totals (FR-07)."""
from __future__ import annotations

import math

import yfinance as yf


def fetch_usdkrw() -> float | None:
    """Latest KRW=X close, or None when it is unavailable or not a sane number."""
    hist = yf.Ticker("KRW=X").history(period="5d")
    closes = hist["Close"].dropna() if "Close" in hist else []
    if len(closes) == 0:
        return None
    rate = float(closes.iloc[-1])
    return rate if math.isfinite(rate) and rate > 0 else None
