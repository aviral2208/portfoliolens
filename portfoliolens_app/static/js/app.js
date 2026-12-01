/* ==========================================================================
   PortfolioLens - Main Application Logic
   ES Module for single-page multi-market analytics platform
   ========================================================================== */

import { renderLineChart, renderDrawdownChart, renderHeatmap, renderPcaBiplot, renderDistributionHistogram } from "./charts.js";

// Number & Currency formatting helpers adhering to spec
function formatNum(val, decimals = 2) {
  if (val === null || val === undefined || isNaN(val)) return "—";
  return Number(val).toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

function formatCurrency(val, currency = "USD") {
  if (val === null || val === undefined || isNaN(val)) return "—";
  const sym = currency === "INR" ? "₹" : "$";
  const formatted = formatNum(Math.abs(val), 2);
  if (val < 0) {
    return `−${sym}${formatted}`;
  }
  return `${sym}${formatted}`;
}

function formatPercent(val, includeSign = true) {
  if (val === null || val === undefined || isNaN(val)) return "—";
  const abs = formatNum(Math.abs(val), 2);
  if (val < -0.0001) {
    return `−${abs}%`;
  } else if (val > 0.0001 && includeSign) {
    return `+${abs}%`;
  }
  return `${abs}%`;
}

// Inline sparkline generator (60x16 SVG)
function generateSparklineSvg(points) {
  if (!points || points.length < 2) return "";
  const w = 60, h = 16;
  const min = Math.min(...points);
  const max = Math.max(...points);
  const range = max - min || 1;

  const coords = points.map((p, i) => {
    const x = (i / (points.length - 1)) * (w - 2) + 1;
    const y = h - ((p - min) / range) * (h - 4) - 2;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });

  return `<svg class="sparkline" viewBox="0 0 ${w} ${h}">
    <path d="M ${coords.join(" L ")}" />
  </svg>`;
}

// Application State
const state = {
  activeTab: "portfolio",
  baseCurrency: "USD",
  holdingsData: null,
  analysisData: null,
  historyData: null,
  dataQualityData: null,
  paperAccount: null,
  activeCorrType: "same_day", // same_day, lagged, 5d
  activeHistorySource: "live", // live, historical
  activeHistoryPeriod: "1y",
  sortCol: "value",
  sortAsc: false,
  recommendationsData: null,
  recFilter: "all",
  tailRiskData: null,
};

// API Fetch helper
async function api(url, options = {}) {
  const res = await fetch(url, options);
  const json = await res.json();
  if (!res.ok) {
    throw new Error(json.error || `HTTP ${res.status}`);
  }
  return json;
}

// Tab Switching
function switchTab(tabId) {
  state.activeTab = tabId;
  document.querySelectorAll(".tab-pane").forEach(el => el.classList.remove("active"));
  document.querySelectorAll("nav.editorial-nav button").forEach(btn => btn.classList.remove("active"));

  const targetPane = document.getElementById(`tab_${tabId}`);
  const targetBtn = document.getElementById(`nav_${tabId}`);
  if (targetPane) targetPane.classList.add("active");
  if (targetBtn) targetBtn.classList.add("active");

  if (tabId === "portfolio") loadPortfolio();
  else if (tabId === "analysis") loadAnalysis();
  else if (tabId === "history") loadHistory();
  else if (tabId === "quality") loadDataQuality();
}

// --------------------------------------------------------------------------
// Tab 1: Portfolio View
// --------------------------------------------------------------------------
async function loadPortfolio(forceRefresh = false) {
  const container = document.getElementById("portfolio_table_body");
  const msgEl = document.getElementById("portfolio_status");
  msgEl.textContent = forceRefresh ? "Fetching latest live quotes from Yahoo Finance…" : "Fetching holdings and prices…";
  msgEl.className = "status-msg loading";
  msgEl.style.display = "block";

  try {
    const url = `/api/portfolio?base=${state.baseCurrency}${forceRefresh ? '&refresh=true' : ''}`;
    const data = await api(url);
    state.holdingsData = data;
    msgEl.style.display = "none";

    // Update Header Meta and KPI Band
    document.getElementById("fx_rate_display").textContent = `1 USD = ₹${formatNum(data.fx_rate, 2)} (${data.fx_as_of})`;
    const staleBadge = document.getElementById("staleness_badge");
    if (data.is_stale) {
      staleBadge.textContent = `Offline Cache (${data.stale_timestamp || "stale"})`;
      staleBadge.className = "live-badge stale";
      staleBadge.style.display = "inline-block";
    } else {
      staleBadge.textContent = "Live yfinance";
      staleBadge.className = "live-badge";
      staleBadge.style.display = "inline-block";
    }

    // KPI Band
    document.getElementById("kpi_total_value").textContent = formatCurrency(data.total_value, state.baseCurrency);
    document.getElementById("kpi_cost_basis").textContent = formatCurrency(data.total_cost, state.baseCurrency);
    const plEl = document.getElementById("kpi_unrealized_pl");
    plEl.textContent = `${formatCurrency(data.total_unrealized_pl, state.baseCurrency)} (${formatPercent(data.total_unrealized_pl_pct)})`;
    plEl.className = data.total_unrealized_pl >= 0 ? "val gain" : "val loss";

    renderHoldingsTable();
    loadRecommendations(forceRefresh);
  } catch (err) {
    msgEl.textContent = `Error loading portfolio: ${err.message}`;
    msgEl.className = "status-msg error";
  }
}

function renderHoldingsTable() {
  const tbody = document.getElementById("portfolio_table_body");
  if (!state.holdingsData || !state.holdingsData.holdings) return;

  const holdings = [...state.holdingsData.holdings];

  // Sorting
  holdings.sort((a, b) => {
    let vA = a[state.sortCol];
    let vB = b[state.sortCol];
    if (typeof vA === "string") {
      return state.sortAsc ? vA.localeCompare(vB) : vB.localeCompare(vA);
    }
    return state.sortAsc ? (vA - vB) : (vB - vA);
  });

  if (holdings.length === 0) {
    tbody.innerHTML = '<tr><td colspan="11" style="text-align:center; padding: 24px; color: var(--muted);">No holdings in portfolio. Click "Add holding" or import a CSV to begin.</td></tr>';
    return;
  }

  tbody.innerHTML = holdings.map(h => {
    const isIndia = h.market === "India";
    const dayClass = h.day_change_pct >= 0 ? "gain" : "loss";
    const plClass = h.unrealized_pl >= 0 ? "gain" : "loss";
    const spark = generateSparklineSvg(h.sparkline);

    return `
      <tr id="row_holding_${h.id}">
        <td><strong>${h.symbol}</strong></td>
        <td><span class="market-badge ${isIndia ? 'india' : 'us'}">${h.market}</span></td>
        <td class="num">
          <div class="qty-control" title="Change shares held">
            <button class="qty-btn" onclick="window.changeHoldingQty(${h.id}, ${Math.max(1, h.quantity - 1)})" title="Decrease shares">−</button>
            <input type="number" class="qty-input" value="${h.quantity}" min="0.001" step="any" onchange="window.saveHoldingQty(${h.id}, this.value)" title="Directly type or edit shares">
            <button class="qty-btn" onclick="window.changeHoldingQty(${h.id}, ${h.quantity + 1})" title="Increase shares">+</button>
          </div>
        </td>
        <td class="num">
          ${formatCurrency(h.avg_cost, state.baseCurrency)}
          ${isIndia && state.baseCurrency === 'USD' ? `<div class="sub-calc">₹${formatNum(h.avg_cost_native, 2)}</div>` : ''}
        </td>
        <td class="num">
          <div class="live-price-cell">
            <strong>${formatCurrency(h.last_price, state.baseCurrency)}</strong>
            ${isIndia && state.baseCurrency === 'USD' ? `<span class="sub-calc">₹${formatNum(h.last_price_native, 2)}</span>` : ''}
          </div>
        </td>
        <td class="num">
          <strong>${formatCurrency(h.value, state.baseCurrency)}</strong>
          <div class="sub-calc">${formatNum(h.quantity, 2)} shs × ${formatCurrency(h.last_price, state.baseCurrency)}</div>
        </td>
        <td class="num ${dayClass}">${formatPercent(h.day_change_pct)}</td>
        <td class="num ${plClass}">${formatCurrency(h.unrealized_pl, state.baseCurrency)} (${formatPercent(h.unrealized_pl_pct)})</td>
        <td class="num">${formatNum(h.weight_pct, 2)}%</td>
        <td style="text-align:center;">${spark}</td>
        <td style="text-align:right; white-space: nowrap;">
          <button class="btn-editorial btn-secondary" style="padding: 2px 8px; font-size: 11px;" onclick="window.openEditModal(${h.id}, '${h.symbol}', ${h.quantity}, ${h.avg_cost_native}, '${h.market}', ${h.last_price}, ${h.last_price_native}, '${h.native_currency}')">Edit</button>
          <button class="btn-editorial btn-secondary" style="padding: 2px 8px; font-size: 11px; color: var(--loss); border-color: var(--rule);" onclick="window.openDeleteModal(${h.id}, '${h.symbol}')">Delete</button>
        </td>
      </tr>
    `;
  }).join("");
}

// Inline Quantity controls
window.changeHoldingQty = async (id, newQty) => {
  const qty = parseFloat(newQty);
  if (isNaN(qty) || qty <= 0) return;
  try {
    await api(`/api/portfolio/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ quantity: qty })
    });
    loadPortfolio();
  } catch (err) {
    alert(`Could not update quantity: ${err.message}`);
  }
};

window.saveHoldingQty = async (id, val) => {
  const qty = parseFloat(val);
  if (isNaN(qty) || qty <= 0) {
    alert("Quantity must be greater than zero.");
    loadPortfolio();
    return;
  }
  await window.changeHoldingQty(id, qty);
};

// Add Holding Dialog
window.openAddHoldingModal = () => {
  document.getElementById("modal_symbol").value = "";
  document.getElementById("modal_qty").value = "1";
  document.getElementById("modal_cost").value = "";
  const infoEl = document.getElementById("modal_symbol_info");
  if (infoEl) {
    infoEl.textContent = "";
    infoEl.style.display = "none";
  }
  document.getElementById("modal_add_err").style.display = "none";
  document.getElementById("add_holding_modal").style.display = "flex";
  document.getElementById("modal_symbol").focus();
};

window.closeAddHoldingModal = () => {
  document.getElementById("add_holding_modal").style.display = "none";
};

window.lookupAddSymbol = async () => {
  const sym = document.getElementById("modal_symbol").value.trim().toUpperCase();
  const infoEl = document.getElementById("modal_symbol_info");
  const costInput = document.getElementById("modal_cost");
  if (!sym) return;

  infoEl.textContent = "Querying Yahoo Finance live price…";
  infoEl.style.display = "block";
  infoEl.style.color = "var(--muted)";

  try {
    const quotes = await api(`/api/quotes?symbols=${encodeURIComponent(sym)}`);
    if (quotes && quotes.length > 0) {
      const q = quotes[0];
      const symPrefix = q.currency === "INR" ? "₹" : "$";
      infoEl.textContent = `Live Quote: ${symPrefix}${formatNum(q.price, 2)} ${q.currency} (${formatPercent(q.change_pct)}) as of ${q.as_of}`;
      infoEl.style.color = "var(--ink)";
      if (!costInput.value || parseFloat(costInput.value) <= 0) {
        costInput.value = q.price;
      }
    } else {
      infoEl.textContent = `No quote returned for ${sym}. Check ticker or suffix (e.g. .NS for India).`;
      infoEl.style.color = "var(--loss)";
    }
  } catch (err) {
    infoEl.textContent = `Error: ${err.message}`;
    infoEl.style.color = "var(--loss)";
  }
};

window.submitAddHolding = async () => {
  const sym = document.getElementById("modal_symbol").value.trim().toUpperCase();
  const qty = parseFloat(document.getElementById("modal_qty").value);
  let cost = parseFloat(document.getElementById("modal_cost").value);
  const errEl = document.getElementById("modal_add_err");
  errEl.textContent = "";
  errEl.style.display = "none";

  if (!sym) {
    errEl.textContent = "Please enter a valid stock symbol / ticker.";
    errEl.style.display = "block";
    return;
  }
  if (isNaN(qty) || qty <= 0) {
    errEl.textContent = "Quantity must be greater than zero.";
    errEl.style.display = "block";
    return;
  }
  if (isNaN(cost) || cost < 0) {
    cost = 0; // Backend will auto-fetch live price if 0
  }

  try {
    await api("/api/portfolio", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ symbol: sym, quantity: qty, avg_cost: cost })
    });
    window.closeAddHoldingModal();
    loadPortfolio();
  } catch (e) {
    errEl.textContent = e.message;
    errEl.style.display = "block";
  }
};

// Edit Holding Modal
let currentEditHolding = null;

window.openEditModal = (id, symbol, qty, cost, market, livePriceBase, livePriceNative, nativeCurr) => {
  currentEditHolding = { id, symbol, qty, cost, market, livePriceBase, livePriceNative, nativeCurr };
  document.getElementById("edit_modal_id").value = id;
  document.getElementById("edit_modal_symbol").value = symbol;
  document.getElementById("edit_modal_title").textContent = `Edit Holding: ${symbol}`;
  document.getElementById("edit_modal_qty").value = qty;
  document.getElementById("edit_modal_cost").value = cost;
  document.getElementById("edit_modal_curr_label").textContent = nativeCurr || (market === "India" ? "INR" : "USD");

  const displayLivePrice = (market === "India" && state.baseCurrency === "USD")
    ? `$${formatNum(livePriceBase, 2)} (₹${formatNum(livePriceNative, 2)})`
    : formatCurrency(livePriceBase, state.baseCurrency);

  document.getElementById("edit_modal_live_price").textContent = `${displayLivePrice} / share`;
  document.getElementById("edit_modal_err").style.display = "none";
  window.updateEditModalPreview();

  document.getElementById("edit_holding_modal").style.display = "flex";
  document.getElementById("edit_modal_qty").focus();
};

window.closeEditHoldingModal = () => {
  document.getElementById("edit_holding_modal").style.display = "none";
  currentEditHolding = null;
};

window.updateEditModalPreview = () => {
  if (!currentEditHolding) return;
  const qty = parseFloat(document.getElementById("edit_modal_qty").value) || 0;
  const val = qty * (currentEditHolding.livePriceBase || 0);
  document.getElementById("edit_modal_value_preview").textContent = `${formatCurrency(val, state.baseCurrency)} (${formatNum(qty, 2)} shs @ ${formatCurrency(currentEditHolding.livePriceBase, state.baseCurrency)})`;
};

window.submitEditHolding = async () => {
  if (!currentEditHolding) return;
  const id = currentEditHolding.id;
  const qty = parseFloat(document.getElementById("edit_modal_qty").value);
  const cost = parseFloat(document.getElementById("edit_modal_cost").value);
  const errEl = document.getElementById("edit_modal_err");
  errEl.style.display = "none";

  if (isNaN(qty) || qty <= 0) {
    errEl.textContent = "Number of shares must be greater than zero.";
    errEl.style.display = "block";
    return;
  }
  if (isNaN(cost) || cost < 0) {
    errEl.textContent = "Average cost cannot be negative.";
    errEl.style.display = "block";
    return;
  }

  try {
    await api(`/api/portfolio/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ quantity: qty, avg_cost: cost })
    });
    window.closeEditHoldingModal();
    loadPortfolio();
  } catch (err) {
    errEl.textContent = `Update failed: ${err.message}`;
    errEl.style.display = "block";
  }
};

