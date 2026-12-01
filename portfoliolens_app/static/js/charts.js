/* ==========================================================================
   PortfolioLens - Chart Primitives using Vendored D3
   Adheres to strict editorial styling:
   - Zero gradients, zero drop-shadows
   - Horizontal hairlines only (1px solid var(--rule))
   - Direct end-of-line labels instead of legends
   - Small multiples when > 4 series
   - Diverging scale for correlation heatmap with thin rule between US & India
   - Plain 12px mono tooltip readout on var(--surface)
   ========================================================================== */

const d3 = window.d3;

const COLORS = [
  "#1B1A17", // --s1 ink
  "#9A6B1F", // --s2 amber/brass
  "#4F6F6A", // --s3 slate teal
  "#8C5A4B", // --s4 terracotta
  "#7A7466", // --s5 olive gray
  "#B8A98A", // --s6 parchment tan
];

export function renderLineChart(containerId, dates, seriesDict, options = {}) {
  const container = document.getElementById(containerId);
  if (!container) return;
  container.innerHTML = "";

  const keys = Object.keys(seriesDict);
  if (keys.length === 0 || dates.length === 0) {
    container.innerHTML = '<div class="status-msg">No series data available.</div>';
    return;
  }

  // Small multiples if more than 4 series and requested
  if (keys.length > 4 && options.smallMultiples) {
    renderSmallMultiples(container, dates, seriesDict, options);
    return;
  }

  const width = container.clientWidth || 800;
  const height = options.height || 320;
  const margin = { top: 20, right: 90, bottom: 30, left: 50 };

  const svg = d3.select(container)
    .append("svg")
    .attr("viewBox", `0 0 ${width} ${height}`)
    .attr("width", "100%")
    .attr("height", height);

  const parseDate = d3.timeParse("%Y-%m-%d");
  const parsedDates = dates.map(parseDate);

  // X scale
  const x = d3.scaleTime()
    .domain(d3.extent(parsedDates))
    .range([margin.left, width - margin.right]);

  // Y scale
  let yMin = Infinity, yMax = -Infinity;
  keys.forEach(k => {
    const vals = seriesDict[k].filter(v => v !== null && !isNaN(v));
    if (vals.length > 0) {
      yMin = Math.min(yMin, d3.min(vals));
      yMax = Math.max(yMax, d3.max(vals));
    }
  });
  if (yMin === Infinity) { yMin = 0; yMax = 100; }
  const yPadding = (yMax - yMin) * 0.08 || 5;
  const y = d3.scaleLinear()
    .domain([yMin - yPadding, yMax + yPadding])
    .nice()
    .range([height - margin.bottom, margin.top]);

  // Horizontal hairlines only
  const yTicks = y.ticks(5);
  svg.append("g")
    .selectAll("line.hairline")
    .data(yTicks)
    .join("line")
    .attr("class", "hairline")
    .attr("x1", margin.left)
    .attr("x2", width - margin.right)
    .attr("y1", d => y(d))
    .attr("y2", d => y(d))
    .attr("stroke", "var(--rule)")
    .attr("stroke-width", 1);

  // Y axis labels (11px mono/muted)
  svg.append("g")
    .selectAll("text.y-label")
    .data(yTicks)
    .join("text")
    .attr("class", "y-label mono")
    .attr("x", margin.left - 8)
    .attr("y", d => y(d) + 4)
    .attr("text-anchor", "end")
    .attr("font-size", "11px")
    .attr("fill", "var(--muted)")
    .text(d => (options.unit || "") + d.toFixed(options.decimals !== undefined ? options.decimals : 1));

  // X axis labels
  const xTicks = x.ticks(6);
  svg.append("g")
    .selectAll("text.x-label")
    .data(xTicks)
    .join("text")
    .attr("class", "x-label mono")
    .attr("x", d => x(d))
    .attr("y", height - margin.bottom + 18)
    .attr("text-anchor", "middle")
    .attr("font-size", "11px")
    .attr("fill", "var(--muted)")
    .text(d3.timeFormat("%b %Y"));

  // Lines
  const lineGenerator = d3.line()
    .defined((d, i) => seriesDict[d.key][i] !== null && !isNaN(seriesDict[d.key][i]))
    .x((d, i) => x(parsedDates[i]))
    .y((d, i) => y(seriesDict[d.key][i]));

  keys.forEach((k, idx) => {
    const isIndia = k.endsWith(".NS") || k.endsWith(".BO");
    const color = COLORS[idx % COLORS.length];

    const pathData = parsedDates.map((_, i) => ({ key: k, i }));
    svg.append("path")
      .datum(pathData)
      .attr("fill", "none")
      .attr("stroke", color)
      .attr("stroke-width", 1.5)
      .attr("stroke-dasharray", isIndia ? "4,3" : "none")
      .attr("d", lineGenerator);

    // Direct end-of-line label
    const validIndices = pathData.filter(d => seriesDict[k][d.i] !== null && !isNaN(seriesDict[k][d.i]));
    if (validIndices.length > 0) {
      const last = validIndices[validIndices.length - 1];
      const lastX = x(parsedDates[last.i]);
      const lastY = y(seriesDict[k][last.i]);

      svg.append("text")
        .attr("x", lastX + 6)
        .attr("y", lastY + 3)
        .attr("font-size", "11px")
        .attr("font-family", "var(--font-mono)")
        .attr("fill", color)
        .text(`${k} ${isIndia ? "▲" : "●"}`);
    }
  });
}

