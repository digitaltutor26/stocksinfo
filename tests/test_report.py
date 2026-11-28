import report


def _sig(symbol, severity, message="테스트 신호"):
    return {"symbol": symbol, "severity": severity, "type": "x", "message": message}


def test_build_no_signal_report_is_short_and_has_no_detail_section():
    text = report.build_no_signal_report(["NVDA", "AAPL"], "2026-08-02", [])
    assert "신호 0건" in text
    assert "상세" not in text
    assert "NVDA" in text and "AAPL" in text


def test_build_header_groups_by_severity():
    signals = [_sig("NVDA", "red", "200일선 하향 이탈"), _sig("AAPL", "yellow", "PER 밴드 상단")]
    header = report.build_header(signals, ["NVDA", "AAPL", "TSLA"], "2026-08-02")
    assert "🔴 확인 필요 (1)" in header
    assert "🟡 관찰 (1)" in header
    assert "⚪ 정상 범위 (1)" in header
    assert "TSLA" in header
    assert "신호 2건" in header


def test_build_header_omits_empty_groups():
    header = report.build_header([], ["NVDA"], "2026-08-02")
    assert "🔴" not in header
    assert "🟡" not in header
    assert "⚪ 정상 범위 (1)" in header


def test_build_report_includes_calendar_and_detail():
    signals = [_sig("NVDA", "yellow")]
    text = report.build_report(signals, ["NVDA"], "2026-08-02", ["NVDA 실적(수)"], detail_text="NVDA — 해설")
    assert "📅 이번 주  NVDA 실적(수)" in text
    assert "상세" in text
    assert "NVDA — 해설" in text
    assert "투자 참고용" in text


def test_build_report_without_detail_has_no_detail_section():
    signals = [_sig("NVDA", "yellow")]
    text = report.build_report(signals, ["NVDA"], "2026-08-02", [])
    assert "상세" not in text


def test_format_position_summary_all_fields():
    assert report.format_position_summary(
        {"week52_pct": 22.5, "pct_vs_ma200": -12.34, "relative_strength_6m_pct": 4.56},
        {"trailing_pe": 19.84},
    ) == "52주 밴드 22.5% · 200일선 -12.3% · 6M 상대강도 +4.6%p · PER 19.8배"


def test_format_position_summary_omits_none_fields():
    assert report.format_position_summary(
        {"week52_pct": 50.0, "pct_vs_ma200": None, "relative_strength_6m_pct": None},
        {"trailing_pe": None},
    ) == "52주 밴드 50.0%"


def test_format_position_summary_returns_empty_on_error_or_empty():
    for pos, fund in [(None, None), ({}, {}),
                      ({"error": "timeout", "week52_pct": 88}, {"error": "404", "trailing_pe": 30})]:
        assert report.format_position_summary(pos, fund) == ""
        header = report.build_header(
            [_sig("NVDA", "yellow")], ["NVDA"], "2026-08-02",
            watchlist={"NVDA": pos}, fundamentals={"NVDA": fund},
        )
        assert "└" not in header


def test_format_position_summary_zero_and_independent_sources():
    assert report.format_position_summary(
        {"week52_pct": 0, "pct_vs_ma200": 0, "relative_strength_6m_pct": 0},
        {"trailing_pe": 0},
    ) == "52주 밴드 0.0% · 200일선 +0.0% · 6M 상대강도 +0.0%p · PER 0.0배"
    assert report.format_position_summary({"error": "timeout"}, {"trailing_pe": 20}) == "PER 20.0배"
    assert report.format_position_summary({"week52_pct": 50}, {"error": "timeout"}) == "52주 밴드 50.0%"