// Delete Holding Modal
let currentDeleteId = null;

window.openDeleteModal = (id, symbol) => {
  currentDeleteId = id;
  document.getElementById("delete_modal_id").value = id;
  document.getElementById("delete_modal_title").textContent = `Remove ${symbol}`;
  document.getElementById("delete_modal_msg").innerHTML = `Are you sure you want to remove <strong>${symbol}</strong> from your portfolio? This will remove all shares from portfolio valuation and quantitative risk analysis.`;
  document.getElementById("delete_modal_err").style.display = "none";
  document.getElementById("delete_holding_modal").style.display = "flex";
};

window.closeDeleteHoldingModal = () => {
  document.getElementById("delete_holding_modal").style.display = "none";
  currentDeleteId = null;
};

window.submitDeleteHolding = async () => {
  if (!currentDeleteId) return;
  const errEl = document.getElementById("delete_modal_err");
  errEl.style.display = "none";

  try {
    await api(`/api/portfolio/${currentDeleteId}`, { method: "DELETE" });
    window.closeDeleteHoldingModal();
    loadPortfolio();
  } catch (err) {
    errEl.textContent = `Delete failed: ${err.message}`;
    errEl.style.display = "block";
  }
};

// CSV Import & Export
window.triggerCsvImport = () => {
  document.getElementById("csv_file_input").click();
};

