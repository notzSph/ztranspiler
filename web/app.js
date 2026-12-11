const state = {
  instruments: [],
  instrument: null,
  bars: [],
  result: null,
  generatedTarget: "python",
  requestNumber: 0,
};

const elements = {
  instrumentSelect: document.querySelector("#instrument-select"),
  quantity: document.querySelector("#quantity-input"),
  startingCash: document.querySelector("#starting-cash-input"),
  commission: document.querySelector("#commission-input"),
  slippage: document.querySelector("#slippage-input"),
  runButton: document.querySelector("#run-button"),
  runIcon: document.querySelector("#run-icon"),
  runSpinner: document.querySelector("#run-spinner"),
  runButtonLabel: document.querySelector("#run-button-label"),
  source: document.querySelector("#source-editor"),
  sourceCount: document.querySelector("#source-count"),
  chart: document.querySelector("#price-chart"),
  chartTitle: document.querySelector("#chart-title"),
  chartEmpty: document.querySelector("#chart-empty"),
  barCount: document.querySelector("#bar-count"),
  legend: document.querySelector("#chart-legend"),
  barDetail: document.querySelector("#bar-detail"),
  notice: document.querySelector("#notice"),
  error: document.querySelector("#error-panel"),
  status: document.querySelector("#run-status"),
  tradeRows: document.querySelector("#trade-rows"),
  tradeCount: document.querySelector("#trade-count"),
  metricCurrency: document.querySelector("#metric-currency"),
  openPosition: document.querySelector("#open-position"),
  code: document.querySelector("#generated-code"),
  fastLength: document.querySelector("#fast-length"),
  slowLength: document.querySelector("#slow-length"),
  builderValidation: document.querySelector("#builder-validation"),
};

const seriesColors = ["#f0ad68", "#76a9ff", "#c08bff", "#42d3c2"];

async function requestJson(path, options = {}) {
  const response = await fetch(path, options);
  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new Error(`Server returned a non-JSON response (${response.status}).`);
  }
  if (!response.ok) {
    const detail = payload.error;
    const line = detail?.line ? ` on line ${detail.line}` : "";
    const error = new Error(`${detail?.message ?? "Request failed."}${line}`);
    error.code = detail?.code ?? "REQUEST_FAILED";
    throw error;
  }
  return payload;
}

function showError(error) {
  elements.error.hidden = false;
  elements.error.replaceChildren();
  const code = document.createElement("strong");
  code.textContent = error.code ?? "REQUEST_FAILED";
  const message = document.createElement("span");
  message.textContent = error.message;
  elements.error.append(code, message);
  elements.status.textContent = "Failed";
  elements.status.className = "run-status failure";
}

function clearError() {
  elements.error.hidden = true;
  elements.error.replaceChildren();
}

function setSource(source) {
  elements.source.value = source;
  elements.sourceCount.textContent = `${source.length} chars`;
  const versionMatch = source.match(/^\s*\/\/\@version=(5|6)/m);
  document.querySelector("#pine-version").textContent = versionMatch
    ? `Pine v${versionMatch[1]}`
    : "Version required";
}

function buildSourceFromBlocks() {
  const fast = Number(elements.fastLength.value);
  const slow = Number(elements.slowLength.value);
  if (!Number.isInteger(fast) || !Number.isInteger(slow) || fast < 2 || slow < 3 || fast > 500 || slow > 500) {
    elements.builderValidation.textContent = "Lengths must be whole numbers from 2 to 500.";
    elements.builderValidation.className = "validation-error";
    return false;
  }
  if (fast >= slow) {
    elements.builderValidation.textContent = "Fast SMA length must be lower than slow SMA length.";
    elements.builderValidation.className = "validation-error";
    return false;
  }

  const source = [
    "//@version=5",
    'strategy("Dual SMA Cross")',
    "",
    `fastLength = ${fast}`,
    `slowLength = ${slow}`,
    "fastAverage = ta.sma(close, fastLength)",
    "slowAverage = ta.sma(close, slowLength)",
    "enterLong = ta.crossover(fastAverage, slowAverage)",
    "exitLong = ta.crossunder(fastAverage, slowAverage)",
    'plot(fastAverage, title="Fast SMA")',
    'plot(slowAverage, title="Slow SMA")',
    "",
  ].join("\n");
  setSource(source);
  elements.builderValidation.textContent =
    "Block settings applied. Run the strategy to update the chart and ledger.";
  elements.builderValidation.className = "";
  return true;
}