function renderSmallMultiples(container, dates, seriesDict, options) {
  const keys = Object.keys(seriesDict);
  const gridDiv = document.createElement("div");
  gridDiv.style.display = "grid";
  gridDiv.style.gridTemplateColumns = "repeat(auto-fit, minmax(280px, 1fr))";
  gridDiv.style.gap = "16px";
  container.appendChild(gridDiv);

  keys.forEach((k, idx) => {
    const cell = document.createElement("div");
    cell.style.background = "var(--surface)";
    cell.style.border = "1px solid var(--rule)";
    cell.style.padding = "12px";
    cell.style.borderRadius = "2px";

    const title = document.createElement("div");
    title.style.fontFamily = "var(--font-mono)";
    title.style.fontSize = "12px";
    title.style.marginBottom = "8px";
    title.textContent = `${k} ${k.endsWith(".NS") ? "▲ India" : "● US"}`;
    cell.appendChild(title);

    const subId = `sm_${container.id}_${idx}`;
    const chartDiv = document.createElement("div");
    chartDiv.id = subId;
    cell.appendChild(chartDiv);
    gridDiv.appendChild(cell);

    renderLineChart(subId, dates, { [k]: seriesDict[k] }, { height: 160, smallMultiples: false });
  });
}

export function renderDrawdownChart(containerId, dates, values) {
  const container = document.getElementById(containerId);
  if (!container) return;
  container.innerHTML = "";

  const width = container.clientWidth || 800;
  const height = 220;
  const margin = { top: 16, right: 30, bottom: 24, left: 50 };

  const svg = d3.select(container)
    .append("svg")
    .attr("viewBox", `0 0 ${width} ${height}`)
    .attr("width", "100%")
    .attr("height", height);

  const parseDate = d3.timeParse("%Y-%m-%d");
  const parsedDates = dates.map(parseDate);

  const x = d3.scaleTime()
    .domain(d3.extent(parsedDates))
    .range([margin.left, width - margin.right]);

  const minDD = Math.min(-10, d3.min(values) || 0);
  const y = d3.scaleLinear()
    .domain([minDD, 0])
    .nice()
    .range([height - margin.bottom, margin.top]);

  // Horizontal hairlines
  svg.append("g")
    .selectAll("line.hairline")
    .data(y.ticks(4))
    .join("line")
    .attr("class", "hairline")
    .attr("x1", margin.left)
    .attr("x2", width - margin.right)
    .attr("y1", d => y(d))
    .attr("y2", d => y(d))
    .attr("stroke", "var(--rule)")
    .attr("stroke-width", 1);

  // Y Labels
  svg.append("g")
    .selectAll("text.y-label")
    .data(y.ticks(4))
    .join("text")
    .attr("class", "mono")
    .attr("x", margin.left - 6)
    .attr("y", d => y(d) + 3)
    .attr("text-anchor", "end")
    .attr("font-size", "11px")
    .attr("fill", "var(--muted)")
    .text(d => `${d.toFixed(1)}%`);

  // X Labels
  svg.append("g")
    .selectAll("text.x-label")
    .data(x.ticks(6))
    .join("text")
    .attr("class", "mono")
    .attr("x", d => x(d))
    .attr("y", height - margin.bottom + 16)
    .attr("text-anchor", "middle")
    .attr("font-size", "11px")
    .attr("fill", "var(--muted)")
    .text(d3.timeFormat("%b %Y"));

  // Area under 0
  const area = d3.area()
    .x((_, i) => x(parsedDates[i]))
    .y0(y(0))
    .y1(d => y(d));

  svg.append("path")
    .datum(values)
    .attr("fill", "rgba(179, 64, 42, 0.12)") // muted loss tint
    .attr("d", area);

  // Line
  const line = d3.line()
    .x((_, i) => x(parsedDates[i]))
    .y(d => y(d));

  svg.append("path")
    .datum(values)
    .attr("fill", "none")
    .attr("stroke", "var(--loss)")
    .attr("stroke-width", 1.5)
    .attr("d", line);
}

