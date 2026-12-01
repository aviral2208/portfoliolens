"""
Market data + analytics layer for PortfolioLens.
Delegates to Provider, Database, and Analytics modules while maintaining backward compatibility.
"""
import analytics as qa
import pandas as pd
from provider import YFinanceProvider

_DEFAULT_PROVIDER = YFinanceProvider()


def fetch_close(symbols, period="1y"):
    """Return a DataFrame of adjusted close prices (index=date, columns=symbols)."""
    df, is_stale, stale_time = _DEFAULT_PROVIDER.fetch_close(symbols, period)
    return df


def quotes(symbols):
    """Return list of latest quotes."""
    out, is_stale, stale_time = _DEFAULT_PROVIDER.fetch_quotes(symbols)
    return out


def history(symbols, period="1y"):
    px = fetch_close(symbols, period)
    norm = px.apply(lambda c: c / c.dropna().iloc[0] * 100)
    return {
        "dates": [str(d.date()) for d in norm.index],
        "series": {s: [None if pd.isna(v) else round(float(v), 2) for v in norm[s]] for s in norm.columns}
    }


def analyze(holdings, period="1y"):
    """holdings: [{symbol, amount}] where amount is invested value in ONE common currency."""
    amounts = {h["symbol"]: float(h["amount"]) for h in holdings}
    px = fetch_close(list(amounts), period)
    syms = [s for s in amounts if s in px.columns]
    if len(syms) < 2:
        raise RuntimeError("Need at least 2 valid tickers with data.")

    # Fetch benchmark data if possible
    benchmark_df = None
    try:
        b_df, _, _ = _DEFAULT_PROVIDER.fetch_close(["^GSPC", "^NSEI"], period)
        benchmark_df = b_df
    except Exception:
        pass

    results = qa.calculate_portfolio_analytics(px[syms], amounts, benchmark_df=benchmark_df)
    # Also add legacy fields for backward compatibility with existing tests
    results["diversification_score"] = int(round(results["simple_diversification_score"]))
    results["corr"] = results["corr_same_day"]
    return results