window.handleCsvFile = async (event) => {
  const file = event.target.files[0];
  if (!file) return;
  const text = await file.text();
  try {
    const res = await api("/api/portfolio/import", {
      method: "POST",
      headers: { "Content-Type": "text/csv" },
      body: text
    });
    alert(`Successfully imported ${res.imported} holdings.`);
    loadPortfolio();
  } catch (e) {
    alert(`Import failed: ${e.message}`);
  }
};

window.exportPortfolioCsv = () => {
  window.location.href = "/api/portfolio/export";
};

// --------------------------------------------------------------------------
// Market Intelligence: Recommended Actions
// --------------------------------------------------------------------------
async function loadRecommendations(forceRefresh = false) {
  const statusEl = document.getElementById("recommendations_status");
  if (statusEl) {
    statusEl.textContent = forceRefresh ? "Refreshing market benchmarks and recommendations…" : "Evaluating market benchmark performance and generating signals…";
    statusEl.className = "status-msg loading";
    statusEl.style.display = "block";
  }

  try {
    const url = `/api/recommendations?base=${state.baseCurrency}`;
    const data = await api(url);
    state.recommendationsData = data;
    if (statusEl) statusEl.style.display = "none";

    // Update Benchmark Pills
    const bNasdaq = data.benchmarks?.nasdaq;
    const bNifty = data.benchmarks?.nifty;
    const nasdaqEl = document.getElementById("bm_nasdaq_val");
    const niftyEl = document.getElementById("bm_nifty_val");

    if (nasdaqEl && bNasdaq) {
      nasdaqEl.textContent = formatPercent(bNasdaq.return_1m_pct);
      nasdaqEl.className = bNasdaq.return_1m_pct >= 0 ? "mono gain" : "mono loss";
    }
    if (niftyEl && bNifty) {
      niftyEl.textContent = formatPercent(bNifty.return_1m_pct);
      niftyEl.className = bNifty.return_1m_pct >= 0 ? "mono gain" : "mono loss";
    }

    // Update Counts on Filter Buttons
    const counts = data.counts || {};
    const allEl = document.getElementById("rec_count_all");
    const addEl = document.getElementById("rec_count_add");
    const remEl = document.getElementById("rec_count_remove");
    if (allEl) allEl.textContent = counts.total || 0;
    if (addEl) addEl.textContent = counts.add || 0;
    if (remEl) remEl.textContent = counts.remove || 0;

    renderRecommendationsTable();
  } catch (err) {
    if (statusEl) {
      statusEl.textContent = `Could not load recommendations: ${err.message}`;
      statusEl.className = "status-msg error";
      statusEl.style.display = "block";
    }
  }
}

