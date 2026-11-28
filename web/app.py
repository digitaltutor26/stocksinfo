from __future__ import annotations

import logging
import subprocess
import sys
from datetime import date
from pathlib import Path
from urllib.parse import quote_plus

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import history
import report
from collectors.trade_stats import scheduled_trade_events
from store import (
    format_symbol_display, load_recipients, load_watchlist, normalize_symbol,
    save_recipients, save_watchlist,
)

log = logging.getLogger(__name__)

app = FastAPI(title="StocksInfo Dashboard")
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


def _redirect(msg: str) -> RedirectResponse:
    return RedirectResponse(f"/?msg={quote_plus(msg)}", status_code=303)


def _snapshot_prices(symbols: list[str]) -> dict:
    """Latest and previous stored closes per symbol, so the dashboard can value
    holdings without a live network call."""
    prices = {}
    for sym in symbols:
        latest = history.get_latest_snapshot_before(sym, "9999-12-31")
        if not latest:
            continue
        prev = history.get_latest_snapshot_before(sym, latest["date"])
        prices[sym] = {
            "last_close": latest.get("last_close"),
            "prev_close": prev.get("last_close") if prev else None,
        }
    return prices


def _portfolio_context() -> dict:
    try:
        holdings = history.get_holdings()
        summary = history.calculate_portfolio_summary(_snapshot_prices([h["symbol"] for h in holdings]))
        return {
            "portfolio_summary": summary,
            "transactions": history.get_transactions(limit=20),
            "dividends": history.get_dividends(limit=20),
        }
    except Exception:
        log.warning("Portfolio data unavailable", exc_info=True)
        return {"portfolio_summary": None, "transactions": [], "dividends": []}


@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, msg: str = ""):
    watchlist = load_watchlist()
    recipients = load_recipients()
    us_stocks, kr_stocks = watchlist.get("us", []), watchlist.get("kr", [])
    portfolio = _portfolio_context()
    shown = set(us_stocks) | set(kr_stocks)
    shown |= {h["symbol"] for h in (portfolio["portfolio_summary"] or {}).get("holdings", [])}
    shown |= {r["symbol"] for r in portfolio["transactions"] + portfolio["dividends"]}
    return templates.TemplateResponse(request, "index.html", {
        "us_stocks": us_stocks,
        "kr_stocks": kr_stocks,
        "emails": recipients.get("emails", []),
        "msg": msg,
        "symbol_names": {sym: format_symbol_display(sym) for sym in shown},
        "metric_guide": report.METRIC_GUIDE,
        "trade_stats": {"events": scheduled_trade_events(), "headlines": [], "errors": []},
        "today": date.today().isoformat(),
        **portfolio,
    })


@app.post("/watchlist/add")
async def add_stock(market: str = Form(...), symbol: str = Form(...)):
    symbol = normalize_symbol(market, symbol)
    if not symbol:
        return RedirectResponse("/?msg=심볼을+입력하세요", status_code=303)
    wl = load_watchlist()
    if symbol not in wl.get(market, []):
        wl.setdefault(market, []).append(symbol)
        save_watchlist(wl)
    return RedirectResponse(f"/?msg={symbol}+추가됨", status_code=303)


@app.post("/watchlist/delete")
async def delete_stock(market: str = Form(...), symbol: str = Form(...)):
    wl = load_watchlist()
    wl[market] = [s for s in wl.get(market, []) if s != symbol]
    save_watchlist(wl)
    return RedirectResponse(f"/?msg={symbol}+삭제됨", status_code=303)


@app.post("/recipients/add")
async def add_recipient(email: str = Form(...)):
    email = email.strip()
    if not email:
        return RedirectResponse("/?msg=이메일을+입력하세요", status_code=303)
    r = load_recipients()
    if email not in r.get("emails", []):
        r.setdefault("emails", []).append(email)
        save_recipients(r)
    return RedirectResponse(f"/?msg={email}+추가됨", status_code=303)


@app.post("/recipients/delete")
async def delete_recipient(email: str = Form(...)):
    r = load_recipients()
    r["emails"] = [e for e in r.get("emails", []) if e != email]
    save_recipients(r)
    return RedirectResponse("/?msg=이메일+삭제됨", status_code=303)


def _parse_amount(raw: str, label: str, required: bool = True) -> float | None:
    raw = (raw or "").replace(",", "").strip()
    if not raw:
        if required:
            raise ValueError(f"{label}을(를) 입력하세요")
        return None
    try:
        return float(raw)
    except ValueError:
        raise ValueError(f"{label}은(는) 숫자여야 합니다") from None


def _parse_date(raw: str) -> str:
    raw = (raw or "").strip()
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError:
        raise ValueError("날짜는 YYYY-MM-DD 형식이어야 합니다") from None


@app.post("/portfolio/transaction")
async def add_transaction(
    trade_date: str = Form(...), market: str = Form("us"), symbol: str = Form(...),
    side: str = Form(...), quantity: str = Form(...), price: str = Form(...),
    fee: str = Form("0"), memo: str = Form(""),
):
    try:
        tx = history.record_transaction(
            _parse_date(trade_date), normalize_symbol(market, symbol), side,
            _parse_amount(quantity, "수량"), _parse_amount(price, "단가"),
            _parse_amount(fee, "수수료", required=False) or 0.0, memo.strip(),
        )
    except ValueError as e:
        return _redirect(f"거래 등록 실패: {e}")
    return _redirect(f"{tx['symbol']} {tx['side']} 거래 등록됨")


@app.post("/portfolio/dividend")
async def add_dividend(
    pay_date: str = Form(...), market: str = Form("us"), symbol: str = Form(...),
    gross_amount: str = Form(...), net_amount: str = Form(""), memo: str = Form(""),
):
    try:
        div = history.record_dividend(
            _parse_date(pay_date), normalize_symbol(market, symbol),
            _parse_amount(gross_amount, "배당금(세전)"),
            net_amount=_parse_amount(net_amount, "배당금(세후)", required=False),
            memo=memo.strip(),
        )
    except ValueError as e:
        return _redirect(f"배당 등록 실패: {e}")
    return _redirect(f"{div['symbol']} 배당 등록됨")


@app.post("/push")
async def push_to_github():
    try:
        subprocess.run(["git", "add", "watchlist.json", "recipients.json"], cwd=ROOT, check=True)
        subprocess.run(["git", "commit", "-m", "Update watchlist/recipients via dashboard"], cwd=ROOT, check=True)
        subprocess.run(["git", "push"], cwd=ROOT, check=True)
        return RedirectResponse("/?msg=GitHub+push+완료", status_code=303)
    except subprocess.CalledProcessError as e:
        return RedirectResponse(f"/?msg=push+실패:+{e}", status_code=303)


@app.post("/run-now")
async def run_now():
    try:
        result = subprocess.run(
            [sys.executable, str(ROOT / "main.py")],
            cwd=ROOT, capture_output=True, text=True, timeout=120
        )
        msg = "리포트+전송+완료" if result.returncode == 0 else f"오류:{result.stderr[-100:]}"
        return RedirectResponse(f"/?msg={msg}", status_code=303)
    except Exception as e:
        return RedirectResponse(f"/?msg=실행+실패:{e}", status_code=303)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("web.app:app", host="0.0.0.0", port=8000, reload=True, app_dir=str(ROOT))