async function loadInstrument(symbol, shouldRun = true) {
  clearError();
  elements.notice.textContent = `Loading ${symbol} sample bars…`;
  const payload = await requestJson(`/api/data?symbol=${encodeURIComponent(symbol)}`);
  state.instrument = payload.instrument;
  state.bars = payload.bars;
  state.result = null;
  elements.chartTitle.textContent = `${state.instrument.name} · ${state.instrument.interval}`;
  elements.barCount.textContent =
    `${state.bars.length.toLocaleString()} bars · ${state.instrument.asset_class}`;
  elements.quantity.value = state.instrument.default_quantity;
  elements.metricCurrency.textContent = state.instrument.currency;
  elements.notice.textContent =
    `Synthetic sample. ${state.instrument.symbol} uses ${state.instrument.point_value} ` +
    `${state.instrument.currency} per price point and configured unit.`;
  drawChart();
  if (shouldRun) {
    await runStrategy();
  }
}

async function runStrategy() {
  const source = elements.source.value;
  if (!source.trim()) {
    const error = new Error("Enter a strategy or build one from blocks.");
    error.code = "EMPTY_SOURCE";
    showError(error);
    return;
  }

  clearError();
  elements.runButton.disabled = true;
  elements.runIcon.hidden = true;
  elements.runSpinner.hidden = false;
  elements.runButtonLabel.textContent = "Running";
  elements.status.textContent = "Engine running";
  elements.status.className = "run-status";
  const requestNumber = ++state.requestNumber;
  try {
    const result = await requestJson("/api/run", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        source,
        symbol: state.instrument.symbol,
        config: {
          quantity: Number(elements.quantity.value),
          commission_per_unit: Number(elements.commission.value),
          slippage_bps: Number(elements.slippage.value),
          starting_cash: Number(elements.startingCash.value),
        },
      }),
    });
    if (requestNumber !== state.requestNumber) {
      return;
    }
    state.result = result;
    renderResults(result);
    drawChart();
    elements.status.textContent = `${result.strategy.engine} · complete`;
    elements.status.className = "run-status success";
    elements.notice.textContent =
      `${result.strategy.name} evaluated on ` +
      `${result.backtest.summary.bars.toLocaleString()} closed bars. ` +
      "Signals fill at the next bar open.";
  } catch (error) {
    if (requestNumber === state.requestNumber) {
      showError(error);
    }
  } finally {
    if (requestNumber === state.requestNumber) {
      elements.runButton.disabled = false;
      elements.runSpinner.hidden = true;
      elements.runIcon.hidden = false;
      elements.runButtonLabel.textContent = "Run strategy";
    }
  }
}