function renderRecommendationsTable() {
  const tbody = document.getElementById("recommendations_table_body");
  if (!tbody || !state.recommendationsData || !state.recommendationsData.recommendations) return;

  let items = [...state.recommendationsData.recommendations];

  // Apply Filter
  if (state.recFilter === "add") {
    items = items.filter(r => r.action === "ADD");
  } else if (state.recFilter === "remove") {
    items = items.filter(r => r.action === "REMOVE" || r.action === "TRIM");
  } else if (state.recFilter === "nasdaq") {
    items = items.filter(r => r.market === "US");
  } else if (state.recFilter === "nse") {
    items = items.filter(r => r.market === "India");
  }

  if (items.length === 0) {
    tbody.innerHTML = '<tr><td colspan="9" style="text-align:center; padding: 24px; color: var(--muted);">No recommendations match the selected filter.</td></tr>';
    return;
  }

  tbody.innerHTML = items.map(r => {
    const isIndia = r.market === "India";
    const badgeClass = r.action.toLowerCase();
    const alphaClass = r.alpha_pct >= 0 ? "gain" : "loss";
    const retClass = r.return_1m_pct >= 0 ? "gain" : "loss";

    let actionBtn = "";
    if (r.action === "ADD") {
      actionBtn = `<button class="btn-editorial" style="padding: 2px 10px; font-size: 11px;" onclick="window.quickAddCandidate('${r.symbol}', ${r.price_native})">+ Add Holding</button>`;
    } else if (r.action === "REMOVE" || r.action === "TRIM") {
      actionBtn = `<button class="btn-editorial btn-secondary" style="padding: 2px 10px; font-size: 11px; color: var(--loss); border-color: var(--rule);" onclick="window.quickRemoveHolding(${r.holding_id}, '${r.symbol}')">− Remove / Trim</button>`;
    } else {
      actionBtn = `<span style="font-family: var(--font-mono); font-size: 11px; color: var(--muted);">Core Holding</span>`;
    }

    return `
      <tr>
        <td>
          <span class="signal-badge ${badgeClass}">${r.action}</span>
          <span class="priority-tag">${r.priority}</span>
        </td>
        <td>
          <strong>${r.symbol}</strong>
          <div style="font-size: 11px; color: var(--muted);">${r.name}</div>
        </td>
        <td>
          <span class="market-badge ${isIndia ? 'india' : 'us'}">${r.exchange}</span>
        </td>
        <td>
          <span class="mono" style="font-size: 11px; color: var(--muted);">${r.benchmark}</span>
        </td>
        <td class="num ${retClass}">
          ${formatPercent(r.return_1m_pct)}
        </td>
        <td class="num ${alphaClass}">
          <strong>${formatPercent(r.alpha_pct)}</strong>
        </td>
        <td class="num">
          ${formatCurrency(r.price_base, state.baseCurrency)}
          ${isIndia && state.baseCurrency === 'USD' ? `<div class="sub-calc">₹${formatNum(r.price_native, 2)}</div>` : ''}
        </td>
        <td style="font-size: 12px; line-height: 1.4; max-width: 380px;">
          ${r.rationale}
        </td>
        <td style="text-align: right; white-space: nowrap;">
          ${actionBtn}
        </td>
      </tr>
    `;
  }).join("");
}

