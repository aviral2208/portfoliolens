"""
PortfolioLens - Dashboard Data Builder
BACSE301 Exploratory Data Analysis - Project Review

Reads portfoliolens_cleaned.csv and produces:
  - Corrected PCA on common-date window (inner join, no zero-filling)
  - Correlation matrices: Same-Day, Lagged (India t+1 vs US t), and 5-Day returns
  - Weighted diversification metrics and risk contributions
  - Outlier detection summaries (Z-Score, IQR, Isolation Forest)
  - Output: dashboard_data.json
"""
import json
import os

import numpy as np
import pandas as pd
from sklearn.decomposition import PCA

df = pd.read_csv('portfoliolens_cleaned.csv', parse_dates=['Date'])
symbols = sorted(df['Symbol'].unique().tolist())
markets = df.groupby('Symbol')['Market'].first().to_dict()
us_symbols = [s for s in symbols if markets[s] == 'US']
in_symbols = [s for s in symbols if markets[s] == 'India']

# ---- Descriptive stats per symbol ----
desc = {}
for s in symbols:
    sub = df[df['Symbol'] == s]
    r = sub['Daily_Return'].dropna()
    desc[s] = {
        "market": markets[s],
        "mean": round(float(r.mean() * 100), 3),
        "std": round(float(r.std() * 100), 3),
        "annual_vol": round(float(r.std() * np.sqrt(252) * 100), 2),
        "skew": round(float(r.skew()), 3),
        "kurt": round(float(r.kurt()), 3),
        "min": round(float(r.min() * 100), 2),
        "max": round(float(r.max() * 100), 2),
        "outliers_zscore": int(sub['Outlier_Zscore'].sum()) if 'Outlier_Zscore' in sub.columns else 0,
        "outliers_iqr": int(sub['Outlier_IQR'].sum()) if 'Outlier_IQR' in sub.columns else 0,
        "outliers_iforest": int(sub['Outlier_IForest'].sum()) if 'Outlier_IForest' in sub.columns else 0,
    }

# ---- Pivot table of Daily Returns ----
pivot = df.pivot_table(index='Date', columns='Symbol', values='Daily_Return')

# Common-date inner join (no zero-filling)
common_pivot = pivot.dropna()
n_common_days = len(common_pivot)

# 1. Same-day correlation matrix
corr_same = common_pivot.corr().round(3)

# 2. Lagged correlation (India t+1 vs US t; intra-market same day)
# Shift India by -1 relative to US so row t pairs India t+1 with US t
lagged_matrix = pd.DataFrame(index=symbols, columns=symbols, dtype=float)
for s1 in symbols:
    for s2 in symbols:
        if s1 == s2:
            lagged_matrix.loc[s1, s2] = 1.0
        elif markets[s1] == markets[s2]:
            lagged_matrix.loc[s1, s2] = common_pivot[s1].corr(common_pivot[s2])
        else:
            # Cross market: India vs US
            india_sym = s1 if markets[s1] == 'India' else s2
            us_sym = s2 if markets[s1] == 'India' else s1
            # Align India t+1 with US t
            # Series 1: US t, Series 2: India t+1
            s_us = common_pivot[us_sym].iloc[:-1].values
            s_in_next = common_pivot[india_sym].iloc[1:].values
            r = np.corrcoef(s_us, s_in_next)[0, 1]
            lagged_matrix.loc[s1, s2] = round(float(r), 3)

# 3. 5-day return correlation matrix
ret_5d = ((1 + common_pivot).rolling(5).apply(np.prod, raw=True) - 1).dropna()
corr_5d = ret_5d.corr().round(3)

# ---- PCA on common-date standardized returns ----
X = common_pivot.values
X_std = (X - X.mean(axis=0)) / (X.std(axis=0) + 1e-9)
pca = PCA(n_components=5)
pca.fit(X_std)
explained = (pca.explained_variance_ratio_[:2] * 100).round(2)
loadings = pca.components_[:2].T  # shape (20, 2)
pca_points = [
    {"symbol": s, "market": markets[s], "pc1": round(float(loadings[i, 0]), 4), "pc2": round(float(loadings[i, 1]), 4)}
    for i, s in enumerate(symbols)
]

# ---- Equal-weight portfolio analytics on common window ----
w = np.ones(len(symbols)) / len(symbols)
cov_daily = np.cov(common_pivot.values.T)
cov_annual = cov_daily * 252
port_var = float(w @ cov_annual @ w)
port_vol = np.sqrt(port_var)
asset_vols = np.sqrt(np.diag(cov_annual))
weighted_avg_vol = float((w * asset_vols).sum())
diversification_ratio = round(float(weighted_avg_vol / port_vol), 3)
marginal_risk = (cov_annual @ w) / port_vol
risk_contributions = w * marginal_risk
risk_contrib_pct = (risk_contributions / port_vol * 100).round(2)

# Simple score (unweighted): 1 - avg pairwise correlation
upper_tri_indices = np.triu_indices(len(symbols), 1)
avg_pairwise_corr = float(corr_same.values[upper_tri_indices].mean())
simple_diversification_score = round((1 - avg_pairwise_corr) * 100, 1)

risk_contrib_list = [
    {
        "symbol": s,
        "market": markets[s],
        "weight_pct": round(float(w[i] * 100), 2),
        "volatility_pct": round(float(asset_vols[i] * 100), 2),
        "risk_contrib_pct": round(float(risk_contrib_pct[i]), 2),
    }
    for i, s in enumerate(symbols)
]

