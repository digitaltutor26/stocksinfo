from __future__ import annotations

import math
from datetime import date

DISCLAIMER = "⚠️ 본 내용은 투자 참고용이며 투자 결정의 책임은 본인에게 있습니다."
RULE = "━" * 30


def group_signals(signals: list[dict]) -> dict:
    grouped = {"red": [], "yellow": []}
    for sig in signals:
        grouped.setdefault(sig["severity"], []).append(sig)
    return grouped


def build_calendar_line(calendar_events: list[str]) -> str:
    if not calendar_events:
        return ""
    return "📅 이번 주  " + " · ".join(calendar_events)


def _is_finite_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def format_position_summary(pos: dict | None, fund: dict | None = None) -> str:
    """One-line position/valuation summary. Values that are not finite numbers
    (yfinance can return "Infinity", NaN, or strings) are skipped, so a bad
    data point never aborts the whole briefing (R-1)."""
    pos = pos or {}
    fund = fund or {}
    if "error" in pos:
        pos = {}
    if "error" in fund:
        fund = {}
    parts = []
    if _is_finite_number(pos.get("week52_pct")):
        parts.append(f"52주 밴드 {pos['week52_pct']:.1f}%")
    if _is_finite_number(pos.get("pct_vs_ma200")):
        parts.append(f"200일선 {pos['pct_vs_ma200']:+.1f}%")
    if _is_finite_number(pos.get("relative_strength_6m_pct")):
        parts.append(f"6M 상대강도 {pos['relative_strength_6m_pct']:+.1f}%p")
    if _is_finite_number(fund.get("trailing_pe")):
        parts.append(f"PER {fund['trailing_pe']:.1f}배")
    return " · ".join(parts)


# ── 지표 해석 가이드 (FR-08) ──────────────────────────────────────────────

METRIC_GUIDE: list[dict[str, str]] = [
    {"key": "week52_pct", "label": "52주 밴드 (%)",
     "desc": "최근 1년 최저가(0%)~최고가(100%) 사이에서 현재 주가의 위치입니다. 80% 이상은 연간 고점 부근, 20% 이하는 연간 저점 부근을 의미합니다."},
    {"key": "pct_vs_ma200", "label": "200일선 이격도 (%)",
     "desc": "장기 추세선인 200일 이동평균선 대비 현재 주가의 괴리율입니다. +는 장기 상승 추세 위, -는 장기 추세선 아래에 있음을 뜻합니다."},
    {"key": "drawdown_from_high_pct", "label": "52주 고점 대비 낙폭 (%)",
     "desc": "최근 1년 최고가 대비 현재 주가가 얼마나 조정을 받았는지 나타냅니다."},
    {"key": "relative_strength_6m_pct", "label": "6M 상대강도 (%p)",
     "desc": "최근 6개월간 벤치마크 지수(미국 S&P500, 한국 KOSPI) 대비 초과수익률입니다. +면 시장 대비 강세, -면 약세입니다."},
    {"key": "trailing_pe", "label": "PER 및 자체 밴드",
     "desc": "주가수익비율(PER)과 최근 2년 평균 PER ±1표준편차 밴드 대비 위치로, 역사적 고평가/저평가 구간을 판별합니다."},
    {"key": "volume_ratio", "label": "거래량 배수",
     "desc": "최근 20거래일 평균 거래량 대비 당일 거래량 비율입니다. 2.0배 이상이면 수급 급변 신호로 탐지됩니다."},
]


def format_metric_guide() -> str:
    lines = ["─── 💡 지표 읽는 법 " + "─" * 14]
    lines += [f"• {m['label']}: {m['desc']}" for m in METRIC_GUIDE]
    return "\n".join(lines)


# ── 포트폴리오 요약 (FR-07) ───────────────────────────────────────────────

def _fmt_krw(value: float, signed: bool = False) -> str:
    v = round(value)
    return f"{v:+,}원" if signed else f"{v:,}원"


def _fmt_money(value: float, currency: str, signed: bool = False) -> str:
    if currency == "KRW":
        return _fmt_krw(value, signed)
    sign = ("+" if value >= 0 else "-") if signed else ("-" if value < 0 else "")
    return f"{sign}${abs(value):,.2f}"


def _fmt_qty(qty: float) -> str:
    return f"{qty:,.0f}" if float(qty).is_integer() else f"{qty:,.4f}".rstrip("0").rstrip(".")


def format_portfolio_section(portfolio_summary: dict | None) -> str:
    if not portfolio_summary or not portfolio_summary.get("holdings"):
        return ""
    ps = portfolio_summary
    rate = f"{ps.get('usdkrw_rate', 0):,.2f}".rstrip("0").rstrip(".")
    lines = [
        f"💼 내 포트폴리오 요약 (환율 {rate}원 기준)",
        f"  총 평가액 {_fmt_krw(ps['total_value_krw'])}"
        f" · 미실현 {_fmt_krw(ps['total_unrealized_pnl_krw'], signed=True)} ({ps['total_unrealized_pnl_pct']:+.2f}%)"
        f" · 일일변화 {_fmt_krw(ps['total_daily_delta_krw'], signed=True)}",
        f"  누적 실현손익 {_fmt_krw(ps['total_realized_pnl_krw'], signed=True)}"
        f" · 누적 배당(세후) {_fmt_krw(ps['total_dividends_net_krw'])}",
    ]
    for h in ps["holdings"]:
        cur = h["currency"]
        lines.append(
            f"  • {h['display_name']}: {_fmt_qty(h['quantity'])}주"
            f" · 평단 {_fmt_money(h['avg_buy_price'], cur)} → 현재 {_fmt_money(h['last_close'], cur)}"
            f" ({h['unrealized_pnl_pct']:+.2f}% / 일일 {_fmt_money(h['daily_pnl_delta'], cur, signed=True)})"
        )
    return "\n".join(lines)