window.filterRecommendations = (filterType) => {
  state.recFilter = filterType;
  document.querySelectorAll(".rec-filter-btn").forEach(btn => {
    btn.className = "btn-editorial btn-secondary rec-filter-btn";
  });
  const activeBtn = document.getElementById(`btn_rec_${filterType}`);
  if (activeBtn) activeBtn.className = "btn-editorial rec-filter-btn active";
  renderRecommendationsTable();
};

window.quickAddCandidate = (symbol, price) => {
  window.openAddHoldingModal();
  document.getElementById("modal_symbol").value = symbol;
  document.getElementById("modal_qty").value = "1";
  document.getElementById("modal_cost").value = price || "";
  window.lookupAddSymbol();
};

window.quickRemoveHolding = (holdingId, symbol) => {
  if (holdingId) {
    window.openDeleteModal(holdingId, symbol);
  } else {
    alert(`Holding ${symbol} is not found in portfolio.`);
  }
};

window.refreshPortfolioLive = () => {
  loadPortfolio(true);
};

// Currency Switcher
window.switchBaseCurrency = (curr) => {
  state.baseCurrency = curr;
  document.getElementById("btn_curr_usd").className = `btn-editorial ${curr === 'USD' ? '' : 'btn-secondary'}`;
  document.getElementById("btn_curr_inr").className = `btn-editorial ${curr === 'INR' ? '' : 'btn-secondary'}`;
  loadPortfolio();
};

// --------------------------------------------------------------------------
// Tab 2: Analysis View
// --------------------------------------------------------------------------
async function loadAnalysis() {
  const statusEl = document.getElementById("analysis_status");
  statusEl.textContent = "Computing joint covariance, diversification, and risk contributions…";
  statusEl.className = "status-msg loading";
  statusEl.style.display = "block";

  try {
    const res = await api("/api/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ holdings: [] }) // Uses DB holdings by default
    });
    state.analysisData = res;
    statusEl.style.display = "none";

    // KPIs
    document.getElementById("an_port_vol").textContent = `${formatNum(res.annual_vol_pct, 2)}%`;
    document.getElementById("an_div_ratio").textContent = formatNum(res.diversification_ratio, 3);
    document.getElementById("an_simple_score").textContent = `${res.simple_diversification_score}/100`;
    document.getElementById("an_max_dd").textContent = formatPercent(res.max_drawdown_pct);
    document.getElementById("an_beta_sp500").textContent = res.beta_sp500 !== null ? formatNum(res.beta_sp500, 2) : "—";
    document.getElementById("an_beta_nifty").textContent = res.beta_nifty !== null ? formatNum(res.beta_nifty, 2) : "—";
    document.getElementById("an_days_used").textContent = `${res.trading_days_used} days`;

    // Risk Contributions Table
    renderRiskContributions(res.risk_contributions);

    // Heatmap
    renderAnalysisHeatmap();

    // PCA Biplot
    renderPcaBiplot("pca_chart_container", res.pca);

    // Setup rolling correlation pickers
    setupRollingCorrSelectors(res.symbols);

    // Distribution & Tail Risk Analysis
    if (res.tail_risk) {
      renderDistributionPanel(res.tail_risk);
    }
  } catch (err) {
    statusEl.textContent = `Analysis calculation error: ${err.message}`;
    statusEl.className = "status-msg error";
  }
}

