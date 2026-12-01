"""
PortfolioLens - Quantitative Portfolio Analytics Module
Joint US & Indian multi-market analytics with full covariance, risk decomposition,
lagged correlation, PCA loadings, rolling correlation, drawdowns, and market betas.
"""
import numpy as np
import pandas as pd
import scipy.stats as stats
from sklearn.decomposition import PCA


def calculate_portfolio_analytics(
    px_df: pd.DataFrame,
    weights_dict: dict[str, float],
    benchmark_df: pd.DataFrame | None = None
) -> dict:
    """
    px_df: DataFrame of adjusted close prices (index=datetime, columns=symbols)
    weights_dict: {symbol: value_or_weight}
    """
    valid_symbols = [s for s in px_df.columns if s in weights_dict and weights_dict[s] > 0]
    if len(valid_symbols) < 2:
        raise ValueError("At least 2 valid assets with positive weights are required for portfolio analysis.")

    # Normalize weights so they sum to 1.0
    raw_weights = np.array([float(weights_dict[s]) for s in valid_symbols])
    total_val = raw_weights.sum()
    if total_val <= 0:
        raise ValueError("Total portfolio value must be greater than zero.")
    w = raw_weights / total_val

    # Daily returns on common trading days (inner join)
    common_px = px_df[valid_symbols].dropna()
    if len(common_px) < 15:
        raise ValueError(f"Insufficient common trading days ({len(common_px)}). Need at least 15 days.")

    returns_df = common_px.pct_change().dropna()
    n_days = len(returns_df)

    # 1. Covariance and Volatility (Annualized with 252 trading days)
    cov_daily = returns_df.cov().values
    cov_annual = cov_daily * 252
    port_var = float(w @ cov_annual @ w)
    port_vol = float(np.sqrt(max(port_var, 1e-12)))

    asset_vols = np.sqrt(np.diag(cov_annual))
    weighted_asset_vol = float((w * asset_vols).sum())

    # 2. Diversification Ratio & Simple Score
    # DR = sum(w_i * vol_i) / port_vol (>= 1.0)
    div_ratio = round(float(weighted_asset_vol / port_vol), 3) if port_vol > 0 else 1.0

    # Pairwise correlation
    corr_matrix_df = returns_df.corr().round(3)
    n = len(valid_symbols)
    upper_tri = np.triu_indices(n, 1)
    avg_corr = float(corr_matrix_df.values[upper_tri].mean()) if len(upper_tri[0]) > 0 else 1.0
    simple_div_score = round(max(0.0, min(100.0, (1.0 - avg_corr) * 100.0)), 1)

    # 3. Risk Contributions (Euler Decomposition)
    # MCR_i = (cov * w)_i / port_vol
    # RC_i = w_i * MCR_i
    # sum(RC_i) == port_vol
    marginal_risk = (cov_annual @ w) / port_vol if port_vol > 0 else np.zeros(n)
    risk_contrib_abs = w * marginal_risk
    risk_contrib_pct = (risk_contrib_abs / port_vol * 100.0) if port_vol > 0 else np.zeros(n)

    risk_contrib_list = []
    for i, s in enumerate(valid_symbols):
        is_india = s.endswith(".NS") or s.endswith(".BO")
        risk_contrib_list.append({
            "symbol": s,
            "market": "India" if is_india else "US",
            "weight": round(float(w[i]), 4),
            "weight_pct": round(float(w[i] * 100.0), 2),
            "annual_vol_pct": round(float(asset_vols[i] * 100.0), 2),
            "marginal_risk": round(float(marginal_risk[i] * 100.0), 2),
            "risk_contrib_pct": round(float(risk_contrib_pct[i]), 2),
        })

    # 4. Lagged Correlation Matrix (India t+1 vs US t)
    lagged_corr_df = pd.DataFrame(index=valid_symbols, columns=valid_symbols, dtype=float)
    for s1 in valid_symbols:
        s1_in = s1.endswith(".NS") or s1.endswith(".BO")
        for s2 in valid_symbols:
            s2_in = s2.endswith(".NS") or s2.endswith(".BO")
            if s1 == s2:
                lagged_corr_df.loc[s1, s2] = 1.0
            elif s1_in == s2_in:
                lagged_corr_df.loc[s1, s2] = float(returns_df[s1].corr(returns_df[s2]))
            else:
                # Cross-market
                india_s = s1 if s1_in else s2
                us_s = s2 if s1_in else s1
                s_us = returns_df[us_s].iloc[:-1].values
                s_in_next = returns_df[india_s].iloc[1:].values
                if len(s_us) > 2:
                    r = np.corrcoef(s_us, s_in_next)[0, 1]
                    lagged_corr_df.loc[s1, s2] = round(float(r), 3)
                else:
                    lagged_corr_df.loc[s1, s2] = 0.0

    # 5. 5-day Return Correlation Matrix
    ret_5d = ((1 + returns_df).rolling(5).apply(np.prod, raw=True) - 1).dropna()
    corr_5d_df = ret_5d.corr().round(3) if len(ret_5d) > 5 else corr_matrix_df

    # 6. PCA of Common-Date Standardized Returns
    X = returns_df.values
    X_std = (X - X.mean(axis=0)) / (X.std(axis=0) + 1e-9)
    n_components = min(len(valid_symbols), 5)
    pca = PCA(n_components=n_components)
    pca.fit(X_std)
    exp_var = (pca.explained_variance_ratio_ * 100.0).round(2).tolist()
    loadings = pca.components_[:2].T  # shape (n_assets, 2)
    pca_points = []
    for i, s in enumerate(valid_symbols):
        pca_points.append({
            "symbol": s,
            "market": "India" if s.endswith(".NS") or s.endswith(".BO") else "US",
            "pc1": round(float(loadings[i, 0]), 4),
            "pc2": round(float(loadings[i, 1]), 4) if loadings.shape[1] > 1 else 0.0,
        })

    # 7. Portfolio Returns and Max Drawdown
    port_daily_ret = (returns_df * w).sum(axis=1)
    cum_returns = (1 + port_daily_ret).cumprod()
    running_max = np.maximum.accumulate(cum_returns)
    drawdowns = (cum_returns - running_max) / running_max
    max_drawdown = float(drawdowns.min())

    # 8. Beta vs Benchmarks (^GSPC for US, ^NSEI for India)
    beta_sp500 = None
    beta_nifty = None
    if benchmark_df is not None and not benchmark_df.empty:
        b_aligned = benchmark_df.reindex(returns_df.index).dropna()
        common_idx = b_aligned.index.intersection(returns_df.index)
        if len(common_idx) > 10:
            p_ret = port_daily_ret.loc[common_idx]
            if "^GSPC" in b_aligned.columns:
                gspc_ret = b_aligned.loc[common_idx, "^GSPC"].pct_change().dropna()
                idx_g = p_ret.index.intersection(gspc_ret.index)
                if len(idx_g) > 10 and np.var(gspc_ret.loc[idx_g]) > 1e-9:
                    cov_m = np.cov(p_ret.loc[idx_g], gspc_ret.loc[idx_g])[0, 1]
                    beta_sp500 = round(float(cov_m / np.var(gspc_ret.loc[idx_g])), 2)
            if "^NSEI" in b_aligned.columns:
                nsei_ret = b_aligned.loc[common_idx, "^NSEI"].pct_change().dropna()
                idx_n = p_ret.index.intersection(nsei_ret.index)
                if len(idx_n) > 10 and np.var(nsei_ret.loc[idx_n]) > 1e-9:
                    cov_m = np.cov(p_ret.loc[idx_n], nsei_ret.loc[idx_n])[0, 1]
                    beta_nifty = round(float(cov_m / np.var(nsei_ret.loc[idx_n])), 2)

    return {
        "symbols": valid_symbols,
        "weights": [round(float(x), 4) for x in w],
        "annual_vol_pct": round(port_vol * 100.0, 2),
        "diversification_ratio": div_ratio,
        "simple_diversification_score": simple_div_score,
        "avg_pairwise_corr": round(avg_corr, 3),
        "trading_days_used": n_days,
        "max_drawdown_pct": round(max_drawdown * 100.0, 2),
        "beta_sp500": beta_sp500,
        "beta_nifty": beta_nifty,
        "risk_contributions": risk_contrib_list,
        "corr_same_day": [[round(float(v), 3) for v in row] for row in corr_matrix_df.values],
        "corr_lagged": [[round(float(v), 3) for v in row] for row in lagged_corr_df.values],
        "corr_5d": [[round(float(v), 3) for v in row] for row in corr_5d_df.values],
        "pca": {
            "explained_variance_pct": exp_var,
            "points": pca_points,
        },
        "drawdown_series": {
            "dates": [d.strftime("%Y-%m-%d") for d in drawdowns.index],
            "values": [round(float(v * 100.0), 2) for v in drawdowns.values],
        },
        "tail_risk": calculate_distribution_tail_risk(returns_df, w, valid_symbols),
    }


