import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr("store.WATCHLIST_FILE", tmp_path / "watchlist.json")
    monkeypatch.setattr("store.RECIPIENTS_FILE", tmp_path / "recipients.json")
    monkeypatch.setattr("history.DB_FILE", tmp_path / "test.db")
    from web.app import app
    return TestClient(app, follow_redirects=True)


def test_dashboard_loads(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert "StocksInfo" in resp.text


def test_add_us_stock(client):
    resp = client.post("/watchlist/add", data={"market": "us", "symbol": "tsla"})
    assert resp.status_code == 200
    assert "TSLA" in resp.text


def test_delete_us_stock(client):
    client.post("/watchlist/add", data={"market": "us", "symbol": "NVDA"})
    resp = client.post("/watchlist/delete", data={"market": "us", "symbol": "NVDA"})
    assert resp.status_code == 200
    # hidden input value로 확인 (상태 메시지와 구분)
    assert 'value="NVDA"' not in resp.text


def test_add_recipient(client):
    resp = client.post("/recipients/add", data={"email": "test@gmail.com"})
    assert resp.status_code == 200
    assert "test@gmail.com" in resp.text


def test_delete_recipient(client):
    client.post("/recipients/add", data={"email": "del@gmail.com"})
    resp = client.post("/recipients/delete", data={"email": "del@gmail.com"})
    assert resp.status_code == 200
    assert "del@gmail.com" not in resp.text


def test_add_empty_stock_redirects(client):
    resp = client.post("/watchlist/add", data={"market": "us", "symbol": "  "})
    assert resp.status_code == 200


def test_no_duplicate_stock(client):
    client.post("/watchlist/add", data={"market": "us", "symbol": "MSFT"})
    client.post("/watchlist/add", data={"market": "us", "symbol": "MSFT"})
    resp = client.get("/")
    # hidden input value 기준으로 중복 여부 확인
    assert resp.text.count('value="MSFT"') == 1


def test_add_kr_6digit_code_is_normalized_and_named(client):
    resp = client.post("/watchlist/add", data={"market": "kr", "symbol": " 005930 "})
    assert resp.status_code == 200
    assert 'value="005930.KS"' in resp.text
    assert "삼성전자 (005930.KS)" in resp.text
    from store import load_watchlist
    assert "005930.KS" in load_watchlist()["kr"]


def test_dashboard_renders_metric_guide_and_tooltips(client):
    resp = client.get("/")
    assert "📖 포지션 지표 해석 가이드" in resp.text
    for label in ("52주 밴드", "200일선 이격도", "6M 상대강도", "거래량 배수"):
        assert label in resp.text
    assert '>?</span>' in resp.text


def test_portfolio_transaction_and_dividend_routes(client):
    import history
    resp = client.post("/portfolio/transaction", data={
        "trade_date": "2026-08-01", "market": "kr", "symbol": "005930",
        "side": "buy", "quantity": "10", "price": "70,000", "fee": "", "memo": "",
    })
    assert resp.status_code == 200
    assert "005930.KS BUY 거래 등록됨" in resp.text
    holdings = history.get_holdings()
    assert [(h["symbol"], h["quantity"], h["avg_buy_price"]) for h in holdings] == [("005930.KS", 10, 70000)]
    assert "삼성전자 (005930.KS)" in resp.text

    resp = client.post("/portfolio/dividend", data={
        "pay_date": "2026-08-20", "market": "kr", "symbol": "005930",
        "gross_amount": "10000", "net_amount": "", "memo": "",
    })
    assert "배당 등록됨" in resp.text
    assert history.get_dividends()[0]["net_amount"] == 8460.0


def test_portfolio_routes_reject_invalid_input_without_500(client):
    import history
    resp = client.post("/portfolio/transaction", data={
        "trade_date": "2026-08-01", "market": "us", "symbol": "AAPL",
        "side": "SELL", "quantity": "5", "price": "200",
    })
    assert resp.status_code == 200
    assert "거래 등록 실패" in resp.text
    resp = client.post("/portfolio/transaction", data={
        "trade_date": "not-a-date", "market": "us", "symbol": "AAPL",
        "side": "BUY", "quantity": "abc", "price": "200",
    })
    assert "거래 등록 실패" in resp.text
    resp = client.post("/portfolio/dividend", data={
        "pay_date": "2026-08-01", "market": "us", "symbol": "AAPL", "gross_amount": "-10",
    })
    assert "배당 등록 실패" in resp.text
    assert history.get_transactions() == []
    assert history.get_dividends() == []


def test_dashboard_values_holdings_from_stored_snapshots(client):
    import history
    history.record_transaction("2026-08-01", "NVDA", "BUY", 10, 100.0)
    history.save_snapshot("2026-08-01", "NVDA", {"last_close": 110.0})
    history.save_snapshot("2026-08-02", "NVDA", {"last_close": 120.0})
    resp = client.get("/")
    assert "NVIDIA (NVDA)" in resp.text
    assert "$120.00" in resp.text      # current price from latest snapshot
    assert "$100.00" in resp.text      # daily delta (120-110)*10 and avg price