export function renderHeatmap(containerId, symbols, matrix, options = {}) {
  const container = document.getElementById(containerId);
  if (!container) return;
  container.innerHTML = "";

  const n = symbols.length;
  if (n === 0 || !matrix || matrix.length !== n) {
    container.innerHTML = '<div class="status-msg">Correlation data not available.</div>';
    return;
  }

  // Sort symbols by market so US and India form distinct blocks
  // US symbols first, then India symbols
  const usIndices = [];
  const inIndices = [];
  symbols.forEach((s, i) => {
    if (s.endsWith(".NS") || s.endsWith(".BO")) {
      inIndices.push(i);
    } else {
      usIndices.push(i);
    }
  });

  const sortedOrder = [...usIndices, ...inIndices];
  const sortedSymbols = sortedOrder.map(i => symbols[i]);
  const splitIndex = usIndices.length; // Index where US ends and India begins

  const cellSize = Math.min(38, Math.max(26, Math.floor((container.clientWidth - 110) / n)));
  const margin = { top: 70, right: 20, bottom: 20, left: 90 };
  const width = margin.left + n * cellSize + margin.right;
  const height = margin.top + n * cellSize + margin.bottom;

  const svg = d3.select(container)
    .append("svg")
    .attr("viewBox", `0 0 ${width} ${height}`)
    .attr("width", width)
    .attr("height", height);

  // Diverging color scale: --loss (#B3402A) to --paper (#F5F2EA) to --ink (#1B1A17)
  const colorScale = d3.scaleDiverging()
    .domain([-1.0, 0.0, 1.0])
    .interpolator(d3.interpolateRgbBasis(["#B3402A", "#F5F2EA", "#1B1A17"]));

  // Draw cells
  for (let r = 0; r < n; r++) {
    const origRow = sortedOrder[r];
    for (let c = 0; c < n; c++) {
      const origCol = sortedOrder[c];
      const val = matrix[origRow][origCol];

      const x = margin.left + c * cellSize;
      const y = margin.top + r * cellSize;

      const fill = colorScale(val);
      // Text color: light on dark ends, dark on light center
      const textFill = Math.abs(val) > 0.4 ? "#F5F2EA" : "#1B1A17";

      svg.append("rect")
        .attr("x", x)
        .attr("y", y)
        .attr("width", cellSize - 1)
        .attr("height", cellSize - 1)
        .attr("fill", fill)
        .append("title")
        .text(`${sortedSymbols[r]} / ${sortedSymbols[c]}: ${val.toFixed(2)}`);

      if (cellSize >= 28) {
        svg.append("text")
          .attr("x", x + cellSize / 2)
          .attr("y", y + cellSize / 2 + 3)
          .attr("text-anchor", "middle")
          .attr("font-size", cellSize < 32 ? "9px" : "10px")
          .attr("font-family", "var(--font-mono)")
          .attr("fill", textFill)
          .text(val.toFixed(2));
      }
    }
  }

  // Row labels
  svg.append("g")
    .selectAll("text.row-label")
    .data(sortedSymbols)
    .join("text")
    .attr("x", margin.left - 6)
    .attr("y", (_, i) => margin.top + i * cellSize + cellSize / 2 + 4)
    .attr("text-anchor", "end")
    .attr("font-size", "11px")
    .attr("font-family", "var(--font-mono)")
    .attr("fill", "var(--ink)")
    .text(d => d);

  // Column labels (rotated)
  svg.append("g")
    .selectAll("text.col-label")
    .data(sortedSymbols)
    .join("text")
    .attr("transform", (_, i) => `translate(${margin.left + i * cellSize + cellSize / 2}, ${margin.top - 8}) rotate(-45)`)
    .attr("text-anchor", "start")
    .attr("font-size", "11px")
    .attr("font-family", "var(--font-mono)")
    .attr("fill", "var(--ink)")
    .text(d => d);

  // Thin rule separating US and India blocks
  if (splitIndex > 0 && splitIndex < n) {
    const splitX = margin.left + splitIndex * cellSize - 0.5;
    const splitY = margin.top + splitIndex * cellSize - 0.5;

    // Vertical divider
    svg.append("line")
      .attr("x1", splitX)
      .attr("x2", splitX)
      .attr("y1", margin.top)
      .attr("y2", margin.top + n * cellSize)
      .attr("stroke", "var(--rule)")
      .attr("stroke-width", 2);

    // Horizontal divider
    svg.append("line")
      .attr("x1", margin.left)
      .attr("x2", margin.left + n * cellSize)
      .attr("y1", splitY)
      .attr("y2", splitY)
      .attr("stroke", "var(--rule)")
      .attr("stroke-width", 2);
  }
}

