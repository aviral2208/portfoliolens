"""
Backend Integration & Unit Tests for PortfolioLens.
Tests data provider, SQLite persistence, FX conversions, quantitative analytics, and Flask REST endpoints.
Uses MockDataProvider so tests run completely offline and fast.
"""
import os
import sys

import pytest

# Add portfoliolens_app to sys.path
HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.join(os.path.dirname(HERE), "portfoliolens_app")
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

import analytics as qa
import db
import fx
from provider import MockDataProvider, YFinanceProvider

from app import app


@pytest.fixture
def test_db(tmp_path):
    db_file = str(tmp_path / "test_portfolio.db")
    db.init_db(db_file)
    return db_file


@pytest.fixture
def client(test_db):
    app.config["TESTING"] = True
    orig_db = db.DB_FILE
    db.DB_FILE = test_db

    mock_prov = MockDataProvider(seed=42)
    import market_data as md_module
    orig_provider = md_module._DEFAULT_PROVIDER
    orig_fetch = md_module.fetch_close
    md_module._DEFAULT_PROVIDER = mock_prov
    md_module.fetch_close = lambda syms, period="1y": mock_prov.fetch_close(syms, period)[0]

    with app.test_client() as c:
        yield c

    db.DB_FILE = orig_db
    md_module._DEFAULT_PROVIDER = orig_provider
    md_module.fetch_close = orig_fetch


# 1. Provider Tests
def test_symbol_validation():
    prov = YFinanceProvider()
    with pytest.raises(ValueError, match="NSE tickers need the .NS suffix"):
        prov.validate_symbol("RELIANCE")
    with pytest.raises(ValueError, match="NSE tickers need the .NS suffix"):
        prov.validate_symbol("TCS")
    assert prov.validate_symbol("AAPL") == "AAPL"
    assert prov.validate_symbol("RELIANCE.NS") == "RELIANCE.NS"


def test_mock_provider():
    mock_p = MockDataProvider(seed=123)
    px, is_stale, _ = mock_p.fetch_close(["AAPL", "TCS.NS"], "1y")
    assert not px.empty
    assert "AAPL" in px.columns and "TCS.NS" in px.columns
    assert len(px) == 252

    quotes, _, _ = mock_p.fetch_quotes(["AAPL", "TCS.NS"])
    assert len(quotes) == 2
    assert quotes[0]["symbol"] == "AAPL"
    assert quotes[0]["currency"] == "USD"
    assert quotes[1]["currency"] == "INR"

    rate, as_of, _ = mock_p.fetch_fx_rate()
    assert rate > 0
    assert as_of != ""


# 2. Database Persistence Tests
def test_db_defaults_and_crud(test_db):
    holdings = db.get_all_holdings(test_db)
    assert len(holdings) == 6, "Expected 6 default seeded holdings"

    # Add new holding
    new_h = db.add_or_update_holding("INFY.NS", 25.0, 1500.0, db_path=test_db)
    assert new_h["symbol"] == "INFY.NS"
    assert new_h["market"] == "India"
    assert new_h["quantity"] == 25.0

    # Update holding
    updated = db.update_holding(new_h["id"], 30.0, 1520.0, db_path=test_db)
    assert updated["quantity"] == 30.0
    assert updated["avg_cost"] == 1520.0

    # Delete holding
    deleted = db.delete_holding(new_h["id"], db_path=test_db)
    assert deleted is True

    remaining = db.get_all_holdings(test_db)
    assert len(remaining) == 6


def test_db_csv_import_export(test_db):
    csv_data = "symbol,quantity,avg_cost\nGOOGL,5,160.0\nSBIN.NS,40,780.0\n"
    count = db.import_holdings_csv(csv_data, db_path=test_db)
    assert count == 2

    exported = db.export_holdings_csv(db_path=test_db)
    assert "GOOGL" in exported
    assert "SBIN.NS" in exported


# 3. FX Conversion Tests
def test_fx_conversion():
    rate = 84.0
    # USD to INR
    inr_val = fx.convert_currency(100.0, "USD", "INR", rate)
    assert inr_val == 8400.0

    # INR to USD
    usd_val = fx.convert_currency(8400.0, "INR", "USD", rate)
    assert usd_val == 100.0

    # Identity
    same_usd = fx.convert_currency(50.0, "USD", "USD", rate)
    assert same_usd == 50.0


# 4. Analytics Tests
def test_analytics_calculations():
    mock_p = MockDataProvider(seed=42)
    px, _, _ = mock_p.fetch_close(["AAPL", "MSFT", "RELIANCE.NS", "TCS.NS"], "1y")
    weights = {"AAPL": 1000.0, "MSFT": 1000.0, "RELIANCE.NS": 1000.0, "TCS.NS": 1000.0}

    res = qa.calculate_portfolio_analytics(px, weights)

    assert res["annual_vol_pct"] > 0
    assert res["diversification_ratio"] >= 1.0
    assert 0 <= res["simple_diversification_score"] <= 100
    assert len(res["risk_contributions"]) == 4

    # Risk contributions percentage must sum to ~100%
    total_rc_pct = sum(r["risk_contrib_pct"] for r in res["risk_contributions"])
    assert abs(total_rc_pct - 100.0) < 0.5, f"Risk contributions sum to {total_rc_pct}%, expected ~100%"

    # Correlation matrices
    assert len(res["corr_same_day"]) == 4
    assert len(res["corr_lagged"]) == 4
    assert len(res["corr_5d"]) == 4

    # PCA
    assert len(res["pca"]["points"]) == 4
    assert len(res["pca"]["explained_variance_pct"]) > 0

    # Max drawdown
    assert res["max_drawdown_pct"] <= 0.0