def test_build_report_includes_position_summary_line():
    text = report.build_report(
        [_sig("NVDA", "yellow")], ["NVDA"], "2026-08-02", [], detail_text="해설",
        watchlist={"NVDA": {"week52_pct": 88.0, "pct_vs_ma200": 14.2, "relative_strength_6m_pct": -3.5}},
        fundamentals={"NVDA": {"trailing_pe": 28.5}},
    )
    assert "  NVDA    테스트 신호\n    └ 52주 밴드 88.0% · 200일선 +14.2% · 6M 상대강도 -3.5%p · PER 28.5배" in text


def test_build_header_includes_summary_after_red_and_yellow_signals():
    signals = [_sig("NVDA", "red"), _sig("AAPL", "yellow")]
    text = report.build_header(
        signals, ["NVDA", "AAPL"], "2026-08-02",
        watchlist={"NVDA": {"week52_pct": 20}}, fundamentals={"AAPL": {"trailing_pe": 30}},
    )
    assert "  NVDA    테스트 신호\n    └ 52주 밴드 20.0%" in text
    assert "  AAPL    테스트 신호\n    └ PER 30.0배" in text


def test_report_calls_without_context_preserve_output():
    signals = [_sig("NVDA", "yellow")]
    header = report.build_header(signals, ["NVDA"], "2026-08-02")
    assert header == "\n".join([
        report.RULE, "📊 2026-08-02   신호 1건", report.RULE, "",
        "🟡 관찰 (1)", "  NVDA    테스트 신호",
    ])
    for context in [None, {}, {"NVDA": {"last_close": 100}}]:
        assert report.build_header(signals, ["NVDA"], "2026-08-02", context, {}) == header
        assert report.build_report(signals, ["NVDA"], "2026-08-02", [], "해설", context, {}) == (
            header + "\n\n─── 상세 " + "─" * 20 + "\n해설\n\n" + report.DISCLAIMER
        )


# ── R-1 수치 안전성 ───────────────────────────────────────────────────────

def test_format_position_summary_skips_non_numeric_values():
    assert report.format_position_summary(
        {"week52_pct": 75.0, "pct_vs_ma200": float("nan")}, {"trailing_pe": "Infinity"},
    ) == "52주 밴드 75.0%"
    assert report.format_position_summary({"week52_pct": 80.0}, {"trailing_pe": float("nan")}) == "52주 밴드 80.0%"
    assert report.format_position_summary(
        {"week52_pct": float("inf"), "pct_vs_ma200": "abc", "relative_strength_6m_pct": True},
        {"trailing_pe": float("-inf")},
    ) == ""


def test_build_report_survives_infinity_pe():
    text = report.build_report([_sig("NVDA", "yellow")], ["NVDA"], "2026-08-02", [],
                               watchlist={"NVDA": {"week52_pct": 50.0}},
                               fundamentals={"NVDA": {"trailing_pe": "Infinity"}})
    assert "└ 52주 밴드 50.0%" in text


# ── 지표 가이드 · 포트폴리오 · 수출입 섹션 ───────────────────────────────

def test_dashboard_and_report_render_metric_guide():
    assert [m["key"] for m in report.METRIC_GUIDE] == [
        "week52_pct", "pct_vs_ma200", "drawdown_from_high_pct",
        "relative_strength_6m_pct", "trailing_pe", "volume_ratio",
    ]
    text = report.build_report([_sig("NVDA", "yellow")], ["NVDA"], "2026-08-02", [], include_guide=True)
    assert "💡 지표 읽는 법" in text
    for label in ("52주 밴드", "200일선 이격도", "6M 상대강도"):
        assert label in text
    assert text.index("💡 지표 읽는 법") < text.index(report.DISCLAIMER)
    assert "💡" in report.build_no_signal_report([], "2026-08-02", [], include_guide=True)
    assert "💡" not in report.build_report([_sig("NVDA", "yellow")], ["NVDA"], "2026-08-02", [])