function renderResults(result) {
  const { summary, trades, open_position: openPosition, assumptions } = result.backtest;
  const currency = result.instrument.currency;
  elements.metricCurrency.textContent = currency;
  document.querySelector("#metric-pnl").textContent = formatMoney(summary.net_profit, currency);
  document.querySelector("#metric-return").textContent = formatPercent(summary.total_return_pct);
  document.querySelector("#metric-drawdown").textContent = formatPercent(summary.max_drawdown_pct);
  document.querySelector("#metric-win-rate").textContent =
    summary.win_rate_pct === null ? "--" : formatPercent(summary.win_rate_pct);
  const tradeLabel = summary.closed_trades === 1 ? "trade" : "trades";
  document.querySelector("#metric-trades").textContent =
    `${summary.closed_trades} closed ${tradeLabel}`;
  document.querySelector("#metric-profit-factor").textContent =
    summary.profit_factor === null ? "--" : Number(summary.profit_factor).toFixed(2);
  elements.tradeCount.textContent = String(trades.length);
  renderTrades(trades, currency);
  const pendingOrder = result.backtest.pending_order_at_dataset_end;
  elements.openPosition.hidden = !openPosition && !pendingOrder;
  const positionText = openPosition
    ? [
        `Open long from ${formatPrice(openPosition.entry_price)}`,
        `at ${formatTimestamp(openPosition.entry_timestamp)}`,
        `unrealized ${formatMoney(openPosition.unrealized_pnl, currency)}.`,
        "No forced close at dataset end.",
      ].join(" ")
    : "";
  const pendingText = pendingOrder
    ? `Final-bar ${pendingOrder} signal has no next bar, so it remains unfilled.`
    : "";
  elements.openPosition.textContent = [positionText, pendingText].filter(Boolean).join(" ");
  elements.code.textContent = result.generated[state.generatedTarget];
  elements.chartEmpty.hidden = true;
  elements.notice.title = [
    `Fill: ${assumptions.fill_policy}`,
    `Quantity ${assumptions.quantity}`,
    `point value ${assumptions.point_value}`,
    `commission ${assumptions.commission_per_unit_per_side}/unit/side`,
    `slippage ${assumptions.slippage_bps} bps/side.`,
  ].join("; ");
}

function renderTrades(trades, currency) {
  elements.tradeRows.replaceChildren();
  if (!trades.length) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.className = "empty-cell";
    cell.colSpan = 5;
    cell.textContent = "No closed trades in this sample range.";
    row.append(cell);
    elements.tradeRows.append(row);
    return;
  }

  for (const trade of trades) {
    const row = document.createElement("tr");
    const values = [
      formatTimestamp(trade.entry_timestamp),
      formatTimestamp(trade.exit_timestamp),
      formatPrice(trade.entry_price),
      formatPrice(trade.exit_price),
      formatMoney(trade.net_pnl, currency),
    ];
    values.forEach((value, index) => {
      const cell = document.createElement("td");
      cell.textContent = value;
      if (index === 4) cell.className = trade.net_pnl >= 0 ? "positive" : "negative";
      row.append(cell);
    });
    elements.tradeRows.append(row);
  }
}

