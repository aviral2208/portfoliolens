# PortfolioLens — Multi-Market Equity Portfolio Analytics

PortfolioLens is a quantitative multi-market (US + India) equity portfolio analytics platform built for BACSE301 Exploratory Data Analysis.

The core premise of PortfolioLens is evaluating correlation, principal component analysis (PCA), and risk diversification **jointly across US (S&P 500) and Indian (NSE NIFTY-50) holdings** rather than treating each geographical market in isolation.

---

## 1. Quick Start

Run the entire platform with zero configuration:

```bash
pip install -r requirements.txt
python preprocessing_pipeline.py     # generates portfoliolens_cleaned.csv
python generate_dashboard_data.py    # generates dashboard_data.json & PortfolioLens_Dashboard.html
python app.py
```

*(Optional)* Generate static EDA charts (`chart_*.png`):
```bash
python generate_visualizations.py
```

Then navigate to:
- **Interactive Editorial Application:** [http://127.0.0.1:5000/](http://127.0.0.1:5000/)
- **Static Kaggle EDA Review Dashboard:** [http://127.0.0.1:5000/dashboard](http://127.0.0.1:5000/dashboard)

To run the offline test suite and linter:
```bash
pytest
ruff check .
```

---

## 2. Technical Stack

- **Backend:** Python 3.11+, Flask 3.1, Pandas, NumPy, Scikit-learn (Isolation Forest, PCA), yfinance, SQLite3 (`portfolio.db`).
- **Frontend:** Hand-written HTML5 + Vanilla CSS (CSS Custom Properties) + Vanilla ES Modules.
- **Charts:** D3.js v7.9 (vendored locally in `static/vendor/d3.min.js`), pure inline SVG sparklines.
- **Typography:** Self-hosted IBM Plex font suite (Serif, Sans, Mono) located in `static/fonts/`. No external CDN font calls.
- **Forbidden Frameworks:** Strictly zero Tailwind, Bootstrap, Material, React, Vue, icon packs, or CSS frameworks.

*Dependency Justification (Section 2):* `scikit-learn` is utilized exclusively for Isolation Forest anomaly detection and PCA dimensionality reduction; `pytest` and `ruff` provide offline test automation and strict code formatting.

---

## 3. Design Specification & Audit of Banned Items

PortfolioLens implements a printed financial report / editorial broadsheet aesthetic: light, paper-like (`--paper: #F5F2EA`), surface-paneled (`--surface: #FBF9F4`), dense, calm, and text/table-forward.

### Audit of Banned Design Elements

| Banned Element | Status | Implementation Verification |
|---|---|---|
| **Dark navy / slate backgrounds** (`#0f172a`, `#0b1020`) | **ABSENT** | Page background is light paper (`#F5F2EA`); panels are `#FBF9F4`. |
| **Blue-to-purple or color gradients** | **ABSENT** | 0 gradient declarations in CSS. All fills and strokes are solid tokens. |
| **Glassmorphism / backdrop blur** | **ABSENT** | Zero `backdrop-filter` or translucent frosted glass styling. |
| **Glow, neon, colored shadows** | **ABSENT** | Zero neon colors; high-contrast editorial ink (`#1B1A17`) and rule lines (`#D9D4C7`). |
| **Drop shadows of any kind** | **ABSENT** | Zero `box-shadow` or `drop-shadow()` anywhere in the stylesheet. |
| **Border-radius above 3px** | **ABSENT** | All border radii are explicitly `0px` or `2px`. Zero rounded cards. |
| **Rounded-card grids with big gradient KPI numbers** | **ABSENT** | Clean 12-column hairline grid. KPIs use tabular mono on paper surface. |
| **Pill badges as decoration** | **ABSENT** | Market badges use text markers (`● US`, `▲ India`). |
| **Emoji or decorative icons** | **ABSENT** | Zero emoji, zero icon fonts, zero SVG icon packs. Pure typographic symbols. |
| **Centered hero banners** | **ABSENT** | Strict left-aligned editorial wordmark and typographic navigation. |
| **Marketing buzzwords** | **ABSENT** | Zero copy like "Supercharge" or "Unlock insights". Strictly financial terminology. |
| **Inter, Poppins, Roboto as primary font** | **ABSENT** | Headings in IBM Plex Serif, UI in IBM Plex Sans, numbers in IBM Plex Mono. |
| **Lorem ipsum or placeholder stats** | **ABSENT** | 100% of numbers are computed mathematically or from live/cached market data. |
| **Skeleton shimmers or looping animation** | **ABSENT** | Plain text status readouts; transitions $\le 120\text{ms}$ opacity only. |
| **Default Chart.js look** | **ABSENT** | Handcrafted D3 SVG charts with horizontal hairlines and direct line labels. |
| **Pie or donut charts** | **ABSENT** | Proportional horizontal risk contribution bars and Euler risk decomposition. |
| **Blue in UI chrome** | **ABSENT** | Navigation underlines and buttons strictly use `--ink` (`#1B1A17`). |

---

## 4. REST API Documentation

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/` | Editorial single-page application interface. |
| `GET` | `/dashboard` | Standalone Kaggle historical EDA review dashboard. |
| `GET` | `/api/portfolio?base=USD\|INR` | Enriched holdings with live/cached prices, weights, unrealized P&L, inline sparklines, and FX rates. |
| `POST` | `/api/portfolio` | Add or update a holding (`{"symbol": "AAPL", "quantity": 10, "avg_cost": 175.0}`). |
| `PUT` | `/api/portfolio/<id>` | Update quantity or average cost for an existing holding. |
| `DELETE` | `/api/portfolio/<id>` | Remove a holding from SQLite persistence. |
| `POST` | `/api/portfolio/import` | Import portfolio holdings via CSV (`symbol,quantity,avg_cost`). |
| `GET` | `/api/portfolio/export` | Download portfolio holdings as a formatted CSV file. |
| `GET` | `/api/quotes?symbols=AAPL,TCS.NS` | Latest closing price, day change %, and timestamp. |
| `GET` | `/api/history?period=1y&source=live\|historical` | Rebased time series (Base = 100) from Yahoo Finance or Kaggle dataset. |
| `POST` | `/api/analyze` | Quantitative engine: covariance, diversification ratio, risk contributions, lagged correlation, PCA, and drawdowns. |
| `GET` | `/api/rolling-corr?symbol1=AAPL&symbol2=RELIANCE.NS&window=60` | Rolling 60-day Pearson correlation series. |
| `GET` | `/api/fx` | Live USD/INR conversion rate (`INR=X`) and timestamp. |
| `GET` | `/api/data-quality` | Anomaly detection summary across Z-Score, IQR, and Isolation Forest. |
| `GET` | `/api/paper/account` | Alpaca paper trading account balance and buying power (behind feature flag). |
| `GET` | `/api/paper/positions` | Alpaca paper trading open positions. |
| `POST` | `/api/paper/order` | Place market/limit order against Alpaca paper API with hard refusal if non-paper. |

---

## 5. Quantitative Methodology & Mathematical Formulations

### 5.1 Corporate Action Return Adjustment (Indian Equities)
Unadjusted close prices in historical Indian datasets trigger spurious $-50\%$ to $-90\%$ returns on stock splits or bonus issues. When an ex-date occurs with corporate action factor $k$:
$$\text{Adjusted PrevClose}_t = \frac{\text{PrevClose}_t}{k}$$
$$R_t = \frac{\text{Close}_t}{\text{Adjusted PrevClose}_t} - 1$$
This yields true economic returns ($\pm 2\%$ to $5\%$) on ex-dates rather than artificial crashes.

### 5.2 Joint Covariance & Weighted Portfolio Volatility
For portfolio weight vector $\mathbf{w}$ and annualized covariance matrix $\mathbf{\Sigma} = \text{Cov}(\mathbf{R}) \times 252$:
$$\sigma_p = \sqrt{\mathbf{w}^T \mathbf{\Sigma} \mathbf{w}}$$

### 5.3 Diversification Ratio
$$\text{DR} = \frac{\sum_{i=1}^N w_i \sigma_i}{\sigma_p} \ge 1.0$$
A ratio exceeding $1.0$ quantitatively demonstrates diversification benefit arising from non-perfect asset correlation.

### 5.4 Euler Risk Contribution Decomposition
Marginal Contribution to Risk (MCR):
$$\text{MCR}_i = \frac{(\mathbf{\Sigma} \mathbf{w})_i}{\sigma_p}$$
Total component risk contribution:
$$\text{RC}_i = w_i \times \text{MCR}_i, \quad \sum_{i=1}^N \text{RC}_i = \sigma_p$$
Percentage risk contribution:
$$\% \text{RC}_i = \frac{\text{RC}_i}{\sigma_p} \times 100\%$$

### 5.5 Time-Zone Lagged Correlation
Because the National Stock Exchange of India (NSE) closes at 15:30 IST (05:00 EST) before the New York Stock Exchange (NYSE) opens at 09:30 EST, same-day correlation understates cross-border co-movement. Lagged correlation aligns Indian trading on day $t+1$ with US trading on day $t$:
$$r_{\text{lagged}}(I, U) = \text{Corr}(I_{t+1}, U_t)$$
5-day return correlation is also provided to smooth calendar differences over multi-day holding periods.

### 5.6 Principal Component Analysis (PCA)
Return series are aligned strictly on the common trading date window without zero-filling. The correlation matrix $\mathbf{R}_{\text{corr}}$ is spectrally decomposed:
$$\mathbf{R}_{\text{corr}} = \mathbf{V} \mathbf{\Lambda} \mathbf{V}^T$$
Leading loadings represent projection weights on PC1 and PC2.

---

## 6. Known Institutional Constraints & Limitations

1. **Market Asynchrony:** NYSE and NSE operating hours do not overlap. True simultaneous cross-market prices cannot exist.
2. **Historical Data Windows:** S&P 500 Kaggle data spans 2012–2017; NIFTY-50 Kaggle data spans 2000–2021. Joint historical analysis is strictly constrained to the 1,193 overlapping business days (August 2012 to August 2017).
3. **Frictionless Market Assumption:** Models do not deduct securities transaction taxes (STT), brokerage fees, or FX bid-ask spreads.
4. **Data Provider:** Yahoo Finance is an unofficial market data interface. A persistent disk-backed cache guarantees offline availability with visible staleness timestamps.