def test_rolling_correlation():
    mock_p = MockDataProvider(seed=42)
    px, _, _ = mock_p.fetch_close(["AAPL", "RELIANCE.NS"], "1y")
    roll = qa.calculate_rolling_correlation(px, "AAPL", "RELIANCE.NS", window=60)
    assert roll["symbol1"] == "AAPL"
    assert roll["symbol2"] == "RELIANCE.NS"
    assert len(roll["dates"]) > 0
    assert len(roll["values"]) == len(roll["dates"])
    for v in roll["values"]:
        assert -1.0 <= v <= 1.0


# 5. REST API Endpoints Tests
def test_api_portfolio_endpoints(client):
    # GET /api/portfolio
    r = client.get("/api/portfolio?base=USD")
    assert r.status_code == 200
    data = r.get_json()
    assert "holdings" in data
    assert len(data["holdings"]) == 6
    assert data["base_currency"] == "USD"
    assert data["total_value"] > 0

    # Base INR
    r_inr = client.get("/api/portfolio?base=INR")
    assert r_inr.status_code == 200
    data_inr = r_inr.get_json()
    assert data_inr["base_currency"] == "INR"
    assert data_inr["total_value"] > data["total_value"]  # 1 USD ~ 84 INR

    # POST /api/portfolio
    r_add = client.post("/api/portfolio", json={"symbol": "WMT", "quantity": 10, "avg_cost": 65.0})
    assert r_add.status_code == 201

    # PUT /api/portfolio/<id>
    added_id = r_add.get_json()["id"]
    r_put = client.put(f"/api/portfolio/{added_id}", json={"quantity": 12, "avg_cost": 68.0})
    assert r_put.status_code == 200
    assert r_put.get_json()["quantity"] == 12

    # DELETE /api/portfolio/<id>
    r_del = client.delete(f"/api/portfolio/{added_id}")
    assert r_del.status_code == 200
    assert r_del.get_json()["success"] is True


def test_api_quotes_and_history(client):
    r_q = client.get("/api/quotes?symbols=AAPL,TCS.NS")
    assert r_q.status_code == 200
    quotes = r_q.get_json()
    assert len(quotes) == 2
    assert "change_pct" in quotes[0]

    r_h = client.get("/api/history?symbols=AAPL,TCS.NS&period=1y")
    assert r_h.status_code == 200
    h_data = r_h.get_json()
    assert "dates" in h_data
    assert "series" in h_data


def test_api_analyze(client):
    payload = {
        "holdings": [
            {"symbol": "AAPL", "amount": 1000},
            {"symbol": "TCS.NS", "amount": 2000}
        ],
        "period": "1y"
    }
    r = client.post("/api/analyze", json=payload)
    assert r.status_code == 200
    data = r.get_json()
    assert "annual_vol_pct" in data
    assert "diversification_ratio" in data
    assert "risk_contributions" in data
    assert "corr_same_day" in data
    assert "corr_lagged" in data
    assert "tail_risk" in data
    assert "portfolio_summary" in data["tail_risk"]
    assert "skewness" in data["tail_risk"]["portfolio_summary"]
    assert "excess_kurtosis" in data["tail_risk"]["portfolio_summary"]
    assert "var_95_pct" in data["tail_risk"]["portfolio_summary"]
    assert "cvar_95_pct" in data["tail_risk"]["portfolio_summary"]
    assert "jb_pvalue" in data["tail_risk"]["portfolio_summary"]


def test_api_tail_risk(client):
    r = client.get("/api/tail-risk")
    assert r.status_code == 200
    data = r.get_json()
    assert "portfolio_summary" in data
    assert "asset_moments" in data
    assert "histograms" in data
    assert "skewness" in data["portfolio_summary"]
    assert "excess_kurtosis" in data["portfolio_summary"]
    assert "jb_pvalue" in data["portfolio_summary"]
    assert "var_95_pct" in data["portfolio_summary"]
    assert "cvar_95_pct" in data["portfolio_summary"]
    assert "PORTFOLIO" in data["histograms"]
    assert len(data["histograms"]["PORTFOLIO"]["bins"]) == 24


def test_api_rolling_corr(client):
    r = client.get("/api/rolling-corr?symbol1=AAPL&symbol2=RELIANCE.NS&window=60")
    assert r.status_code == 200
    data = r.get_json()
    assert "values" in data
    assert len(data["values"]) > 0


def test_api_fx(client):
    r = client.get("/api/fx")
    assert r.status_code == 200
    data = r.get_json()
    assert "rate" in data
    assert data["rate"] > 0


def test_api_data_quality(client):
    r = client.get("/api/data-quality")
    assert r.status_code == 200
    data = r.get_json()
    assert "counts" in data
    assert data["counts"]["zscore"] > 0


def test_paper_trading_security(monkeypatch):
    from paper_trading import PaperTradingClient

    # Verify disabled by default
    client = PaperTradingClient()
    acc = client.get_account()
    assert acc["enabled"] is False

    # Verify hard refusal on live production URL
    monkeypatch.setenv("ENABLE_PAPER_TRADING", "true")
    monkeypatch.setenv("APCA_API_BASE_URL", "https://api.alpaca.markets")  # Live URL
    with pytest.raises(ValueError, match="SECURITY VIOLATION: Non-paper Alpaca URL"):
        PaperTradingClient()


def test_api_recommendations(client):
    r = client.get("/api/recommendations")
    assert r.status_code == 200
    data = r.get_json()
    assert "benchmarks" in data
    assert "nasdaq" in data["benchmarks"]
    assert "nifty" in data["benchmarks"]
    assert "recommendations" in data
    assert len(data["recommendations"]) > 0
    actions = {rec["action"] for rec in data["recommendations"]}
    assert any(a in actions for a in ["ADD", "REMOVE", "TRIM", "HOLD"])