function renderRiskContributions(list) {
  const tbody = document.getElementById("risk_contrib_body");
  if (!list || list.length === 0) {
    tbody.innerHTML = '<tr><td colspan="6">No risk data available.</td></tr>';
    return;
  }

  tbody.innerHTML = list.map(r => {
    const isIndia = r.market === "India";
    const barWidth = Math.min(100, Math.max(0, r.risk_contrib_pct * 3));

    return `
      <tr>
        <td><strong>${r.symbol}</strong></td>
        <td><span class="market-badge ${isIndia ? 'india' : 'us'}">${r.market}</span></td>
        <td class="num">${formatNum(r.weight_pct, 2)}%</td>
        <td class="num">${formatNum(r.annual_vol_pct, 2)}%</td>
        <td class="num">${formatNum(r.marginal_risk, 2)}%</td>
        <td>
          <div class="risk-bar-container">
            <div class="risk-bar" style="width: ${barWidth}px;"></div>
            <span class="mono" style="font-size: 11px;">${formatNum(r.risk_contrib_pct, 2)}%</span>
          </div>
        </td>
      </tr>
    `;
  }).join("");
}

function renderAnalysisHeatmap() {
  if (!state.analysisData) return;
  const syms = state.analysisData.symbols;
  let matrix = state.analysisData.corr_same_day;

  if (state.activeCorrType === "lagged") {
    matrix = state.analysisData.corr_lagged;
  } else if (state.activeCorrType === "5d") {
    matrix = state.analysisData.corr_5d;
  }

  renderHeatmap("heatmap_container", syms, matrix);
}

window.switchCorrType = (type) => {
  state.activeCorrType = type;
  document.getElementById("btn_corr_same").className = `btn-editorial ${type === 'same_day' ? '' : 'btn-secondary'}`;
  document.getElementById("btn_corr_lagged").className = `btn-editorial ${type === 'lagged' ? '' : 'btn-secondary'}`;
  document.getElementById("btn_corr_5d").className = `btn-editorial ${type === '5d' ? '' : 'btn-secondary'}`;
  renderAnalysisHeatmap();
};

function setupRollingCorrSelectors(symbols) {
  const s1Sel = document.getElementById("rolling_s1");
  const s2Sel = document.getElementById("rolling_s2");
  s1Sel.innerHTML = symbols.map(s => `<option value="${s}">${s}</option>`).join("");
  s2Sel.innerHTML = symbols.map(s => `<option value="${s}">${s}</option>`).join("");

  // Default cross-market pair
  const us = symbols.find(s => !s.endsWith(".NS")) || symbols[0];
  const ind = symbols.find(s => s.endsWith(".NS")) || symbols[1];
  s1Sel.value = us;
  s2Sel.value = ind;

  window.updateRollingCorrelation();
}

window.updateRollingCorrelation = async () => {
  const s1 = document.getElementById("rolling_s1").value;
  const s2 = document.getElementById("rolling_s2").value;
  if (!s1 || !s2) return;

  try {
    const data = await api(`/api/rolling-corr?symbol1=${s1}&symbol2=${s2}&window=60`);
    renderLineChart("rolling_corr_chart", data.dates, { [`${s1} / ${s2} (60d)`]: data.values }, {
      height: 220,
      unit: "",
      decimals: 2
    });
  } catch (e) {
    document.getElementById("rolling_corr_chart").innerHTML = `<div class="status-msg error">${e.message}</div>`;
  }
};

function renderDistributionPanel(tailRisk) {
  if (!tailRisk) return;
  state.tailRiskData = tailRisk;

  // Setup asset selector
  const select = document.getElementById("hist_asset_select");
  if (select && tailRisk.asset_moments) {
    const symbols = tailRisk.asset_moments.map(m => m.symbol);
    const ordered = ["PORTFOLIO", ...symbols.filter(s => s !== "PORTFOLIO")];
    select.innerHTML = ordered.map(sym => {
      const label = sym === "PORTFOLIO" ? "PORTFOLIO (Combined Multi-Market)" : sym;
      return `<option value="${sym}">${label}</option>`;
    }).join("");
    select.value = "PORTFOLIO";
  }

  // Update selected asset display (default PORTFOLIO)
  updateSelectedDistribution("PORTFOLIO");

  // Render cross-asset comparison table
  renderTailRiskTable(tailRisk.asset_moments);
}

