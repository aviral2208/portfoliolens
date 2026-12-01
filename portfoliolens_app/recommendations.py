"""
PortfolioLens - Market Recommendations & Rebalancing Signals Module.
Evaluates portfolio holdings and market candidates against benchmark indices:
- NASDAQ Composite (^IXIC) for US equities
- NSE NIFTY-50 (^NSEI) for Indian equities
Generates systematic ADD, REMOVE, and TRIM signals based on relative performance (alpha)
and portfolio risk efficiency.
"""
from datetime import UTC, datetime

import numpy as np
import pandas as pd

NAME_MAP = {
    # US NASDAQ & Tech
    "TSLA": "Tesla, Inc.",
    "AAPL": "Apple Inc.",
    "MSFT": "Microsoft Corporation",
    "NVDA": "NVIDIA Corporation",
    "GOOGL": "Alphabet Inc.",
    "AMZN": "Amazon.com, Inc.",
    "META": "Meta Platforms, Inc.",
    "AMD": "Advanced Micro Devices",
    "BAC": "Bank of America Corp.",
    # Indian NSE
    "RELIANCE.NS": "Reliance Industries Limited",
    "TCS.NS": "Tata Consultancy Services",
    "HDFCBANK.NS": "HDFC Bank Limited",
    "INFY.NS": "Infosys Limited",
    "ICICIBANK.NS": "ICICI Bank Limited",
    "BHARTIARTL.NS": "Bharti Airtel Limited",
    "SBIN.NS": "State Bank of India",
    "LT.NS": "Larsen & Toubro Limited",
    "ITC.NS": "ITC Limited",
}

US_CANDIDATES = ["TSLA", "AAPL", "MSFT", "NVDA", "GOOGL", "AMZN", "META"]
INDIA_CANDIDATES = ["INFY.NS", "BHARTIARTL.NS", "ICICIBANK.NS", "TCS.NS", "RELIANCE.NS", "SBIN.NS", "HDFCBANK.NS"]
BENCHMARKS = ["^IXIC", "^NSEI"]