function drawChart() {
  const canvas = elements.chart;
  const bounds = canvas.getBoundingClientRect();
  if (!bounds.width || !bounds.height) return;
  const pixelRatio = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = Math.floor(bounds.width * pixelRatio);
  canvas.height = Math.floor(bounds.height * pixelRatio);
  const context = canvas.getContext("2d");
  context.scale(pixelRatio, pixelRatio);

  const width = bounds.width;
  const height = bounds.height;
  const bars = state.bars;
  context.clearRect(0, 0, width, height);
  if (!bars.length) return;

  const series = state.result?.series ?? {};
  const allValues = bars.flatMap((bar) => [bar.low, bar.high]);
  Object.values(series).forEach((values) => {
    values.forEach((value) => {
      if (value !== null && Number.isFinite(value)) allValues.push(value);
    });
  });
  let minimum = Math.min(...allValues);
  let maximum = Math.max(...allValues);
  if (minimum === maximum) {
    minimum -= 1;
    maximum += 1;
  }
  const padding = (maximum - minimum) * 0.08;
  minimum -= padding;
  maximum += padding;
  const plot = { left: 52, right: width - 12, top: 16, bottom: height - 24 };
  const x = (index) => plot.left + (index / Math.max(bars.length - 1, 1)) * (plot.right - plot.left);
  const y = (value) => plot.bottom - ((value - minimum) / (maximum - minimum)) * (plot.bottom - plot.top);

  context.font = '9px "SFMono-Regular", Consolas, monospace';
  context.textAlign = "right";
  for (let line = 0; line <= 4; line += 1) {
    const value = minimum + ((maximum - minimum) * line) / 4;
    const lineY = y(value);
    context.strokeStyle = "rgba(132, 150, 164, 0.15)";
    context.beginPath();
    context.moveTo(plot.left, lineY);
    context.lineTo(plot.right, lineY);
    context.stroke();
    context.fillStyle = "#71818e";
    context.fillText(value.toFixed(state.instrument.symbol === "EURUSD" ? 5 : 2), plot.left - 7, lineY + 3);
  }

  const spacing = (plot.right - plot.left) / Math.max(bars.length - 1, 1);
  const candleWidth = Math.max(1, Math.min(5, spacing * 0.62));
  bars.forEach((bar, index) => {
    const center = x(index);
    const openY = y(bar.open);
    const closeY = y(bar.close);
    const up = bar.close >= bar.open;
    context.strokeStyle = up ? "#55d6a5" : "#f07d79";
    context.fillStyle = up ? "#55d6a5" : "#f07d79";
    context.lineWidth = 1;
    context.beginPath();
    context.moveTo(center, y(bar.high));
    context.lineTo(center, y(bar.low));
    context.stroke();
    const bodyTop = Math.min(openY, closeY);
    const bodyHeight = Math.max(1, Math.abs(closeY - openY));
    context.fillRect(center - candleWidth / 2, bodyTop, candleWidth, bodyHeight);
  });

  const seriesEntries = Object.entries(series);
  seriesEntries.forEach(([name, values], seriesIndex) => {
    context.strokeStyle = seriesColors[seriesIndex % seriesColors.length];
    context.lineWidth = 1.6;
    context.beginPath();
    let drawing = false;
    values.forEach((value, index) => {
      if (value === null || !Number.isFinite(value)) {
        drawing = false;
        return;
      }
      if (!drawing) {
        context.moveTo(x(index), y(value));
        drawing = true;
      } else {
        context.lineTo(x(index), y(value));
      }
    });
    context.stroke();
  });

  if (state.result) {
    const indexByTimestamp = new Map(bars.map((bar, index) => [bar.timestamp, index]));
    const drawMarker = (timestamp, color, marker) => {
      const index = indexByTimestamp.get(timestamp);
      if (index === undefined) return;
      context.fillStyle = color;
      context.beginPath();
      context.arc(x(index), y(bars[index].close), 3.2, 0, Math.PI * 2);
      context.fill();
      context.strokeStyle = "#10151b";
      context.lineWidth = 1;
      context.stroke();
      context.fillStyle = color;
      context.font = "8px sans-serif";
      context.textAlign = "center";
      context.fillText(marker, x(index), y(bars[index].close) - 7);
    };
    state.result.backtest.trades.forEach((trade) => {
      drawMarker(trade.entry_timestamp, "#55d6a5", "IN");
      drawMarker(trade.exit_timestamp, "#f07d79", "OUT");
    });
    const openPosition = state.result.backtest.open_position;
    if (openPosition) drawMarker(openPosition.entry_timestamp, "#55d6a5", "IN");
  }

  renderLegend(seriesEntries);
  elements.chartEmpty.hidden = Boolean(state.result);
}

function renderLegend(seriesEntries) {
  elements.legend.replaceChildren();
  const priceItem = createLegendItem("OHLC price", "price");
  elements.legend.append(priceItem);
  seriesEntries.forEach(([name], index) => {
    elements.legend.append(createLegendItem(name, `series-${index % seriesColors.length}`));
  });
  if (state.result) {
    elements.legend.append(createLegendItem("Entry / exit", "signal"));
  }
}

function createLegendItem(label, colorClass) {
  const item = document.createElement("span");
  item.className = "legend-item";
  const swatch = document.createElement("span");
  swatch.classList.add("legend-swatch", colorClass);
  const text = document.createElement("span");
  text.textContent = label;
  item.append(swatch, text);
  return item;
}