function updateSelectedDistribution(symbol) {
  if (!state.tailRiskData) return;
  const moments = state.tailRiskData.asset_moments || [];
  const histMap = state.tailRiskData.histograms || {};

  const moment = moments.find(m => m.symbol === symbol) || state.tailRiskData.portfolio_summary;
  const histData = histMap[symbol];

  // Update labels
  const titleEl = document.getElementById("hist_title");
  if (titleEl) {
    titleEl.textContent = `${symbol} Return Distribution vs Normal Curve`;
  }
  const sampleEl = document.getElementById("hist_sample_size");
  if (sampleEl && moment) {
    sampleEl.textContent = `${moment.sample_size} trading days`;
  }

  // KPI strip values
  if (moment) {
    const skewEl = document.getElementById("kpi_skewness");
    if (skewEl) skewEl.textContent = (moment.skewness > 0 ? "+" : "") + formatNum(moment.skewness, 2);
    const skewDesc = document.getElementById("kpi_skew_desc");
    if (skewDesc) {
      skewDesc.textContent = moment.skewness < -0.2 ? "Negative (downside crash risk)" :
                             moment.skewness > 0.2 ? "Positive (right-skewed)" : "Approximately symmetric";
    }

    const kurtEl = document.getElementById("kpi_kurtosis");
    if (kurtEl) kurtEl.textContent = (moment.excess_kurtosis > 0 ? "+" : "") + formatNum(moment.excess_kurtosis, 2);
    const kurtDesc = document.getElementById("kpi_kurt_desc");
    if (kurtDesc) {
      kurtDesc.textContent = moment.excess_kurtosis > 1.0 ? "Heavy leptokurtosis (fat tails)" :
                             moment.excess_kurtosis > 0 ? "Leptokurtic (fat tails)" : "Platykurtic (thin tails)";
    }

    const varEl = document.getElementById("kpi_var95");
    if (varEl) varEl.textContent = `${formatNum(moment.var_95_pct, 2)}%`;

    const cvarEl = document.getElementById("kpi_cvar95");
    if (cvarEl) cvarEl.textContent = `${formatNum(moment.cvar_95_pct, 2)}%`;

    const jbEl = document.getElementById("kpi_jb_test");
    if (jbEl) {
      const pStr = moment.jb_pvalue < 0.0001 ? "p < 0.0001" : `p = ${formatNum(moment.jb_pvalue, 4)}`;
      jbEl.innerHTML = `<span class="norm-badge ${moment.is_normal ? 'normal' : 'rejected'}">${moment.is_normal ? 'Normal' : 'Rejected'} (${pStr})</span>`;
    }
    const jbDesc = document.getElementById("kpi_jb_desc");
    if (jbDesc) {
      jbDesc.textContent = moment.is_normal ? "Consistent with Gaussian H₀" : "Reject Gaussian H₀ at α = 0.05";
    }

    // Callout text
    const calloutEl = document.getElementById("eda_asset_callout");
    if (calloutEl) {
      if (symbol === "PORTFOLIO") {
        calloutEl.innerHTML = `Combined portfolio diversification dampens excess kurtosis to <strong>${moment.excess_kurtosis > 0 ? '+' : ''}${moment.excess_kurtosis}</strong> and moderates 95% CVaR to <strong>${moment.cvar_95_pct}%</strong> compared to single unhedged equities.`;
      } else {
        calloutEl.innerHTML = `<strong>${symbol} (${moment.market}) EDA:</strong> Excess Kurtosis of <strong>${moment.excess_kurtosis > 0 ? '+' : ''}${moment.excess_kurtosis}</strong> and 1-Day 95% CVaR of <strong>${moment.cvar_95_pct}%</strong> (${moment.normality_label}).`;
      }
    }
  }

  // Render D3 Histogram
  if (histData) {
    renderDistributionHistogram("dist_hist_container", histData);
  }
}

function renderTailRiskTable(moments) {
  const tbody = document.getElementById("tail_risk_table_body");
  if (!tbody || !moments || moments.length === 0) return;

  tbody.innerHTML = moments.map(m => {
    const isPort = m.symbol === "PORTFOLIO";
    const isIndia = m.market === "India";
    const marketBadge = isPort
      ? '<span class="market-badge" style="background:var(--ink); color:var(--paper); font-weight:600;">Combined</span>'
      : `<span class="market-badge ${isIndia ? 'india' : 'us'}">${m.market}</span>`;

    const pStr = m.jb_pvalue < 0.0001 ? "< 0.0001" : formatNum(m.jb_pvalue, 4);
    const normBadge = `<span class="norm-badge ${m.is_normal ? 'normal' : 'rejected'}">${m.is_normal ? 'Normal' : 'Rejected'}</span>`;
    const rowStyle = isPort ? 'style="background: rgba(27,26,23,0.04); font-weight: 600;"' : '';

    return `
      <tr ${rowStyle}>
        <td><strong>${m.symbol}</strong></td>
        <td>${marketBadge}</td>
        <td class="num">${formatNum(m.vol_annual_pct, 2)}%</td>
        <td class="num ${m.skewness < 0 ? 'loss' : ''}">${m.skewness > 0 ? '+' : ''}${formatNum(m.skewness, 2)}</td>
        <td class="num ${m.excess_kurtosis > 0 ? 'loss' : ''}">${m.excess_kurtosis > 0 ? '+' : ''}${formatNum(m.excess_kurtosis, 2)}</td>
        <td class="mono" style="font-size: 11px;">JB=${formatNum(m.jb_stat, 1)} (p ${pStr})</td>
        <td>${normBadge}</td>
        <td class="num loss">${formatNum(m.var_95_pct, 2)}%</td>
        <td class="num loss" style="font-weight: 600;">${formatNum(m.cvar_95_pct, 2)}%</td>
        <td class="num loss">${formatNum(m.worst_1d_pct, 2)}%</td>
      </tr>
    `;
  }).join("");
}

window.switchHistogramAsset = (symbol) => {
  updateSelectedDistribution(symbol);
};

// --------------------------------------------------------------------------
// Tab 3: History View
// --------------------------------------------------------------------------
async function loadHistory() {
  const statusEl = document.getElementById("history_status");
  statusEl.textContent = "Fetching multi-asset price history and rebased trends…";
  statusEl.className = "status-msg loading";
  statusEl.style.display = "block";

  try {
    const period = state.activeHistoryPeriod;
    const source = state.activeHistorySource;
    const data = await api(`/api/history?period=${period}&source=${source}`);
    state.historyData = data;
    statusEl.style.display = "none";

    // Rebased price chart
    renderLineChart("history_price_chart", data.dates, data.series, {
      height: 360,
      unit: "",
      decimals: 1,
      smallMultiples: Object.keys(data.series).length > 4
    });

    // Drawdown chart (from portfolio analysis or sample portfolio)
    if (state.analysisData && state.analysisData.drawdown_series) {
      renderDrawdownChart(
        "history_drawdown_chart",
        state.analysisData.drawdown_series.dates,
        state.analysisData.drawdown_series.values
      );
    }
  } catch (err) {
    statusEl.textContent = `Error loading history: ${err.message}`;
    statusEl.className = "status-msg error";
  }
}