# ---- Sample timeseries for 6 assets ----
sample = ["AAPL", "MSFT", "NVDA", "RELIANCE", "TCS", "HDFCBANK"]
timeseries = {}
for s in sample:
    d = df[df['Symbol'] == s].sort_values('Date').iloc[::5]
    norm = (d['Close'] / d['Close'].iloc[0] * 100).round(2)
    timeseries[s] = {
        "dates": d['Date'].dt.strftime('%Y-%m-%d').tolist(),
        "norm_price": norm.tolist(),
        "volatility": d['Volatility_30'].fillna(0).round(4).tolist()
    }

# ---- Histogram of common returns ----
all_returns = common_pivot.values.flatten()
counts, bin_edges = np.histogram(np.clip(all_returns, -0.10, 0.10), bins=40)
histogram = {"counts": counts.tolist(), "bin_edges": bin_edges.round(4).tolist()}

# ---- Flagged Outlier Days ----
outlier_rows = df[df['Outlier_Zscore'] | df['Outlier_IQR'] | df['Outlier_IForest']].copy()
# Identify corporate action matches
SPLIT_DATES = {
    ('RELIANCE', '2009-11-26'), ('RELIANCE', '2017-09-07'),
    ('TCS', '2006-07-28'), ('TCS', '2009-06-16'), ('TCS', '2018-05-31'),
    ('INFY', '2000-01-27'), ('INFY', '2004-07-01'), ('INFY', '2006-07-13'),
    ('INFY', '2014-12-02'), ('INFY', '2015-06-15'), ('INFY', '2018-09-04'),
    ('HDFCBANK', '2011-07-14'), ('HDFCBANK', '2019-09-19'),
    ('ICICIBANK', '2014-12-04'), ('SBIN', '2014-11-20'),
    ('ITC', '2005-09-21'), ('ITC', '2010-08-03'), ('ITC', '2016-07-01'),
    ('HINDUNILVR', '2000-07-05'), ('SUNPHARMA', '2000-03-08'),
    ('SUNPHARMA', '2003-01-13'), ('SUNPHARMA', '2004-05-27'),
    ('SUNPHARMA', '2010-11-25'), ('SUNPHARMA', '2013-07-29'),
}

flagged_list = []
for _, row in outlier_rows.sort_values('Date', ascending=False).iterrows():
    d_str = row['Date'].strftime('%Y-%m-%d')
    sym = row['Symbol']
    is_corp = (sym, d_str) in SPLIT_DATES
    flagged_list.append({
        "date": d_str,
        "symbol": sym,
        "market": row['Market'],
        "return_pct": round(float(row['Daily_Return'] * 100), 2),
        "zscore": bool(row['Outlier_Zscore']),
        "iqr": bool(row['Outlier_IQR']),
        "iforest": bool(row['Outlier_IForest']),
        "corporate_action": is_corp,
    })

output = {
    "symbols": symbols,
    "markets": markets,
    "desc": desc,
    "corr_matrix": corr_same.values.tolist(),
    "corr_matrix_lagged": lagged_matrix.round(3).values.tolist(),
    "corr_matrix_5d": corr_5d.values.tolist(),
    "corr_symbols": symbols,
    "pca": {
        "explained_variance_pct": explained.tolist(),
        "points": pca_points,
        "common_trading_days": n_common_days
    },
    "portfolio_analytics": {
        "annual_vol_pct": round(float(port_vol * 100), 2),
        "diversification_ratio": diversification_ratio,
        "simple_diversification_score": simple_diversification_score,
        "avg_pairwise_corr": round(avg_pairwise_corr, 3),
        "risk_contributions": risk_contrib_list,
        "common_days": n_common_days,
    },
    "timeseries": timeseries,
    "histogram": histogram,
    "outliers": {
        "total_flagged": len(flagged_list),
        "sample": flagged_list[:200],  # first 200 for dashboard
        "counts": {
            "zscore": int(df['Outlier_Zscore'].sum()),
            "iqr": int(df['Outlier_IQR'].sum()),
            "iforest": int(df['Outlier_IForest'].sum()),
        }
    },
    "meta": {
        "total_rows": int(df.shape[0]),
        "n_symbols": len(symbols),
        "n_markets": 2,
        "common_dates_count": n_common_days,
        "common_dates_range": [common_pivot.index.min().strftime('%Y-%m-%d'), common_pivot.index.max().strftime('%Y-%m-%d')]
    }
}

with open('dashboard_data.json', 'w') as f:
    json.dump(output, f, indent=2)
print(f"Wrote dashboard_data.json ({len(json.dumps(output))/1024:.1f} KB)")

# Inject into the HTML template to produce the final standalone site
if os.path.exists('dashboard_template.html'):
    with open('dashboard_template.html', 'r', encoding='utf-8') as f:
        template = f.read()

    final_html = template.replace('__DASHBOARD_DATA__', json.dumps(output))
    with open('PortfolioLens_Dashboard.html', 'w', encoding='utf-8') as f:
        f.write(final_html)
    print(f"Wrote PortfolioLens_Dashboard.html ({len(final_html)/1024:.1f} KB)")

    app_dash = os.path.join('portfoliolens_app', 'PortfolioLens_Dashboard.html')
    with open(app_dash, 'w', encoding='utf-8') as f:
        f.write(final_html)
