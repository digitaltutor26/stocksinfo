import pytest


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr("history.DB_FILE", tmp_path / "test.db")


def test_save_and_get_snapshot():
    import history
    history.save_snapshot("2026-08-01", "NVDA", {
        "last_close": 100.0, "trailing_pe": 30.0, "target_mean_price": 120.0, "volume": 1000,
    })
    snap = history.get_snapshot("NVDA", "2026-08-01")
    assert snap["last_close"] == 100.0
    assert snap["trailing_pe"] == 30.0


def test_save_snapshot_upserts_same_day():
    import history
    history.save_snapshot("2026-08-01", "NVDA", {"last_close": 100.0, "trailing_pe": 30.0,
                                                    "target_mean_price": 120.0, "volume": 1000})
    history.save_snapshot("2026-08-01", "NVDA", {"last_close": 105.0, "trailing_pe": 31.0,
                                                    "target_mean_price": 125.0, "volume": 2000})
    snap = history.get_snapshot("NVDA", "2026-08-01")
    assert snap["last_close"] == 105.0
    assert len(history.get_snapshots_since("NVDA", "2026-01-01")) == 1


def test_get_snapshot_missing_returns_none():
    import history
    assert history.get_snapshot("NVDA", "2026-08-01") is None


def test_get_snapshots_since_orders_oldest_first():
    import history
    history.save_snapshot("2026-08-03", "NVDA", {"last_close": 3.0, "trailing_pe": None,
                                                    "target_mean_price": None, "volume": None})
    history.save_snapshot("2026-08-01", "NVDA", {"last_close": 1.0, "trailing_pe": None,
                                                    "target_mean_price": None, "volume": None})
    history.save_snapshot("2026-08-02", "NVDA", {"last_close": 2.0, "trailing_pe": None,
                                                    "target_mean_price": None, "volume": None})
    rows = history.get_snapshots_since("NVDA", "2026-08-01")
    assert [r["date"] for r in rows] == ["2026-08-01", "2026-08-02", "2026-08-03"]


def test_get_latest_snapshot_before():
    import history
    history.save_snapshot("2026-08-01", "NVDA", {"last_close": 1.0, "trailing_pe": None,
                                                    "target_mean_price": None, "volume": None})
    history.save_snapshot("2026-08-05", "NVDA", {"last_close": 5.0, "trailing_pe": None,
                                                    "target_mean_price": None, "volume": None})
    assert history.get_latest_snapshot_before("NVDA", "2026-08-06")["date"] == "2026-08-05"
    assert history.get_latest_snapshot_before("NVDA", "2026-08-05")["date"] == "2026-08-01"
    assert history.get_latest_snapshot_before("NVDA", "2026-08-01") is None


def test_snapshots_are_isolated_per_symbol():
    import history
    history.save_snapshot("2026-08-01", "NVDA", {"last_close": 1.0, "trailing_pe": None,
                                                    "target_mean_price": None, "volume": None})
    history.save_snapshot("2026-08-01", "AAPL", {"last_close": 2.0, "trailing_pe": None,
                                                    "target_mean_price": None, "volume": None})
    assert history.get_snapshot("NVDA", "2026-08-01")["last_close"] == 1.0
    assert history.get_snapshot("AAPL", "2026-08-01")["last_close"] == 2.0


# ── 포트폴리오 · 거래 · 배당 (FR-07) ─────────────────────────────────────

def test_portfolio_buy_sell_and_daily_pnl_summary():
    import history
    history.record_transaction("2026-08-01", "NVDA", "BUY", 10, 100.0)
    history.record_transaction("2026-08-02", "NVDA", "BUY", 10, 120.0)
    sell = history.record_transaction("2026-08-03", "NVDA", "SELL", 5, 130.0)
    assert sell["realized_pnl"] == 100.0

    summary = history.calculate_portfolio_summary(
        {"NVDA": {"prev_close": 125.0, "last_close": 135.0}}, usdkrw_rate=1400.0)
    h = summary["holdings"][0]
    assert h["display_name"] == "NVIDIA (NVDA)"
    assert h["quantity"] == 15
    assert h["avg_buy_price"] == 110.0
    assert h["unrealized_pnl"] == 375.0
    assert h["unrealized_pnl_pct"] == 22.73
    assert h["daily_pnl_delta"] == 150.0
    assert summary["total_realized_pnl_krw"] == 140_000
    assert summary["total_value_krw"] == round(135.0 * 15 * 1400)
    assert summary["total_daily_delta_krw"] == 210_000


def test_buy_fee_is_folded_into_average_and_sell_fee_reduces_pnl():
    import history
    history.record_transaction("2026-08-01", "AAPL", "BUY", 10, 100.0, fee=10.0)
    assert history.get_holdings()[0]["avg_buy_price"] == 101.0
    sell = history.record_transaction("2026-08-02", "AAPL", "SELL", 10, 111.0, fee=5.0)
    assert sell["realized_pnl"] == 95.0
    assert history.get_holdings() == []
    zero = history.get_holdings(only_positive=False)[0]
    assert (zero["quantity"], zero["avg_buy_price"]) == (0, 0)


