"""
PortfolioLens - Visualization Generator
BACSE301 Exploratory Data Analysis - Project Review

Reads portfoliolens_cleaned.csv and produces graphical EDA outputs:
  1. Normalized price trend comparison (US vs India sample stocks)
  2. Daily return distribution (histogram)
  3. Correlation heatmap across all 20 holdings (based on Daily_Return)
  4. Rolling 30-day volatility over time (sample stocks)
  5. Outlier scatter plot (flagged return-outlier days)
"""
import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import seaborn as sns

plt.rcParams.update({"figure.dpi": 130, "font.size": 9})
sns.set_style("whitegrid")

df = pd.read_csv("portfoliolens_cleaned.csv", parse_dates=["Date"])

US_SAMPLE = ["AAPL", "MSFT", "NVDA"]
IN_SAMPLE = ["RELIANCE", "TCS", "HDFCBANK"]

# ---------- 1. Normalized price trend ----------
fig, ax = plt.subplots(figsize=(7.5, 4))
for sym in US_SAMPLE + IN_SAMPLE:
    d = df[df["Symbol"] == sym].sort_values("Date")
    norm = d["Close"] / d["Close"].iloc[0] * 100
    style = "-" if sym in US_SAMPLE else "--"
    ax.plot(d["Date"], norm, style, label=sym, linewidth=1.2)
ax.set_title("Normalized Closing Price (Base = 100) — US (solid) vs India (dashed)")
ax.set_xlabel("Date")
ax.set_ylabel("Indexed Price")
ax.legend(fontsize=7, ncol=2)
fig.tight_layout()
fig.savefig("chart_price_trend.png")
plt.close(fig)

# ---------- 2. Daily return distribution ----------
fig, ax = plt.subplots(figsize=(7.5, 4))
sns.histplot(df["Daily_Return"].dropna(), bins=120, kde=True, ax=ax, color="#3b6fa0")
ax.set_xlim(-0.15, 0.15)
ax.set_title("Distribution of Daily Returns (All 20 Holdings, Both Markets)")
ax.set_xlabel("Daily Return")
ax.set_ylabel("Frequency")
fig.tight_layout()
fig.savefig("chart_return_distribution.png")
plt.close(fig)

# ---------- 3. Correlation heatmap ----------
pivot = df.pivot_table(index="Date", columns="Symbol", values="Daily_Return")
corr = pivot.corr()
fig, ax = plt.subplots(figsize=(7.5, 6.5))
sns.heatmap(corr, cmap="RdBu_r", center=0, annot=True, fmt=".2f",
            annot_kws={"size": 6}, square=True, ax=ax, cbar_kws={"shrink": 0.8})
ax.set_title("Correlation Heatmap — Daily Returns Across Holdings")
fig.tight_layout()
fig.savefig("chart_correlation_heatmap.png")
plt.close(fig)

# ---------- 4. Rolling 30-day volatility ----------
fig, ax = plt.subplots(figsize=(7.5, 4))
for sym in US_SAMPLE + IN_SAMPLE:
    d = df[df["Symbol"] == sym].sort_values("Date")
    style = "-" if sym in US_SAMPLE else "--"
    ax.plot(d["Date"], d["Volatility_30"], style, label=sym, linewidth=1)
ax.set_title("30-Day Rolling Volatility of Returns — US (solid) vs India (dashed)")
ax.set_xlabel("Date")
ax.set_ylabel("Volatility (Std. Dev. of Returns)")
ax.legend(fontsize=7, ncol=2)
fig.tight_layout()
fig.savefig("chart_volatility.png")
plt.close(fig)

# ---------- 5. Outlier scatter (IQR-flagged days) ----------
fig, ax = plt.subplots(figsize=(7.5, 4))
sample = df[df["Symbol"].isin(US_SAMPLE + IN_SAMPLE)]
normal = sample[~sample["Outlier_IQR"]]
outliers = sample[sample["Outlier_IQR"]]
ax.scatter(normal["Date"], normal["Daily_Return"], s=4, alpha=0.25, color="grey", label="Normal")
ax.scatter(outliers["Date"], outliers["Daily_Return"], s=10, color="crimson", label="IQR Outlier")
ax.set_title("Flagged Return Outliers (IQR Method) — Sample Holdings")
ax.set_xlabel("Date")
ax.set_ylabel("Daily Return")
ax.legend(fontsize=8)
fig.tight_layout()
fig.savefig("chart_outliers.png")
plt.close(fig)

print("Saved 5 charts: chart_price_trend.png, chart_return_distribution.png, "
      "chart_correlation_heatmap.png, chart_volatility.png, chart_outliers.png")