export function renderPcaBiplot(containerId, pcaData) {
  const container = document.getElementById(containerId);
  if (!container) return;
  container.innerHTML = "";

  const points = pcaData.points || [];
  if (points.length === 0) {
    container.innerHTML = '<div class="status-msg">PCA data not available.</div>';
    return;
  }

  const width = container.clientWidth || 500;
  const height = 340;
  const margin = { top: 20, right: 40, bottom: 40, left: 50 };

  const svg = d3.select(container)
    .append("svg")
    .attr("viewBox", `0 0 ${width} ${height}`)
    .attr("width", "100%")
    .attr("height", height);

  const pc1Vals = points.map(p => p.pc1);
  const pc2Vals = points.map(p => p.pc2);

  const maxAbsX = Math.max(0.4, d3.max(pc1Vals.map(Math.abs)) || 0.4) * 1.15;
  const maxAbsY = Math.max(0.4, d3.max(pc2Vals.map(Math.abs)) || 0.4) * 1.15;

  const x = d3.scaleLinear()
    .domain([-maxAbsX, maxAbsX])
    .range([margin.left, width - margin.right]);

  const y = d3.scaleLinear()
    .domain([-maxAbsY, maxAbsY])
    .range([height - margin.bottom, margin.top]);

  // Zero axes
  svg.append("line")
    .attr("x1", margin.left)
    .attr("x2", width - margin.right)
    .attr("y1", y(0))
    .attr("y2", y(0))
    .attr("stroke", "var(--rule)")
    .attr("stroke-width", 1);

  svg.append("line")
    .attr("x1", x(0))
    .attr("x2", x(0))
    .attr("y1", margin.top)
    .attr("y2", height - margin.bottom)
    .attr("stroke", "var(--rule)")
    .attr("stroke-width", 1);

  // Axis Labels with explained variance
  const expVar = pcaData.explained_variance_pct || [0, 0];
  svg.append("text")
    .attr("x", width - margin.right)
    .attr("y", y(0) - 6)
    .attr("text-anchor", "end")
    .attr("font-size", "11px")
    .attr("font-family", "var(--font-mono)")
    .attr("fill", "var(--muted)")
    .text(`PC1 (${expVar[0]}% var) →`);

  svg.append("text")
    .attr("x", x(0) + 6)
    .attr("y", margin.top + 10)
    .attr("text-anchor", "start")
    .attr("font-size", "11px")
    .attr("font-family", "var(--font-mono)")
    .attr("fill", "var(--muted)")
    .text(`↑ PC2 (${expVar[1]}% var)`);

  // Points (dual encoding: US circle, India triangle)
  points.forEach(p => {
    const px = x(p.pc1);
    const py = y(p.pc2);
    const isIndia = p.market === "India";

    if (isIndia) {
      // Triangle
      svg.append("polygon")
        .attr("points", `${px},${py - 5} ${px - 4.5},${py + 4} ${px + 4.5},${py + 4}`)
        .attr("fill", "var(--muted)")
        .attr("stroke", "var(--ink)")
        .attr("stroke-width", 1);
    } else {
      // Circle
      svg.append("circle")
        .attr("cx", px)
        .attr("cy", py)
        .attr("r", 4)
        .attr("fill", "var(--ink)");
    }

    // Label
    svg.append("text")
      .attr("x", px + 6)
      .attr("y", py + 3)
      .attr("font-size", "10px")
      .attr("font-family", "var(--font-mono)")
      .attr("fill", "var(--ink)")
      .text(p.symbol);
  });
}