def _portfolio(**overrides):
    base = {
        "holdings": [{
            "symbol": "NVDA", "display_name": "NVIDIA (NVDA)", "currency": "USD", "quantity": 10.0,
            "avg_buy_price": 100.0, "last_close": 120.0, "market_value": 1200.0, "cost_basis": 1000.0,
            "unrealized_pnl": 200.0, "unrealized_pnl_pct": 20.0, "daily_pnl_delta": 50.0,
        }, {
            "symbol": "005930.KS", "display_name": "삼성전자 (005930.KS)", "currency": "KRW", "quantity": 100.0,
            "avg_buy_price": 70000.0, "last_close": 68000.0, "market_value": 6800000.0, "cost_basis": 7000000.0,
            "unrealized_pnl": -200000.0, "unrealized_pnl_pct": -2.86, "daily_pnl_delta": -10000.0,
        }],
        "total_value_krw": 15_200_000, "total_cost_krw": 14_000_000,
        "total_unrealized_pnl_krw": 1_200_000, "total_unrealized_pnl_pct": 8.57,
        "total_daily_delta_krw": 150_000, "total_realized_pnl_krw": 300_000,
        "total_dividends_gross_krw": 100_000, "total_dividends_net_krw": 85_000, "usdkrw_rate": 1350.0,
    }
    base.update(overrides)
    return base


def test_format_portfolio_section_matches_spec_format():
    text = report.format_portfolio_section(_portfolio())
    assert text.splitlines() == [
        "💼 내 포트폴리오 요약 (환율 1,350원 기준)",
        "  총 평가액 15,200,000원 · 미실현 +1,200,000원 (+8.57%) · 일일변화 +150,000원",
        "  누적 실현손익 +300,000원 · 누적 배당(세후) 85,000원",
        "  • NVIDIA (NVDA): 10주 · 평단 $100.00 → 현재 $120.00 (+20.00% / 일일 +$50.00)",
        "  • 삼성전자 (005930.KS): 100주 · 평단 70,000원 → 현재 68,000원 (-2.86% / 일일 -10,000원)",
    ]


def test_portfolio_section_placement_and_empty_cases():
    assert report.format_portfolio_section(None) == ""
    assert report.format_portfolio_section(_portfolio(holdings=[])) == ""
    text = report.build_report([_sig("NVDA", "yellow")], ["NVDA"], "2026-08-02", ["CPI(수)"],
                               portfolio_summary=_portfolio())
    assert text.index("🟡 관찰") < text.index("💼") < text.index("📅 이번 주")
    quiet = report.build_no_signal_report(["NVDA"], "2026-08-02", [], portfolio_summary=_portfolio())
    assert "💼 내 포트폴리오 요약" in quiet


def test_trade_stats_schedule_and_report_section():
    from datetime import date
    from unittest.mock import MagicMock, patch
    from collectors import trade_stats
    entry = MagicMock()
    entry.get = lambda k, d="": {"title": "8월 1~10일 수출 12% 증가", "link": "http://x", "published": "p"}.get(k, d)
    feed = MagicMock(entries=[entry], bozo=False)
    with patch("collectors.trade_stats.feedparser.parse", return_value=feed):
        data = trade_stats.fetch(today=date(2026, 8, 9))
    text = report.format_trade_section(data)
    assert text.startswith("📦 수출입 동향")
    assert "관세청 1~10일 수출입 현황" in text
    assert "08-11(화)" in text
    assert "8월 1~10일 수출 12% 증가" in text


def test_trade_section_empty_and_placement():
    assert report.format_trade_section(None) == ""
    assert report.format_trade_section({"events": [], "headlines": []}) == ""
    trade = {"events": [{"date": "2026-08-11", "name": "관세청 1~10일 수출입 현황"}], "headlines": []}
    text = report.build_report([_sig("NVDA", "yellow")], ["NVDA"], "2026-08-02", ["CPI(수)"],
                               detail_text="해설", trade_data=trade)
    assert text.index("📅 이번 주") < text.index("📦 수출입 동향") < text.index("─── 상세")
    assert "📦" in report.build_no_signal_report([], "2026-08-02", [], trade_data=trade)
