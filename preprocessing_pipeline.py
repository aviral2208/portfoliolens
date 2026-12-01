"""
PortfolioLens - Data Preprocessing Pipeline
BACSE301 Exploratory Data Analysis - Project Review

Input : portfoliolens_raw_combined.csv  (US S&P500 + India NIFTY-50 subset, 63,594 records)
Output: portfoliolens_cleaned.csv       (preprocessed, feature-engineered dataset)
"""
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

df = pd.read_csv('portfoliolens_raw_combined.csv', parse_dates=['Date'])
df = df.sort_values(['Symbol', 'Date']).reset_index(drop=True)

# 1. Missing value handling (forward-fill then back-fill within each stock's series)
cols_to_fill = ['Open', 'High', 'Low', 'Close']
if 'PrevClose' in df.columns:
    cols_to_fill.append('PrevClose')

df[cols_to_fill] = (
    df.groupby('Symbol')[cols_to_fill]
      .transform(lambda s: s.ffill().bfill())
)

# 2. Duplicate removal
df = df.drop_duplicates(subset=['Symbol', 'Date'])

# 3. Feature engineering
# Use PrevClose for Daily_Return so split/bonus days reflect true economic returns
if 'PrevClose' in df.columns:
    df['Daily_Return'] = (df['Close'] / df['PrevClose']) - 1
    # Fallback to pct_change if PrevClose was invalid
    fallback = df.groupby('Symbol')['Close'].pct_change()
    df['Daily_Return'] = df['Daily_Return'].where(df['PrevClose'].notna() & (df['PrevClose'] > 0), fallback)
else:
    df['Daily_Return'] = df.groupby('Symbol')['Close'].pct_change()

df['MA_7'] = df.groupby('Symbol')['Close'].transform(lambda s: s.rolling(7, min_periods=1).mean())
df['MA_30'] = df.groupby('Symbol')['Close'].transform(lambda s: s.rolling(30, min_periods=1).mean())
df['Volatility_30'] = df.groupby('Symbol')['Daily_Return'].transform(lambda s: s.rolling(30, min_periods=5).std())

# 4. Outlier detection on Daily_Return (per symbol)
def zscore_outliers(s):
    std = s.std()
    if std == 0 or np.isnan(std):
        return pd.Series(False, index=s.index)
    z = (s - s.mean()) / std
    return z.abs() > 3

def iqr_outliers(s):
    q1, q3 = s.quantile(0.25), s.quantile(0.75)
    iqr = q3 - q1
    return (s < q1 - 1.5 * iqr) | (s > q3 + 1.5 * iqr)

def iforest_outliers_group(group):
    series = group['Daily_Return']
    valid_mask = series.notna()
    out = pd.Series(False, index=group.index)
    if valid_mask.sum() > 20:
        X = series[valid_mask].values.reshape(-1, 1)
        iso = IsolationForest(contamination=0.015, random_state=42)
        preds = iso.fit_predict(X)
        out.loc[valid_mask] = (preds == -1)
    return out

df['Outlier_Zscore'] = df.groupby('Symbol')['Daily_Return'].transform(zscore_outliers)
df['Outlier_IQR'] = df.groupby('Symbol')['Daily_Return'].transform(iqr_outliers)

# Run Isolation Forest per symbol
iforest_results = []
for sym, group in df.groupby('Symbol', group_keys=False):
    iforest_results.append(iforest_outliers_group(group))
df['Outlier_IForest'] = pd.concat(iforest_results).reindex(df.index)

# 5. Feature scaling (Min-Max on Close, per symbol)
df['Close_MinMax'] = df.groupby('Symbol')['Close'].transform(lambda s: (s - s.min()) / (s.max() - s.min()))

df.to_csv('portfoliolens_cleaned.csv', index=False)
print(f"Cleaned dataset: {df.shape[0]} rows x {df.shape[1]} columns")
print("Outlier summary:")
print(f"  Z-score outliers: {df['Outlier_Zscore'].sum()}")
print(f"  IQR outliers:     {df['Outlier_IQR'].sum()}")
print(f"  IForest outliers: {df['Outlier_IForest'].sum()}")