export function renderDistributionHistogram(containerId, histData, options = {}) {
  const container = document.getElementById(containerId);
  if (!container) return;
  container.innerHTML = "";

  if (!histData || !histData.bins || histData.bins.length === 0) {
    container.innerHTML = '<div class="status-msg">No distribution data available.</div>';
    return;
  }

  const width = container.clientWidth || 560;
  const height = options.height || 260;
  const margin = { top: 25, right: 35, bottom: 35, left: 45 };

  const svg = d3.select(container)
    .append("svg")
    .attr("viewBox", `0 0 ${width} ${height}`)
    .attr("width", "100%")
    .attr("height", height);

  const bins = histData.bins;
  const normalCurve = histData.normal_curve || [];

  const x = d3.scaleLinear()
    .domain([histData.min_x, histData.max_x])
    .range([margin.left, width - margin.right]);

  const maxBinCount = d3.max(bins, d => d.count) || 1;
  const maxNormalY = d3.max(normalCurve, d => d.y) || 1;
  const yMax = Math.max(maxBinCount, maxNormalY) * 1.2;

  const y = d3.scaleLinear()
    .domain([0, yMax])
    .nice()
    .range([height - margin.bottom, margin.top]);

  // Horizontal hairlines
  const yTicks = y.ticks(4);
  svg.append("g")
    .selectAll("line.hairline")
    .data(yTicks)
    .join("line")
    .attr("class", "hairline")
    .attr("x1", margin.left)
    .attr("x2", width - margin.right)
    .attr("y1", d => y(d))
    .attr("y2", d => y(d))
    .attr("stroke", "var(--rule)")
    .attr("stroke-width", 1);

  // Tooltip
  const tooltip = d3.select("body").select(".editorial-tooltip");

  // Histogram Bars
  svg.append("g")
    .selectAll("rect")
    .data(bins)
    .join("rect")
    .attr("x", d => x(d.x0) + 1)
    .attr("y", d => y(d.count))
    .attr("width", d => Math.max(1, x(d.x1) - x(d.x0) - 1.5))
    .attr("height", d => Math.max(0, height - margin.bottom - y(d.count)))
    .attr("fill", d => (d.center <= histData.var_95_pct) ? "rgba(139, 37, 0, 0.22)" : "rgba(27, 26, 23, 0.14)")
    .attr("stroke", d => (d.center <= histData.var_95_pct) ? "var(--loss)" : "var(--ink)")
    .attr("stroke-width", 1)
    .attr("stroke-opacity", 0.6)
    .on("mouseenter", (event, d) => {
      if (!tooltip.empty()) {
        const isTail = d.center <= histData.var_95_pct;
        tooltip
          .style("display", "block")
          .html(`<strong>Return:</strong> [${d.x0}% to ${d.x1}%]<br><strong>Frequency:</strong> ${d.count} trading days${isTail ? '<br><span style="color:var(--loss);">⚠ 95% Tail Risk Loss Zone</span>' : ''}`);
      }
    })
    .on("mousemove", (event) => {
      if (!tooltip.empty()) {
        tooltip
          .style("left", `${event.pageX + 12}px`)
          .style("top", `${event.pageY - 28}px`);
      }
    })
    .on("mouseleave", () => {
      if (!tooltip.empty()) tooltip.style("display", "none");
    });

  // Theoretical Gaussian Normal Curve
  if (normalCurve.length > 1) {
    const lineGen = d3.line()
      .x(d => x(d.x))
      .y(d => y(d.y))
      .curve(d3.curveBasis);

    svg.append("path")
      .datum(normalCurve)
      .attr("fill", "none")
      .attr("stroke", "var(--ink)")
      .attr("stroke-width", 1.5)
      .attr("stroke-dasharray", "4,3")
      .attr("d", lineGen);
  }

  // Vertical line: 95% VaR
  if (histData.var_95_pct !== undefined && histData.var_95_pct >= histData.min_x && histData.var_95_pct <= histData.max_x) {
    const varX = x(histData.var_95_pct);
    svg.append("line")
      .attr("x1", varX)
      .attr("x2", varX)
      .attr("y1", margin.top)
      .attr("y2", height - margin.bottom)
      .attr("stroke", "var(--loss)")
      .attr("stroke-width", 1.5);

    svg.append("text")
      .attr("x", varX - 4)
      .attr("y", margin.top + 10)
      .attr("text-anchor", "end")
      .attr("font-size", "10px")
      .attr("font-family", "var(--font-mono)")
      .attr("font-weight", "600")
      .attr("fill", "var(--loss)")
      .text(`95% VaR (${histData.var_95_pct}%)`);
  }

  // Vertical line: 95% CVaR (Expected Shortfall)
  if (histData.cvar_95_pct !== undefined && histData.cvar_95_pct >= histData.min_x && histData.cvar_95_pct <= histData.max_x) {
    const cvarX = x(histData.cvar_95_pct);
    svg.append("line")
      .attr("x1", cvarX)
      .attr("x2", cvarX)
      .attr("y1", margin.top + 18)
      .attr("y2", height - margin.bottom)
      .attr("stroke", "var(--loss)")
      .attr("stroke-width", 1.5)
      .attr("stroke-dasharray", "3,2");

    svg.append("text")
      .attr("x", cvarX - 4)
      .attr("y", margin.top + 24)
      .attr("text-anchor", "end")
      .attr("font-size", "10px")
      .attr("font-family", "var(--font-mono)")
      .attr("font-weight", "600")
      .attr("fill", "var(--loss)")
      .text(`95% CVaR (${histData.cvar_95_pct}%)`);
  }

  // Axes
  const xAxis = d3.axisBottom(x).ticks(7).tickFormat(d => `${d}%`);
  svg.append("g")
    .attr("transform", `translate(0, ${height - margin.bottom})`)
    .call(xAxis)
    .call(g => g.select(".domain").attr("stroke", "var(--rule)"))
    .call(g => g.selectAll(".tick line").attr("stroke", "var(--rule)"))
    .call(g => g.selectAll(".tick text").attr("fill", "var(--muted)").attr("font-family", "var(--font-mono)").attr("font-size", "10px"));

  const yAxis = d3.axisLeft(y).ticks(4);
  svg.append("g")
    .attr("transform", `translate(${margin.left}, 0)`)
    .call(yAxis)
    .call(g => g.select(".domain").attr("stroke", "var(--rule)"))
    .call(g => g.selectAll(".tick line").attr("stroke", "var(--rule)"))
    .call(g => g.selectAll(".tick text").attr("fill", "var(--muted)").attr("font-family", "var(--font-mono)").attr("font-size", "10px"));

  // Axis Labels
  svg.append("text")
    .attr("x", width - margin.right)
    .attr("y", height - margin.bottom + 28)
    .attr("text-anchor", "end")
    .attr("font-size", "10px")
    .attr("font-family", "var(--font-mono)")
    .attr("fill", "var(--muted)")
    .text("Daily Return (%) →");

  svg.append("text")
    .attr("x", margin.left)
    .attr("y", margin.top - 8)
    .attr("text-anchor", "start")
    .attr("font-size", "10px")
    .attr("font-family", "var(--font-mono)")
    .attr("fill", "var(--muted)")
    .text("↑ Days");
}