def get_market_recommendations(
    holdings: list[dict],
    base_currency: str = "USD",
    provider=None
) -> dict:
    """
    Computes performance vs. NASDAQ and NSE benchmarks to recommend asset additions and removals.
    Returns structured recommendations and benchmark summary.
    """
    if provider is None:
        import market_data as md
        provider = md._DEFAULT_PROVIDER

    fx_rate, fx_as_of, _ = provider.fetch_fx_rate()

    # Collect held symbols and metadata
    held_dict = {}
    for h in holdings:
        sym = h["symbol"].strip().upper()
        held_dict[sym] = {
            "id": h.get("id"),
            "quantity": float(h.get("quantity", 0)),
            "avg_cost": float(h.get("avg_cost", 0)),
            "unrealized_pl_pct": float(h.get("unrealized_pl_pct", 0)),
            "market": h.get("market", "US"),
        }

    # Complete query universe: benchmarks + candidates + held
    all_syms = list(dict.fromkeys(BENCHMARKS + US_CANDIDATES + INDIA_CANDIDATES + list(held_dict.keys())))

    # Fetch 1-month close prices
    try:
        px_df, is_stale, stale_time = provider.fetch_close(all_syms, period="1mo")
    except Exception as e:
        # Fallback to empty df
        px_df = pd.DataFrame()
        is_stale = True
        stale_time = str(e)

    # Calculate 1-month returns and latest prices
    returns_1m = {}
    last_prices = {}
    volatilities = {}

    if not px_df.empty:
        for s in all_syms:
            if s in px_df.columns:
                c = px_df[s].dropna()
                if len(c) >= 2:
                    p_start = float(c.iloc[0])
                    p_end = float(c.iloc[-1])
                    if p_start > 0:
                        ret_pct = ((p_end / p_start) - 1.0) * 100.0
                        returns_1m[s] = round(ret_pct, 2)
                    last_prices[s] = round(p_end, 2)

                    # Annualized vol
                    daily_ret = c.pct_change().dropna()
                    if len(daily_ret) > 5:
                        v = float(daily_ret.std() * np.sqrt(252) * 100.0)
                        volatilities[s] = round(v, 2)

    # Benchmark returns
    bm_nasdaq_ret = returns_1m.get("^IXIC", 0.0)
    bm_nifty_ret = returns_1m.get("^NSEI", 0.0)

    # Process Candidates & Holdings
    recommendations = []

    # 1. Evaluate Currently Held Holdings
    for sym, h_info in held_dict.items():
        is_india = sym.endswith(".NS") or sym.endswith(".BO") or h_info["market"] == "India"
        bm_name = "NSE NIFTY-50 (^NSEI)" if is_india else "NASDAQ (^IXIC)"
        bm_ret = bm_nifty_ret if is_india else bm_nasdaq_ret
        native_curr = "INR" if is_india else "USD"

        ret_1m = returns_1m.get(sym, 0.0)
        alpha = round(ret_1m - bm_ret, 2)
        price_native = last_prices.get(sym, h_info["avg_cost"])
        price_base = price_native if base_currency == native_curr else (
            round(price_native / fx_rate, 2) if base_currency == "USD" else round(price_native * fx_rate, 2)
        )

        unrealized_pl_pct = h_info.get("unrealized_pl_pct", 0.0)

        # Flag for removal or trim if lagging benchmark by > 2% or has severe drawdown
        if alpha < -2.0 or unrealized_pl_pct < -20.0:
            action = "REMOVE" if (alpha < -5.0 or unrealized_pl_pct < -30.0) else "TRIM"
            priority = "HIGH" if (alpha < -6.0 or unrealized_pl_pct < -35.0) else "MEDIUM"
            exchange_label = "NSE India" if is_india else "NASDAQ"

            if unrealized_pl_pct < -20.0 and alpha < -2.0:
                rationale = (
                    f"Significantly lagging {bm_name} by {alpha:+.2f}% over 1 month with "
                    f"{unrealized_pl_pct:+.2f}% unrealized position loss. Removing or trimming this holding "
                    f"frees capital to rotate into outperforming {exchange_label} peers."
                )
            elif alpha < -2.0:
                rationale = (
                    f"Underperforming {bm_name} by {alpha:+.2f}% over 1 month (asset: {ret_1m:+.2f}%, "
                    f"index: {bm_ret:+.2f}%). Lagging relative strength creates a negative drag on total portfolio return."
                )
            else:
                rationale = (
                    f"Position has accumulated {unrealized_pl_pct:+.2f}% drawdown despite recent index stability. "
                    f"Recommended to trim allocation to enforce strict risk discipline."
                )

            recommendations.append({
                "symbol": sym,
                "name": NAME_MAP.get(sym, sym),
                "action": action,
                "priority": priority,
                "market": "India" if is_india else "US",
                "exchange": exchange_label,
                "benchmark": bm_name,
                "benchmark_symbol": "^NSEI" if is_india else "^IXIC",
                "benchmark_return_1m_pct": bm_ret,
                "return_1m_pct": ret_1m,
                "alpha_pct": alpha,
                "volatility_pct": volatilities.get(sym, 25.0),
                "price_native": price_native,
                "native_currency": native_curr,
                "price_base": price_base,
                "currency": base_currency,
                "is_held": True,
                "holding_id": h_info["id"],
                "quantity_held": h_info["quantity"],
                "rationale": rationale,
            })
        elif alpha > 5.0:
            # Positive outperformer held
            recommendations.append({
                "symbol": sym,
                "name": NAME_MAP.get(sym, sym),
                "action": "HOLD",
                "priority": "LOW",
                "market": "India" if is_india else "US",
                "exchange": "NSE India" if is_india else "NASDAQ",
                "benchmark": bm_name,
                "benchmark_symbol": "^NSEI" if is_india else "^IXIC",
                "benchmark_return_1m_pct": bm_ret,
                "return_1m_pct": ret_1m,
                "alpha_pct": alpha,
                "volatility_pct": volatilities.get(sym, 25.0),
                "price_native": price_native,
                "native_currency": native_curr,
                "price_base": price_base,
                "currency": base_currency,
                "is_held": True,
                "holding_id": h_info["id"],
                "quantity_held": h_info["quantity"],
                "rationale": f"Strong core holding generating {alpha:+.2f}% alpha above {bm_name}. Outperforming benchmark anchor.",
            })

    # 2. Evaluate Non-Held Candidates for ADD Recommendation
    candidate_pool = [s for s in (US_CANDIDATES + INDIA_CANDIDATES) if s not in held_dict]

    for sym in candidate_pool:
        is_india = sym.endswith(".NS") or sym.endswith(".BO")
        bm_name = "NSE NIFTY-50 (^NSEI)" if is_india else "NASDAQ (^IXIC)"
        bm_ret = bm_nifty_ret if is_india else bm_nasdaq_ret
        native_curr = "INR" if is_india else "USD"

        ret_1m = returns_1m.get(sym, 0.0)
        alpha = round(ret_1m - bm_ret, 2)
        price_native = last_prices.get(sym, 100.0)
        price_base = price_native if base_currency == native_curr else (
            round(price_native / fx_rate, 2) if base_currency == "USD" else round(price_native * fx_rate, 2)
        )

        exchange_label = "NSE India" if is_india else "NASDAQ"

        # Recommend adding if asset shows significant positive alpha vs benchmark
        if alpha >= 3.0:
            priority = "HIGH" if alpha >= 8.0 else "MEDIUM"
            if is_india:
                rationale = (
                    f"Outperforming NSE NIFTY-50 by {alpha:+.2f}% over 1 month ({ret_1m:+.2f}% vs index {bm_ret:+.2f}%). "
                    f"High-liquidity Indian constituent provides robust domestic momentum and cross-market diversification."
                )
            else:
                rationale = (
                    f"Outperforming NASDAQ Composite by {alpha:+.2f}% over 1 month ({ret_1m:+.2f}% vs index {bm_ret:+.2f}%). "
                    f"Leading tech momentum driver with strong relative strength vs broader market."
                )

            recommendations.append({
                "symbol": sym,
                "name": NAME_MAP.get(sym, sym),
                "action": "ADD",
                "priority": priority,
                "market": "India" if is_india else "US",
                "exchange": exchange_label,
                "benchmark": bm_name,
                "benchmark_symbol": "^NSEI" if is_india else "^IXIC",
                "benchmark_return_1m_pct": bm_ret,
                "return_1m_pct": ret_1m,
                "alpha_pct": alpha,
                "volatility_pct": volatilities.get(sym, 28.0),
                "price_native": price_native,
                "native_currency": native_curr,
                "price_base": price_base,
                "currency": base_currency,
                "is_held": False,
                "holding_id": None,
                "quantity_held": 0.0,
                "rationale": rationale,
            })

    # Sort: Action priority (ADD and REMOVE first, sorted by absolute alpha descending)
    action_order = {"ADD": 0, "REMOVE": 1, "TRIM": 2, "HOLD": 3}
    recommendations.sort(
        key=lambda r: (action_order.get(r["action"], 9), -abs(r["alpha_pct"]))
    )

    counts = {
        "total": len(recommendations),
        "add": sum(1 for r in recommendations if r["action"] == "ADD"),
        "remove": sum(1 for r in recommendations if r["action"] in ("REMOVE", "TRIM")),
        "hold": sum(1 for r in recommendations if r["action"] == "HOLD"),
    }

    return {
        "as_of": datetime.now(UTC).strftime("%Y-%m-%d"),
        "base_currency": base_currency,
        "benchmarks": {
            "nasdaq": {
                "symbol": "^IXIC",
                "name": "NASDAQ Composite",
                "return_1m_pct": bm_nasdaq_ret,
            },
            "nifty": {
                "symbol": "^NSEI",
                "name": "NSE NIFTY-50",
                "return_1m_pct": bm_nifty_ret,
            },
        },
        "counts": counts,
        "recommendations": recommendations,
        "is_stale": is_stale,
        "stale_timestamp": stale_time,
    }
