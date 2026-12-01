"""
PortfolioLens - Rebuild raw combined dataset
BACSE301 Exploratory Data Analysis - Project Review

Reads US data and Indian NIFTY-50 data, ensuring PrevClose is retained and verified
for split/bonus adjustments on ex-dates so returns are accurate and free of artificial
-50% to -90% split spikes.
"""
import os
import zipfile

import pandas as pd

US_TICKERS = ['AAPL', 'MSFT', 'GOOGL', 'AMZN', 'JPM', 'JNJ', 'V', 'WMT', 'NVDA', 'KO']
INDIA_TICKERS = ['RELIANCE', 'TCS', 'INFY', 'HDFCBANK', 'ICICIBANK',
                 'SBIN', 'ITC', 'HINDUNILVR', 'MARUTI', 'SUNPHARMA']

SPLIT_FACTORS = {
    ('RELIANCE', '2009-11-26'): 2.0,   # 1:1 bonus
    ('RELIANCE', '2017-09-07'): 2.0,   # 1:1 bonus
    ('TCS', '2006-07-28'): 2.0,        # 1:1 bonus
    ('TCS', '2009-06-16'): 2.0,        # 1:1 bonus
    ('TCS', '2018-05-31'): 2.0,        # 1:1 bonus
    ('INFY', '2000-01-27'): 2.0,       # 2:1 split
    ('INFY', '2004-07-01'): 4.0,       # 3:1 bonus
    ('INFY', '2006-07-13'): 2.0,       # 1:1 bonus
    ('INFY', '2014-12-02'): 2.0,       # 1:1 bonus
    ('INFY', '2015-06-15'): 2.0,       # 1:1 bonus
    ('INFY', '2018-09-04'): 2.0,       # 1:1 bonus
    ('HDFCBANK', '2011-07-14'): 5.0,   # 1:5 split
    ('HDFCBANK', '2019-09-19'): 2.0,   # 1:2 split
    ('ICICIBANK', '2014-12-04'): 5.0,  # 1:5 split
    ('SBIN', '2014-11-20'): 10.0,      # 1:10 split
    ('ITC', '2005-09-21'): 15.0,       # 1:10 split & 1:2 bonus
    ('ITC', '2010-08-03'): 2.0,        # 1:1 bonus
    ('ITC', '2016-07-01'): 1.5,        # 1:2 bonus
    ('HINDUNILVR', '2000-07-05'): 10.0,# 1:10 split
    ('SUNPHARMA', '2000-03-08'): 3.0,  # 1:3 bonus
    ('SUNPHARMA', '2003-01-13'): 2.0,  # 1:1 bonus
    ('SUNPHARMA', '2004-05-27'): 2.0,  # 1:1 bonus
    ('SUNPHARMA', '2010-11-25'): 5.0,  # 1:5 split
    ('SUNPHARMA', '2013-07-29'): 2.0,  # 1:1 bonus
}


def rebuild_raw():
    # 1. Load US data from existing raw file (which has clean S&P 500 2012-2017)
    existing_raw = pd.read_csv("portfoliolens_raw_combined.csv")
    us = existing_raw[existing_raw['Market'] == 'US'].copy()
    us['Date'] = pd.to_datetime(us['Date'])
    us = us.sort_values(['Symbol', 'Date']).reset_index(drop=True)
    # Compute PrevClose for US since US data is already split-adjusted
    us['PrevClose'] = us.groupby('Symbol')['Close'].shift(1)
    # For the first row of each symbol, PrevClose can match Open or NaN
    print(f"US data: {len(us)} rows across {us['Symbol'].nunique()} tickers")

    # 2. Load India data from zip archive
    zip_path = "NIFTY-Stock-Market-Prediction-main.zip"
    if not os.path.exists(zip_path):
        raise FileNotFoundError(f"Missing {zip_path}")

    india_frames = []
    with zipfile.ZipFile(zip_path) as z:
        for ticker in INDIA_TICKERS:
            csv_name = f"NIFTY-Stock-Market-Prediction-main/data/{ticker}.csv"
            if csv_name not in z.namelist():
                print(f"Warning: {csv_name} not found in zip")
                continue
            d = pd.read_csv(z.open(csv_name))
            d['Date'] = pd.to_datetime(d['Date'])
            d = d.sort_values('Date').reset_index(drop=True)
            d['Symbol'] = ticker
            d['Market'] = 'India'
            d = d.rename(columns={'Prev Close': 'PrevClose'})

            # Adjust PrevClose on verified split/bonus corporate action dates
            for idx, row in d.iterrows():
                d_str = row['Date'].strftime('%Y-%m-%d')
                key = (ticker, d_str)
                if key in SPLIT_FACTORS:
                    factor = SPLIT_FACTORS[key]
                    d.at[idx, 'PrevClose'] = row['PrevClose'] / factor
                elif row['PrevClose'] > 0 and row['Close'] > 0:
                    # Generic safeguard for any other split day with |raw jump| > 30%
                    ratio = row['PrevClose'] / row['Close']
                    for candidate in [1.5, 2.0, 3.0, 4.0, 5.0, 10.0, 15.0]:
                        if abs(ratio - candidate) / candidate < 0.12:
                            d.at[idx, 'PrevClose'] = row['PrevClose'] / candidate
                            break

            cols_to_keep = ['Date', 'Symbol', 'Open', 'High', 'Low', 'Close', 'PrevClose', 'VWAP', 'Volume', 'Market']
            india_frames.append(d[cols_to_keep])

    india = pd.concat(india_frames, ignore_index=True)
    print(f"India data: {len(india)} rows across {india['Symbol'].nunique()} tickers")

    # Combine US and India
    combined = pd.concat([us, india], ignore_index=True)
    combined['Date'] = pd.to_datetime(combined['Date'])
    combined = combined.sort_values(['Symbol', 'Date']).reset_index(drop=True)

    combined.to_csv("portfoliolens_raw_combined.csv", index=False)
    print(f"Saved portfoliolens_raw_combined.csv - {combined.shape[0]} rows, {combined.shape[1]} columns")


if __name__ == '__main__':
    rebuild_raw()
