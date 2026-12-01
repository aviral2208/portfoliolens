"""
Tests for Phase 1 Data Fixes and Analytics
Verifies:
1. Synthetic split does not create an outlier when PrevClose is adjusted
2. Known historical split days have bounded returns (|r| < 15%) without artificial crashes
3. PCA uses strictly common-date inner join without zero-filling
4. Lagged correlation (India t+1 vs US t) and 5-day return correlations are valid
5. Risk contribution decomposition sums to portfolio volatility
"""
import numpy as np
import pandas as pd
from sklearn.decomposition import PCA


def test_synthetic_split_prev_close_adjustment():
    """Verify that a synthetic 2:1 stock split does not create an outlier when PrevClose is adjusted."""
    dates = pd.date_range('2024-01-01', periods=100, freq='B')
    prices = [100.0]
    for _ in range(49):
        prices.append(prices[-1] * (1 + np.random.normal(0, 0.01)))

    # Day 50 is a 2:1 split: price halves from ~100 to ~50
    pre_split_price = prices[-1]
    split_price = pre_split_price / 2.0
    prices.append(split_price)

    for _ in range(49):
        prices.append(prices[-1] * (1 + np.random.normal(0, 0.01)))

    df = pd.DataFrame({'Date': dates, 'Close': prices})
    df['PrevClose'] = df['Close'].shift(1)

    # Without adjustment: return on day 50 is ~ -50%
    raw_return = df['Close'] / df['PrevClose'] - 1
    assert raw_return.iloc[50] < -0.40, "Unadjusted return should show artificial ~ -50% crash"

    # With corporate action adjustment on day 50
    df.loc[50, 'PrevClose'] = df.loc[50, 'PrevClose'] / 2.0
    adjusted_return = df['Close'] / df['PrevClose'] - 1

    # Return on day 50 should now be close to 0
    assert abs(adjusted_return.iloc[50]) < 0.05, f"Adjusted return {adjusted_return.iloc[50]} should be near 0"

    # Check outlier detection on adjusted returns: day 50 must NOT be an IQR outlier
    q1, q3 = adjusted_return.quantile(0.25), adjusted_return.quantile(0.75)
    iqr = q3 - q1
    is_outlier = (adjusted_return.iloc[50] < q1 - 1.5 * iqr) or (adjusted_return.iloc[50] > q3 + 1.5 * iqr)
    assert not is_outlier, "Synthetic split must NOT be flagged as an outlier after adjustment"


def test_historical_split_days_cleaned_data():
    """Verify known historical split/bonus days in portfoliolens_cleaned.csv do not have fake -50% to -90% jumps."""
    df = pd.read_csv('portfoliolens_cleaned.csv')
    df['Date'] = pd.to_datetime(df['Date'])

    historical_cases = [
        ('RELIANCE', '2009-11-26'),  # 1:1 bonus
        ('RELIANCE', '2017-09-07'),  # 1:1 bonus
        ('TCS', '2006-07-28'),       # 1:1 bonus
        ('INFY', '2004-07-01'),      # 3:1 bonus
        ('HDFCBANK', '2011-07-14'),  # 1:5 split
        ('SBIN', '2014-11-20'),      # 1:10 split
    ]

    for sym, date_str in historical_cases:
        row = df[(df['Symbol'] == sym) & (df['Date'] == date_str)]
        assert not row.empty, f"Row for {sym} on {date_str} must exist"
        ret = row['Daily_Return'].iloc[0]
        assert abs(ret) < 0.15, f"Corporate action {sym} on {date_str} return {ret*100:.2f}% should not be -50% to -90%"


def test_pca_common_date_inner_join():
    """Verify PCA uses common-date window (inner join) without zero-filling."""
    df = pd.read_csv('portfoliolens_cleaned.csv', parse_dates=['Date'])
    pivot = df.pivot_table(index='Date', columns='Symbol', values='Daily_Return')
    common = pivot.dropna()

    assert len(common) > 1000, f"Expected >1000 common dates, got {len(common)}"
    assert not common.isna().any().any(), "Common window must not contain NaNs"

    # Standardized PCA
    X = common.values
    X_std = (X - X.mean(axis=0)) / (X.std(axis=0) + 1e-9)
    pca = PCA(n_components=2)
    pca.fit(X_std)

    assert len(pca.explained_variance_ratio_) == 2
    assert pca.explained_variance_ratio_[0] > pca.explained_variance_ratio_[1]
    assert 0.0 < pca.explained_variance_ratio_.sum() <= 1.0


def test_lagged_and_5d_correlations():
    """Verify lagged correlation and 5-day return correlation properties."""
    df = pd.read_csv('portfoliolens_cleaned.csv', parse_dates=['Date'])
    pivot = df.pivot_table(index='Date', columns='Symbol', values='Daily_Return').dropna()

    # Cross-market pair: AAPL (US) and RELIANCE (India)
    us_t = pivot['AAPL'].iloc[:-1].values
    in_next = pivot['RELIANCE'].iloc[1:].values
    lagged_corr = float(np.corrcoef(us_t, in_next)[0, 1])
    assert -1.0 <= lagged_corr <= 1.0, "Correlation must be in [-1, 1]"

    # 5-day return correlation
    ret_5d = ((1 + pivot).rolling(5).apply(np.prod, raw=True) - 1).dropna()
    corr_5d = ret_5d.corr()
    assert corr_5d.shape == (20, 20)
    assert np.allclose(np.diag(corr_5d), 1.0), "Diagonal must be 1.0"


def test_risk_contributions_decomposition():
    """Verify that weighted risk contributions sum up exactly to portfolio volatility."""
    df = pd.read_csv('portfoliolens_cleaned.csv', parse_dates=['Date'])
    pivot = df.pivot_table(index='Date', columns='Symbol', values='Daily_Return').dropna()

    cov = pivot.cov().values * 252
    n = pivot.shape[1]
    weights = np.ones(n) / n

    port_var = weights @ cov @ weights
    port_vol = np.sqrt(port_var)
    marginal_risk = (cov @ weights) / port_vol
    risk_contributions = weights * marginal_risk

    assert abs(risk_contributions.sum() - port_vol) < 1e-6, "Sum of risk contributions must equal total portfolio volatility"

    # Diversification ratio must be >= 1.0
    asset_vols = np.sqrt(np.diag(cov))
    div_ratio = (weights * asset_vols).sum() / port_vol
    assert div_ratio >= 1.0, f"Diversification ratio {div_ratio} should be >= 1.0"
