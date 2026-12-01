"""Offline tests: mocks market data provider so no network is needed."""
import market_data as md
from provider import MockDataProvider

from app import app


def test_app():
    orig_provider = md._DEFAULT_PROVIDER
    orig_fetch = md.fetch_close
    mock_prov = MockDataProvider(seed=0)
    md._DEFAULT_PROVIDER = mock_prov
    md.fetch_close = lambda symbols, period="1y": mock_prov.fetch_close(symbols, period)[0]

    try:
        c = app.test_client()
        q = c.get("/api/quotes?symbols=AAPL,TCS.NS").get_json()
        assert len(q) == 2 and "change_pct" in q[0]
        h = c.get("/api/history?symbols=AAPL,TCS.NS").get_json()
        assert abs(h["series"]["AAPL"][0] - 100) < 1e-6
        a = c.post("/api/analyze", json={"holdings": [{"symbol": "AAPL", "amount": 500}, {"symbol": "TCS.NS", "amount": 1500}]}).get_json()
        assert a["diversification_ratio"] >= 1 and abs(sum(a["weights"]) - 1) < 1e-3, a
        assert c.get("/").status_code == 200
        print("all tests passed", a["diversification_score"], a["annual_vol_pct"])
    finally:
        md._DEFAULT_PROVIDER = orig_provider
        md.fetch_close = orig_fetch


if __name__ == "__main__":
    test_app()
