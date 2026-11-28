from __future__ import annotations

import math
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from store import KR_SUFFIXES, format_symbol_display, get_symbol_name

BASE = Path(__file__).parent
DB_FILE = BASE / "stocksinfo.db"

_COLUMNS = ["date", "symbol", "last_close", "trailing_pe", "target_mean_price", "volume"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS daily_snapshot (
    date TEXT NOT NULL,
    symbol TEXT NOT NULL,
    last_close REAL,
    trailing_pe REAL,
    target_mean_price REAL,
    volume INTEGER,
    PRIMARY KEY (date, symbol)
);

CREATE TABLE IF NOT EXISTS portfolio_holdings (
    symbol TEXT PRIMARY KEY,
    name TEXT,
    market TEXT NOT NULL DEFAULT 'us',
    currency TEXT NOT NULL DEFAULT 'USD',
    quantity REAL NOT NULL DEFAULT 0,
    avg_buy_price REAL NOT NULL DEFAULT 0,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trade_date TEXT NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    quantity REAL NOT NULL,
    price REAL NOT NULL,
    fee REAL NOT NULL DEFAULT 0,
    realized_pnl REAL NOT NULL DEFAULT 0,
    memo TEXT
);

CREATE TABLE IF NOT EXISTS dividend_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pay_date TEXT NOT NULL,
    symbol TEXT NOT NULL,
    currency TEXT NOT NULL,
    gross_amount REAL NOT NULL,
    net_amount REAL NOT NULL,
    memo TEXT
);
"""


@contextmanager
def _connect():
    conn = sqlite3.connect(DB_FILE)
    try:
        conn.executescript(SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def _row_to_dict(row) -> dict:
    return dict(zip(_COLUMNS, row))


def save_snapshot(date: str, symbol: str, metrics: dict):
    """Upsert today's daily_snapshot row for a symbol.

    This is the memory Axis B (signal detection) and the valuation-band /
    analyst-target signals in signals.py rely on — without it every run
    starts from zero and "what changed since yesterday" is unanswerable.
    """
    with _connect() as conn:
        conn.execute(
            """INSERT INTO daily_snapshot (date, symbol, last_close, trailing_pe, target_mean_price, volume)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(date, symbol) DO UPDATE SET
                 last_close=excluded.last_close,
                 trailing_pe=excluded.trailing_pe,
                 target_mean_price=excluded.target_mean_price,
                 volume=excluded.volume""",
            (
                date,
                symbol,
                metrics.get("last_close"),
                metrics.get("trailing_pe"),
                metrics.get("target_mean_price"),
                metrics.get("volume"),
            ),
        )


def get_snapshot(symbol: str, date: str) -> dict | None:
    with _connect() as conn:
        row = conn.execute(
            f"SELECT {', '.join(_COLUMNS)} FROM daily_snapshot WHERE symbol = ? AND date = ?",
            (symbol, date),
        ).fetchone()
    return _row_to_dict(row) if row else None


def get_snapshots_since(symbol: str, since_date: str) -> list[dict]:
    """All snapshots for a symbol on/after since_date, oldest first."""
    with _connect() as conn:
        rows = conn.execute(
            f"SELECT {', '.join(_COLUMNS)} FROM daily_snapshot "
            "WHERE symbol = ? AND date >= ? ORDER BY date ASC",
            (symbol, since_date),
        ).fetchall()
    return [_row_to_dict(r) for r in rows]


def get_latest_snapshot_before(symbol: str, before_date: str) -> dict | None:
    with _connect() as conn:
        row = conn.execute(
            f"SELECT {', '.join(_COLUMNS)} FROM daily_snapshot "
            "WHERE symbol = ? AND date < ? ORDER BY date DESC LIMIT 1",
            (symbol, before_date),
        ).fetchone()
    return _row_to_dict(row) if row else None


# ── 포트폴리오 · 거래 원장 · 배당 (FR-07) ─────────────────────────────────

DIVIDEND_TAX_RATES = {"KRW": 0.154, "USD": 0.15}
DEFAULT_USDKRW_RATE = 1350.0

_HOLDING_COLUMNS = ["symbol", "name", "market", "currency", "quantity", "avg_buy_price", "updated_at"]
_TX_COLUMNS = ["id", "trade_date", "symbol", "side", "quantity", "price", "fee", "realized_pnl", "memo"]
_DIV_COLUMNS = ["id", "pay_date", "symbol", "currency", "gross_amount", "net_amount", "memo"]


def _is_finite_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _market_and_currency(symbol: str) -> tuple[str, str]:
    return ("kr", "KRW") if symbol.endswith(KR_SUFFIXES) else ("us", "USD")


def _clean_symbol(symbol: str) -> str:
    sym = (symbol or "").strip().upper()
    if not sym:
        raise ValueError("종목 심볼이 비어 있습니다")
    return sym


def record_transaction(trade_date: str, symbol: str, side: str, quantity: float, price: float,
                       fee: float = 0.0, memo: str = "") -> dict:
    """Append a BUY/SELL to the ledger and update the holding in one DB transaction.

    BUY folds the fee into the moving-average cost; SELL realizes
    (price - avg) * qty - fee. Overselling raises before anything is written.
    """
    symbol = _clean_symbol(symbol)
    side = (side or "").strip().upper()
    if side not in ("BUY", "SELL"):
        raise ValueError("거래 구분은 BUY 또는 SELL만 허용됩니다")
    for label, value in (("수량", quantity), ("단가", price), ("수수료", fee)):
        if not _is_finite_number(value):
            raise ValueError(f"{label}은(는) 유한한 숫자여야 합니다")
    if quantity <= 0:
        raise ValueError("수량은 0보다 커야 합니다")
    if price < 0 or fee < 0:
        raise ValueError("단가와 수수료는 0 이상이어야 합니다")

    market, currency = _market_and_currency(symbol)
    with _connect() as conn:
        row = conn.execute(
            "SELECT quantity, avg_buy_price FROM portfolio_holdings WHERE symbol = ?", (symbol,)
        ).fetchone()
        old_qty, old_avg = (row[0], row[1]) if row else (0.0, 0.0)

        if side == "BUY":
            new_qty = old_qty + quantity
            new_avg = ((old_qty * old_avg) + (quantity * price) + fee) / new_qty
            realized_pnl = 0.0
        else:
            if quantity > old_qty + 1e-9:
                raise ValueError("보유 수량 초과 매도 불가")
            realized_pnl = round((price - old_avg) * quantity - fee, 2)
            new_qty = old_qty - quantity
            if abs(new_qty) < 1e-9:
                new_qty = 0.0
            new_avg = old_avg if new_qty > 0 else 0.0

        cur = conn.execute(
            "INSERT INTO transactions (trade_date, symbol, side, quantity, price, fee, realized_pnl, memo) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (trade_date, symbol, side, quantity, price, fee, realized_pnl, memo),
        )
        conn.execute(
            """INSERT INTO portfolio_holdings (symbol, name, market, currency, quantity, avg_buy_price, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(symbol) DO UPDATE SET
                 quantity=excluded.quantity,
                 avg_buy_price=excluded.avg_buy_price,
                 updated_at=excluded.updated_at""",
            (symbol, get_symbol_name(symbol), market, currency, new_qty, new_avg,
             datetime.now().isoformat(timespec="seconds")),
        )
        tx_id = cur.lastrowid

    return {
        "id": tx_id, "trade_date": trade_date, "symbol": symbol, "side": side,
        "quantity": quantity, "price": price, "fee": fee,
        "realized_pnl": realized_pnl, "memo": memo,
    }


def get_holdings(only_positive: bool = True) -> list[dict]:
    query = f"SELECT {', '.join(_HOLDING_COLUMNS)} FROM portfolio_holdings"
    if only_positive:
        query += " WHERE quantity > 0"
    query += " ORDER BY symbol ASC"
    with _connect() as conn:
        rows = conn.execute(query).fetchall()
    return [dict(zip(_HOLDING_COLUMNS, r)) for r in rows]


def get_transactions(symbol: str | None = None, limit: int = 50) -> list[dict]:
    if limit <= 0:
        return []
    query = f"SELECT {', '.join(_TX_COLUMNS)} FROM transactions"
    params: list = []
    if symbol:
        query += " WHERE symbol = ?"
        params.append(symbol.strip().upper())
    query += " ORDER BY trade_date DESC, id DESC LIMIT ?"
    params.append(limit)
    with _connect() as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(zip(_TX_COLUMNS, r)) for r in rows]


def record_dividend(pay_date: str, symbol: str, gross_amount: float, currency: str | None = None,
                    net_amount: float | None = None, memo: str = "") -> dict:
    """Record a dividend. Without an explicit net amount the after-tax value is
    estimated with the standard withholding rate (KRW 15.4%, USD 15%)."""
    symbol = _clean_symbol(symbol)
    if not _is_finite_number(gross_amount) or gross_amount <= 0:
        raise ValueError("배당금(세전)은 0보다 커야 합니다")
    currency = (currency or _market_and_currency(symbol)[1]).strip().upper()
    if net_amount is None:
        tax_rate = DIVIDEND_TAX_RATES.get(currency, 0.0)
        net_amount = round(gross_amount * (1 - tax_rate), 2)
    elif not _is_finite_number(net_amount) or net_amount < 0:
        raise ValueError("배당금(세후)은 0 이상이어야 합니다")

    with _connect() as conn:
        cur = conn.execute(
            "INSERT INTO dividend_records (pay_date, symbol, currency, gross_amount, net_amount, memo) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (pay_date, symbol, currency, gross_amount, net_amount, memo),
        )
        div_id = cur.lastrowid

    return {
        "id": div_id, "pay_date": pay_date, "symbol": symbol, "currency": currency,
        "gross_amount": gross_amount, "net_amount": net_amount, "memo": memo,
    }


def get_dividends(symbol: str | None = None, limit: int = 50) -> list[dict]:
    if limit <= 0:
        return []
    query = f"SELECT {', '.join(_DIV_COLUMNS)} FROM dividend_records"
    params: list = []
    if symbol:
        query += " WHERE symbol = ?"
        params.append(symbol.strip().upper())
    query += " ORDER BY pay_date DESC, id DESC LIMIT ?"
    params.append(limit)
    with _connect() as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(zip(_DIV_COLUMNS, r)) for r in rows]


def calculate_portfolio_summary(watchlist_data: dict | None = None, fundamentals_data: dict | None = None,
                                usdkrw_rate: float = DEFAULT_USDKRW_RATE) -> dict:
    """Combine holdings with today's prices into per-holding PnL and KRW totals.

    A holding without a usable price (collector error, missing symbol, NaN)
    falls back to its average cost, so its PnL reads 0 instead of crashing.
    ``fundamentals_data`` is accepted for interface symmetry and not used yet.
    """
    if not _is_finite_number(usdkrw_rate) or usdkrw_rate <= 0:
        usdkrw_rate = DEFAULT_USDKRW_RATE

    def to_krw(amount: float, currency: str) -> float:
        return amount * usdkrw_rate if currency == "USD" else amount

    holdings_out = []
    total_value = total_cost = total_daily = 0.0
    for h in get_holdings(only_positive=True):
        sym, currency = h["symbol"], h["currency"]
        qty, avg_price = h["quantity"], h["avg_buy_price"]
        pos = (watchlist_data or {}).get(sym) or {}
        if "error" in pos:
            pos = {}
        last_close = pos.get("last_close")
        prev_close = pos.get("prev_close")
        has_price = _is_finite_number(last_close) and last_close > 0
        curr_price = last_close if has_price else avg_price

        market_val = curr_price * qty
        cost_basis = avg_price * qty
        unrealized_pnl = market_val - cost_basis
        unrealized_pnl_pct = (unrealized_pnl / cost_basis * 100) if cost_basis > 0 else 0.0
        daily_delta = ((last_close - prev_close) * qty
                       if has_price and _is_finite_number(prev_close) and prev_close > 0 else 0.0)

        holdings_out.append({
            "symbol": sym,
            "display_name": format_symbol_display(sym),
            "currency": currency,
            "quantity": qty,
            "avg_buy_price": round(avg_price, 2),
            "last_close": curr_price,
            "market_value": round(market_val, 2),
            "cost_basis": round(cost_basis, 2),
            "unrealized_pnl": round(unrealized_pnl, 2),
            "unrealized_pnl_pct": round(unrealized_pnl_pct, 2),
            "daily_pnl_delta": round(daily_delta, 2),
        })
        total_value += to_krw(market_val, currency)
        total_cost += to_krw(cost_basis, currency)
        total_daily += to_krw(daily_delta, currency)

    with _connect() as conn:
        tx_rows = conn.execute("SELECT symbol, realized_pnl FROM transactions").fetchall()
        div_rows = conn.execute("SELECT currency, gross_amount, net_amount FROM dividend_records").fetchall()
    total_realized = sum(to_krw(pnl, _market_and_currency(sym)[1]) for sym, pnl in tx_rows)
    total_div_gross = sum(to_krw(gross, cur) for cur, gross, _ in div_rows)
    total_div_net = sum(to_krw(net, cur) for cur, _, net in div_rows)

    total_unrealized = total_value - total_cost
    total_unrealized_pct = (total_unrealized / total_cost * 100) if total_cost > 0 else 0.0
    return {
        "holdings": holdings_out,
        "total_value_krw": round(total_value),
        "total_cost_krw": round(total_cost),
        "total_unrealized_pnl_krw": round(total_unrealized),
        "total_unrealized_pnl_pct": round(total_unrealized_pct, 2),
        "total_daily_delta_krw": round(total_daily),
        "total_realized_pnl_krw": round(total_realized),
        "total_dividends_gross_krw": round(total_div_gross),
        "total_dividends_net_krw": round(total_div_net),
        "usdkrw_rate": usdkrw_rate,
    }