window.switchHistorySource = (src) => {
  state.activeHistorySource = src;
  document.getElementById("btn_src_live").className = `btn-editorial ${src === 'live' ? '' : 'btn-secondary'}`;
  document.getElementById("btn_src_hist").className = `btn-editorial ${src === 'historical' ? '' : 'btn-secondary'}`;
  loadHistory();
};

window.switchHistoryPeriod = (p) => {
  state.activeHistoryPeriod = p;
  document.querySelectorAll(".period-btn").forEach(b => b.classList.add("btn-secondary"));
  const activeBtn = document.getElementById(`btn_period_${p}`);
  if (activeBtn) activeBtn.classList.remove("btn-secondary");
  loadHistory();
};

// --------------------------------------------------------------------------
// Tab 4: Data Quality View
// --------------------------------------------------------------------------
async function loadDataQuality() {
  const statusEl = document.getElementById("quality_status");
  statusEl.textContent = "Loading outlier detection and split-adjustment validation…";
  statusEl.className = "status-msg loading";
  statusEl.style.display = "block";

  try {
    const res = await api("/api/data-quality");
    state.dataQualityData = res;
    statusEl.style.display = "none";

    document.getElementById("dq_count_zscore").textContent = formatNum(res.counts.zscore, 0);
    document.getElementById("dq_count_iqr").textContent = formatNum(res.counts.iqr, 0);
    document.getElementById("dq_count_iforest").textContent = formatNum(res.counts.iforest, 0);
    document.getElementById("dq_count_total").textContent = formatNum(res.total_flagged, 0);

    renderOutlierTable("all");
  } catch (err) {
    statusEl.textContent = `Error loading data quality: ${err.message}`;
    statusEl.className = "status-msg error";
  }
}

function renderOutlierTable(filterMethod = "all") {
  const tbody = document.getElementById("outlier_table_body");
  if (!state.dataQualityData || !state.dataQualityData.sample) return;

  let rows = state.dataQualityData.sample;
  if (filterMethod === "zscore") rows = rows.filter(r => r.zscore);
  else if (filterMethod === "iqr") rows = rows.filter(r => r.iqr);
  else if (filterMethod === "iforest") rows = rows.filter(r => r.iforest);

  tbody.innerHTML = rows.slice(0, 100).map(r => {
    const methods = [];
    if (r.zscore) methods.push("Z-Score");
    if (r.iqr) methods.push("IQR");
    if (r.iforest) methods.push("Isolation Forest");

    const note = r.corporate_action ?
      "<strong>Verified split/bonus ex-date</strong> (PrevClose adjusted)" :
      "Market volatility spike";

    return `
      <tr>
        <td class="mono">${r.date}</td>
        <td><strong>${r.symbol}</strong></td>
        <td><span class="market-badge ${r.market === 'India' ? 'india' : 'us'}">${r.market}</span></td>
        <td class="num ${r.return_pct >= 0 ? 'gain' : 'loss'}">${formatPercent(r.return_pct)}</td>
        <td>${methods.join(" · ")}</td>
        <td>${note}</td>
      </tr>
    `;
  }).join("");
}

window.filterOutliers = (method) => {
  document.querySelectorAll(".outlier-filter-btn").forEach(b => b.classList.add("btn-secondary"));
  const activeBtn = document.getElementById(`btn_dq_${method}`);
  if (activeBtn) activeBtn.classList.remove("btn-secondary");
  renderOutlierTable(method);
};

// --------------------------------------------------------------------------
// Tab 6: Alpaca Paper Trading
// --------------------------------------------------------------------------
async function checkPaperTrading() {
  try {
    const acc = await api("/api/paper/account");
    if (acc.enabled) {
      document.getElementById("paper_trading_header_flag").style.display = "inline-block";
      state.paperAccount = acc;
    }
  } catch (e) {
    // Disabled or unconfigured
  }
}

// --------------------------------------------------------------------------
// Initialization
// --------------------------------------------------------------------------
function init() {
  // Navigation tabs
  document.querySelectorAll("nav.editorial-nav button").forEach(btn => {
    btn.addEventListener("click", () => {
      const tabId = btn.id.replace("nav_", "");
      switchTab(tabId);
    });
  });

  // Table header sort listeners
  document.querySelectorAll("th.sortable").forEach(th => {
    th.addEventListener("click", () => {
      const col = th.dataset.col;
      if (state.sortCol === col) {
        state.sortAsc = !state.sortAsc;
      } else {
        state.sortCol = col;
        state.sortAsc = false;
      }
      renderHoldingsTable();
    });
  });

  // Check paper trading status
  checkPaperTrading();

  // Load initial portfolio view
  switchTab("portfolio");
}

if (document.readyState === "loading") {
  window.addEventListener("DOMContentLoaded", init);
} else {
  init();
}