def calculate_distribution_tail_risk(
    returns_df: pd.DataFrame,
    w: np.ndarray,
    symbols: list[str]
) -> dict:
    """
    Computes statistical moments (Mean, Vol, Skewness, Excess Kurtosis),
    Jarque-Bera normality hypothesis test, and Downside Tail Risk (VaR & CVaR / Expected Shortfall)
    for individual assets and the combined multi-market portfolio.
    Also produces binned histogram distributions with theoretical Gaussian curves.
    """
    port_daily_ret = (returns_df[symbols] * w).sum(axis=1)

    asset_moments = []
    histograms = {}

    series_map = {s: returns_df[s] for s in symbols}
    series_map["PORTFOLIO"] = port_daily_ret

    for name, s_ret in series_map.items():
        arr = s_ret.dropna().values
        if len(arr) < 5:
            continue

        mean_d = float(np.mean(arr))
        std_d = float(np.std(arr, ddof=1)) if len(arr) > 1 else float(np.std(arr))
        mean_ann = float(mean_d * 252.0 * 100.0)
        vol_ann = float(std_d * np.sqrt(252.0) * 100.0)

        # Higher moments (Fisher definition: normal excess kurtosis = 0)
        sk = float(stats.skew(arr))
        kt = float(stats.kurtosis(arr))

        # Jarque-Bera test
        jb_stat, jb_pval = stats.jarque_bera(arr)
        is_normal = bool(jb_pval >= 0.05)

        # 95% Historical VaR and CVaR
        var_threshold = float(np.percentile(arr, 5))
        tail_losses = arr[arr <= var_threshold]
        cvar = float(tail_losses.mean()) if len(tail_losses) > 0 else var_threshold

        var_95_pct = round(float(var_threshold * 100.0), 2)
        cvar_95_pct = round(float(cvar * 100.0), 2)
        worst_1d = round(float(np.min(arr) * 100.0), 2)
        best_1d = round(float(np.max(arr) * 100.0), 2)

        is_india = name.endswith(".NS") or name.endswith(".BO")
        market_label = "Portfolio" if name == "PORTFOLIO" else ("India" if is_india else "US")

        moment_record = {
            "symbol": name,
            "market": market_label,
            "mean_daily_pct": round(mean_d * 100.0, 3),
            "mean_annual_pct": round(mean_ann, 2),
            "vol_annual_pct": round(vol_ann, 2),
            "skewness": round(sk, 2),
            "excess_kurtosis": round(kt, 2),
            "jb_stat": round(float(jb_stat), 2),
            "jb_pvalue": round(float(jb_pval), 5),
            "is_normal": is_normal,
            "normality_label": "Normal-Consistent" if is_normal else "Non-Normal (Fat Tails)",
            "var_95_pct": var_95_pct,
            "cvar_95_pct": cvar_95_pct,
            "worst_1d_pct": worst_1d,
            "best_1d_pct": best_1d,
            "sample_size": len(arr),
        }
        asset_moments.append(moment_record)

        # Generate Histogram (24 bins) and theoretical Gaussian curve points
        r_pct = arr * 100.0
        min_x = max(float(np.min(r_pct)), float(np.percentile(r_pct, 0.5)) - 1.0)
        max_x = min(float(np.max(r_pct)), float(np.percentile(r_pct, 99.5)) + 1.0)
        if max_x <= min_x:
            max_x = min_x + 1.0
        n_bins = 24
        bin_edges = np.linspace(min_x, max_x, n_bins + 1)
        counts, _ = np.histogram(r_pct, bins=bin_edges)

        bin_centers = 0.5 * (bin_edges[:-1] + bin_edges[1:])
        bin_width = bin_edges[1] - bin_edges[0]
        total_count = len(r_pct)

        # Theoretical Normal PDF scaled to frequency count
        mu_pct = mean_d * 100.0
        sigma_pct = std_d * 100.0 if std_d > 1e-9 else 1.0
        normal_curve = []
        for x_val in np.linspace(min_x, max_x, 50):
            pdf_val = float(stats.norm.pdf(x_val, loc=mu_pct, scale=sigma_pct))
            expected_count = pdf_val * bin_width * total_count
            normal_curve.append({"x": round(float(x_val), 2), "y": round(expected_count, 2)})

        bins_data = []
        for i in range(n_bins):
            bins_data.append({
                "x0": round(float(bin_edges[i]), 2),
                "x1": round(float(bin_edges[i + 1]), 2),
                "center": round(float(bin_centers[i]), 2),
                "count": int(counts[i]),
            })

        histograms[name] = {
            "bins": bins_data,
            "normal_curve": normal_curve,
            "mean_pct": round(mu_pct, 2),
            "std_pct": round(sigma_pct, 2),
            "var_95_pct": var_95_pct,
            "cvar_95_pct": cvar_95_pct,
            "min_x": round(min_x, 2),
            "max_x": round(max_x, 2),
        }

    port_summary = next((m for m in asset_moments if m["symbol"] == "PORTFOLIO"), asset_moments[0])

    return {
        "portfolio_summary": port_summary,
        "asset_moments": asset_moments,
        "histograms": histograms,
    }


def calculate_rolling_correlation(
    px_df: pd.DataFrame,
    symbol1: str,
    symbol2: str,
    window: int = 60
) -> dict:
    """Calculates rolling 60-day correlation between two chosen holdings."""
    if symbol1 not in px_df.columns or symbol2 not in px_df.columns:
        raise ValueError(f"Both {symbol1} and {symbol2} must be present in price data.")

    pair_px = px_df[[symbol1, symbol2]].dropna()
    pair_ret = pair_px.pct_change().dropna()
    if len(pair_ret) < window:
        raise ValueError(f"Need at least {window} overlapping trading days; found {len(pair_ret)}.")

    rolling_corr = pair_ret[symbol1].rolling(window).corr(pair_ret[symbol2]).dropna()
    return {
        "symbol1": symbol1,
        "symbol2": symbol2,
        "window": window,
        "dates": [d.strftime("%Y-%m-%d") for d in rolling_corr.index],
        "values": [round(float(v), 3) for v in rolling_corr.values],
    }