function inspectChartPoint(event) {
  if (!state.bars.length) return;
  const bounds = elements.chart.getBoundingClientRect();
  const plotLeft = 52;
  const plotRight = bounds.width - 12;
  const relative = Math.min(1, Math.max(0, (event.clientX - bounds.left - plotLeft) / (plotRight - plotLeft)));
  const index = Math.round(relative * (state.bars.length - 1));
  const bar = state.bars[index];
  const seriesValues = Object.entries(state.result?.series ?? {})
    .map(([name, values]) => `${name} ${values[index] === null ? "NA" : formatPrice(values[index])}`)
    .join(" · ");
  const barSummary = [
    formatTimestamp(bar.timestamp),
    `O ${formatPrice(bar.open)}`,
    `H ${formatPrice(bar.high)}`,
    `L ${formatPrice(bar.low)}`,
    `C ${formatPrice(bar.close)}`,
    `Vol ${bar.volume}`,
    seriesValues,
  ].filter(Boolean);
  elements.barDetail.textContent = barSummary.join(" · ");
}

function formatMoney(value, currency) {
  return new Intl.NumberFormat(undefined, {
    style: "currency",
    currency,
    maximumFractionDigits: 2,
  }).format(value);
}

function formatPercent(value) {
  return `${Number(value).toFixed(2)}%`;
}

function formatPrice(value) {
  const digits = state.instrument?.symbol === "EURUSD" ? 5 : 3;
  return Number(value).toFixed(digits);
}

function formatTimestamp(value) {
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "UTC",
    timeZoneName: "short",
  }).format(new Date(value));
}

function switchAuthoringMode(mode) {
  const blocksActive = mode === "blocks";
  document.querySelector("#block-builder").hidden = !blocksActive;
  document.querySelector("#pine-editor-panel").hidden = blocksActive;
  document.querySelectorAll(".mode-tab").forEach((button) => {
    button.classList.toggle("active", button.dataset.mode === mode);
    button.setAttribute("aria-selected", button.dataset.mode === mode ? "true" : "false");
  });
}

async function initialize() {
  try {
    const [instrumentPayload, examplePayload] = await Promise.all([
      requestJson("/api/symbols"),
      requestJson("/api/example"),
    ]);
    state.instruments = instrumentPayload.instruments;
    state.instruments.forEach((instrument) => {
      const option = document.createElement("option");
      option.value = instrument.symbol;
      option.textContent = `${instrument.symbol} · ${instrument.asset_class}`;
      elements.instrumentSelect.append(option);
    });
    elements.instrumentSelect.disabled = false;
    setSource(examplePayload.source);
    elements.sourceCount.textContent = `${elements.source.value.length} chars`;
    await loadInstrument("EURUSD");
    elements.runButton.disabled = false;
  } catch (error) {
    showError(error);
    elements.notice.textContent = "The local workspace could not initialize.";
  }
}

elements.runButton.addEventListener("click", runStrategy);
elements.instrumentSelect.addEventListener("change", async (event) => {
  try {
    await loadInstrument(event.target.value);
  } catch (error) {
    showError(error);
  }
});
elements.source.addEventListener("input", () => {
  elements.sourceCount.textContent = `${elements.source.value.length} chars`;
  const versionMatch = elements.source.value.match(/^\s*\/\/\@version=(5|6)/m);
  document.querySelector("#pine-version").textContent = versionMatch
    ? `Pine v${versionMatch[1]}`
    : "Version required";
});
document.querySelector("#apply-blocks").addEventListener("click", () => {
  if (buildSourceFromBlocks()) {
    switchAuthoringMode("pine");
    runStrategy();
  }
});
document.querySelectorAll(".mode-tab").forEach((button) => {
  button.addEventListener("click", () => switchAuthoringMode(button.dataset.mode));
});
document.querySelectorAll(".code-tab").forEach((button) => {
  button.addEventListener("click", () => {
    state.generatedTarget = button.dataset.target;
    document.querySelectorAll(".code-tab").forEach((tab) => tab.classList.toggle("active", tab === button));
    if (state.result) elements.code.textContent = state.result.generated[state.generatedTarget];
  });
});
elements.chart.addEventListener("pointermove", inspectChartPoint);
elements.chart.addEventListener("pointerleave", () => {
  elements.barDetail.textContent = "Point to the chart to inspect a bar.";
});
window.addEventListener("resize", drawChart);
document.addEventListener("keydown", (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
    event.preventDefault();
    runStrategy();
  }
});

initialize();