# ── 수출입 동향 (FR-09) ───────────────────────────────────────────────────

_WEEKDAY_KR = ["월", "화", "수", "목", "금", "토", "일"]


def format_trade_section(trade_data: dict | None) -> str:
    events = (trade_data or {}).get("events") or []
    headlines = (trade_data or {}).get("headlines") or []
    if not events and not headlines:
        return ""
    lines = ["📦 수출입 동향"]
    for ev in events:
        try:
            d = date.fromisoformat(ev["date"])
            when = f"{d.month:02d}-{d.day:02d}({_WEEKDAY_KR[d.weekday()]})"
        except (KeyError, TypeError, ValueError):
            when = str(ev.get("date", ""))
        lines.append(f"  일정 {when} {ev.get('name', '')}".rstrip())
    for hl in headlines:
        if hl.get("title"):
            lines.append(f"  • {hl['title']}")
    return "\n".join(lines)


def build_header(
    signals: list[dict], watchlist_symbols: list[str], today: str,
    watchlist: dict | None = None, fundamentals: dict | None = None,
) -> str:
    """Deterministic traffic-light block: numbers come straight from the rule
    engine, not the LLM, so this section can never contain an invented figure.
    """
    grouped = group_signals(signals)
    flagged = {s["symbol"] for s in signals}
    normal = [s for s in watchlist_symbols if s not in flagged]

    lines = [RULE, f"📊 {today}   신호 {len(signals)}건", RULE, ""]

    if grouped["red"]:
        lines.append(f"🔴 확인 필요 ({len(grouped['red'])})")
        for s in grouped["red"]:
            lines.append(f"  {s['symbol']:<8}{s['message']}")
            summary = format_position_summary(
                (watchlist or {}).get(s["symbol"]),
                (fundamentals or {}).get(s["symbol"]),
            )
            if summary:
                lines.append(f"    └ {summary}")
        lines.append("")

    if grouped["yellow"]:
        lines.append(f"🟡 관찰 ({len(grouped['yellow'])})")
        for s in grouped["yellow"]:
            lines.append(f"  {s['symbol']:<8}{s['message']}")
            summary = format_position_summary(
                (watchlist or {}).get(s["symbol"]),
                (fundamentals or {}).get(s["symbol"]),
            )
            if summary:
                lines.append(f"    └ {summary}")
        lines.append("")

    if normal:
        lines.append(f"⚪ 정상 범위 ({len(normal)})")
        lines.append("  " + " · ".join(normal))
        lines.append("")

    return "\n".join(lines).rstrip()


def build_no_signal_report(watchlist_symbols: list[str], today: str, calendar_events: list[str],
                           portfolio_summary: dict | None = None, trade_data: dict | None = None,
                           include_guide: bool = False) -> str:
    """Zero signals -> one line, no LLM call. Cost 0, and a quiet day reads as
    genuinely quiet instead of a forced five-section report with nothing to say.
    """
    parts = [
        RULE,
        f"📊 {today}   신호 0건",
        RULE,
        "",
        "오늘은 관심종목에 특이사항이 없습니다.",
    ]
    if watchlist_symbols:
        parts.append("⚪ " + " · ".join(watchlist_symbols))

    portfolio = format_portfolio_section(portfolio_summary)
    if portfolio:
        parts += ["", portfolio]

    cal_line = build_calendar_line(calendar_events)
    if cal_line:
        parts += ["", cal_line]

    trade = format_trade_section(trade_data)
    if trade:
        parts += ["", trade]

    if include_guide:
        parts += ["", format_metric_guide()]

    parts += ["", DISCLAIMER]
    return "\n".join(parts)


def build_report(signals: list[dict], watchlist_symbols: list[str], today: str,
                  calendar_events: list[str], detail_text: str = "",
                  watchlist: dict | None = None, fundamentals: dict | None = None,
                  portfolio_summary: dict | None = None, trade_data: dict | None = None,
                  include_guide: bool = False) -> str:
    parts = [build_header(signals, watchlist_symbols, today, watchlist, fundamentals)]

    portfolio = format_portfolio_section(portfolio_summary)
    if portfolio:
        parts += ["", portfolio]

    cal_line = build_calendar_line(calendar_events)
    if cal_line:
        parts += ["", cal_line]

    trade = format_trade_section(trade_data)
    if trade:
        parts += ["", trade]

    if detail_text:
        parts += ["", "─── 상세 " + "─" * 20, detail_text]

    if include_guide:
        parts += ["", format_metric_guide()]

    parts += ["", DISCLAIMER]
    return "\n".join(parts)