def test_record_transaction_rejects_oversell():
    import history
    history.record_transaction("2026-08-01", "AAPL", "BUY", 5, 150.0)
    with pytest.raises(ValueError, match="보유 수량 초과"):
        history.record_transaction("2026-08-03", "AAPL", "SELL", 10, 200.0)
    assert history.get_holdings()[0]["quantity"] == 5
    assert len(history.get_transactions()) == 1


@pytest.mark.parametrize("kwargs", [
    {"side": "HOLD", "quantity": 1, "price": 10.0},
    {"side": "BUY", "quantity": 0, "price": 10.0},
    {"side": "BUY", "quantity": -1, "price": 10.0},
    {"side": "BUY", "quantity": 1, "price": -1.0},
    {"side": "BUY", "quantity": 1, "price": 10.0, "fee": -1.0},
    {"side": "BUY", "quantity": float("nan"), "price": 10.0},
    {"side": "BUY", "quantity": 1, "price": float("inf")},
])
def test_record_transaction_and_dividend_reject_invalid_inputs(kwargs):
    import history
    with pytest.raises(ValueError):
        history.record_transaction("2026-08-01", "NVDA", **kwargs)
    with pytest.raises(ValueError):
        history.record_dividend("2026-08-01", "NVDA", -10)
    with pytest.raises(ValueError):
        history.record_dividend("2026-08-01", "NVDA", 0)
    assert history.get_transactions() == [] and history.get_dividends() == []


def test_sell_without_any_holding_is_rejected():
    import history
    with pytest.raises(ValueError):
        history.record_transaction("2026-08-01", "TSLA", "SELL", 1, 100.0)


def test_record_dividend_calculates_net_amount_by_market():
    import history
    us = history.record_dividend("2026-08-10", "NVDA", 100.0)
    kr = history.record_dividend("2026-08-11", "005930.KS", 10_000)
    manual = history.record_dividend("2026-08-12", "NVDA", 100.0, net_amount=90.0)
    assert (us["currency"], us["net_amount"]) == ("USD", 85.0)
    assert (kr["currency"], kr["net_amount"]) == ("KRW", 8460.0)
    assert manual["net_amount"] == 90.0
    assert [d["pay_date"] for d in history.get_dividends()] == ["2026-08-12", "2026-08-11", "2026-08-10"]
    assert len(history.get_dividends(symbol="005930.KS")) == 1


def test_summary_totals_convert_usd_and_include_dividends():
    import history
    history.record_transaction("2026-08-01", "005930.KS", "BUY", 10, 70_000)
    history.record_dividend("2026-08-10", "NVDA", 100.0)
    history.record_dividend("2026-08-11", "005930.KS", 10_000)
    s = history.calculate_portfolio_summary({"005930.KS": {"last_close": 72_000, "prev_close": 71_000}},
                                            usdkrw_rate=1400.0)
    assert s["holdings"][0]["currency"] == "KRW"
    assert s["total_value_krw"] == 720_000
    assert s["total_unrealized_pnl_krw"] == 20_000
    assert s["total_daily_delta_krw"] == 10_000
    assert s["total_dividends_gross_krw"] == 100 * 1400 + 10_000
    assert s["total_dividends_net_krw"] == 85 * 1400 + 8460


def test_calculate_portfolio_summary_handles_missing_market_price():
    import history
    history.record_transaction("2026-08-01", "NVDA", "BUY", 10, 100.0)
    for data in ({"NVDA": {"error": "timeout"}}, None, {}, {"NVDA": {"last_close": float("nan")}},
                 {"NVDA": {"last_close": "Infinity", "prev_close": 99.0}},
                 {"NVDA": {"last_close": 120.0, "prev_close": None}}):
        h = history.calculate_portfolio_summary(data)["holdings"][0]
        assert h["daily_pnl_delta"] == 0.0
        if not (data and isinstance((data.get("NVDA") or {}).get("last_close"), float)
                and data["NVDA"]["last_close"] == 120.0):
            assert h["last_close"] == 100.0
            assert h["unrealized_pnl"] == 0.0


def test_calculate_portfolio_summary_empty_and_bad_rate():
    import history
    s = history.calculate_portfolio_summary({}, usdkrw_rate=float("nan"))
    assert s["holdings"] == [] and s["total_value_krw"] == 0
    assert s["usdkrw_rate"] == history.DEFAULT_USDKRW_RATE


def test_get_transactions_orders_and_limits():
    import history
    history.record_transaction("2026-08-01", "NVDA", "BUY", 1, 100.0)
    history.record_transaction("2026-08-03", "NVDA", "BUY", 1, 100.0)
    history.record_transaction("2026-08-02", "AAPL", "BUY", 1, 100.0)
    assert [t["trade_date"] for t in history.get_transactions()] == ["2026-08-03", "2026-08-02", "2026-08-01"]
    assert len(history.get_transactions(limit=2)) == 2
    assert history.get_transactions(limit=0) == []
    assert {t["symbol"] for t in history.get_transactions(symbol="nvda")} == {"NVDA"}
