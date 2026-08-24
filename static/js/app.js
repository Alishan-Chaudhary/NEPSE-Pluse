(() => {
  const body = document.body;
  const INDEX_SYMBOL = body.dataset.indexSymbol;
  const DEFAULT_WATCHLIST = body.dataset.defaultWatchlist.split(",").filter(Boolean);
  const WATCHLIST_KEY = "nepse_pulse_watchlist";

  const QUOTES_POLL_MS = 20000;
  const STATUS_POLL_MS = 15000;

  let activeSymbol = null;
  let detailChart = null;
  let heroSparkline = null;
  let lastPrices = {};
  let symbolNames = {}; // symbol -> display name, filled in from search results

  const $ = (id) => document.getElementById(id);

  // ---------- Watchlist (persisted in this browser) ----------
  function loadWatchlist() {
    try {
      const raw = localStorage.getItem(WATCHLIST_KEY);
      if (raw) return JSON.parse(raw);
    } catch (e) { /* ignore corrupt storage */ }
    return [...DEFAULT_WATCHLIST];
  }
  function saveWatchlist(list) {
    localStorage.setItem(WATCHLIST_KEY, JSON.stringify(list));
  }
  let watchlist = loadWatchlist();

  function addToWatchlist(sym) {
    if (sym === INDEX_SYMBOL) return;
    if (!watchlist.includes(sym)) {
      watchlist.push(sym);
      saveWatchlist(watchlist);
      refreshQuotes();
    }
  }
  function removeFromWatchlist(sym) {
    watchlist = watchlist.filter((s) => s !== sym);
    saveWatchlist(watchlist);
    if (activeSymbol === sym) {
      activeSymbol = null;
      $("detail-panel").style.display = "none";
    }
    refreshQuotes();
  }

  function fmt(n) {
    if (n === null || n === undefined) return "—";
    return Number(n).toLocaleString(undefined, { maximumFractionDigits: 2, minimumFractionDigits: 2 });
  }

  function pctDelta(actual, predicted) {
    if (!actual || predicted === null || predicted === undefined) return null;
    return ((predicted - actual) / actual) * 100;
  }
  function deltaClass(pct) {
    if (pct === null) return "flat";
    if (pct > 0.01) return "up";
    if (pct < -0.01) return "down";
    return "flat";
  }
  function arrow(pct) {
    if (pct === null) return "→";
    if (pct > 0.01) return "▲";
    if (pct < -0.01) return "▼";
    return "→";
  }

  // ---------- Clock ----------
  function tickClock() {
    const nepalNow = new Date().toLocaleTimeString("en-US", { timeZone: "Asia/Kathmandu", hour12: false });
    $("clock").textContent = nepalNow + " NPT";
  }
  setInterval(tickClock, 1000);
  tickClock();

  // ---------- Status ----------
  let marketOpen = false;
  async function refreshStatus() {
    try {
      const res = await fetch("/api/status");
      const data = await res.json();
      marketOpen = !!data.is_market_open;
      const badge = $("market-badge");
      const text = $("market-badge-text");
      if (marketOpen) {
        badge.className = "badge open";
        text.textContent = "Market open";
      } else {
        badge.className = "badge closed";
        text.textContent = data.is_trading_day ? "Market closed (outside hours)" : "Market closed (non-trading day)";
      }
    } catch (e) {
      console.error("status fetch failed", e);
    }
  }

  // ---------- Symbol search ----------
  let searchDebounce = null;
  const searchInput = $("symbol-search");
  const searchResultsEl = $("search-results");

  searchInput.addEventListener("input", () => {
    clearTimeout(searchDebounce);
    const q = searchInput.value.trim();
    searchDebounce = setTimeout(() => runSearch(q), 200);
  });
  document.addEventListener("click", (e) => {
    if (!e.target.closest(".search-bar")) searchResultsEl.style.display = "none";
  });

  async function runSearch(q) {
    try {
      const res = await fetch(`/api/symbols?q=${encodeURIComponent(q)}`);
      const payload = await res.json();
      renderSearchResults(payload.results || []);
    } catch (e) {
      console.error("symbol search failed", e);
    }
  }

  function renderSearchResults(results) {
    if (!results.length) {
      searchResultsEl.innerHTML = `<div class="search-empty">No matches yet — the symbol directory fills in as the app polls NEPSE. Try again shortly, or check the exact ticker.</div>`;
      searchResultsEl.style.display = "block";
      return;
    }
    searchResultsEl.innerHTML = results.map((r) => {
      symbolNames[r.symbol] = r.name || r.symbol;
      const already = watchlist.includes(r.symbol) || r.symbol === INDEX_SYMBOL;
      return `<div class="search-result" data-symbol="${r.symbol}">
        <span class="sr-symbol">${r.symbol}</span>
        <span class="sr-name">${r.name || ""}</span>
        <span class="sr-action">${already ? "✓ tracked" : "+ add"}</span>
      </div>`;
    }).join("");
    searchResultsEl.style.display = "block";
    searchResultsEl.querySelectorAll(".search-result").forEach((el) => {
      el.addEventListener("click", () => {
        const sym = el.dataset.symbol;
        if (sym === INDEX_SYMBOL) {
          selectSymbol(INDEX_SYMBOL);
        } else {
          addToWatchlist(sym);
          selectSymbol(sym);
        }
        searchInput.value = "";
        searchResultsEl.style.display = "none";
      });
    });
  }

  // ---------- Ticker tape ----------
  function renderTicker(data) {
    const syms = [INDEX_SYMBOL, ...watchlist];
    const parts = syms.map((sym) => {
      const entry = data[sym];
      if (!entry || !entry.found) return "";
      const prev = lastPrices[sym];
      const pct = prev ? ((entry.actual - prev) / prev) * 100 : 0;
      const cls = deltaClass(pct);
      const label = sym === INDEX_SYMBOL ? "NEPSE" : sym;
      return `<span class="item ${cls}">${label} ${fmt(entry.actual)} ${arrow(pct)} ${Math.abs(pct).toFixed(2)}%</span>`;
    }).join("");
    $("ticker-track").innerHTML = parts + parts;
  }

  // ---------- Hero (index) ----------
  function renderHero(data) {
    const entry = data[INDEX_SYMBOL];
    if (!entry || !entry.found) return;
    $("hero-price").textContent = fmt(entry.actual);
    const pct = pctDelta(entry.actual, entry.predicted);
    const cls = deltaClass(pct);
    $("hero-delta").className = `delta ${cls}`;
    $("hero-delta").textContent = pct === null ? "—" : `${arrow(pct)} ${pct.toFixed(2)}% forecast move`;
    $("hero-predicted").textContent = fmt(entry.predicted);
    $("hero-model-tag").textContent = entry.model_type || "";
    $("hero-pred-label").textContent = entry.prediction_label || "Forecast";
  }

  function renderPredictionTypes(sym, entry) {
    if (!entry || !entry.found || !entry.predictions) return;
    const p = entry.predictions;
    $("prediction-symbol-note").textContent = `${sym}: ${entry.is_live ? "live verified price" : "last verified price (stale)"}${entry.as_of ? ` · as of ${new Date(entry.as_of).toLocaleString()}` : ""}`;
    $("live-prediction").textContent = fmt(p.live);
    $("daily-prediction").textContent = `Open ${fmt(p.daily.next_open)} · Close ${fmt(p.daily.next_close)}`;
    $("weekly-prediction").textContent = p.week.map((x) => `${x.date.slice(5)} ${fmt(x.predicted_close)}`).join(" · ");
  }

  async function refreshMarketOutlook() {
    try {
      const res = await fetch("/api/market-outlook");
      const data = await res.json();
      if (!data.available) { $("outlook-summary").textContent = data.message || "Outlook unavailable."; return; }
      $("outlook-summary").textContent = `NEPSE model outlook: ${data.outlook} (${data.estimated_change_pct >= 0 ? "+" : ""}${data.estimated_change_pct}% over five sessions).`;
      $("outlook-stats").innerHTML = [`Listed ${data.listed_companies ?? "—"}`, `Traded ${data.traded_companies ?? "—"}`, `Gainers ${data.gainers ?? "—"}`, `Losers ${data.losers ?? "—"}`].map((x) => `<span>${x}</span>`).join("");
      $("week-path").innerHTML = (data.next_week || []).map((x) => `<span>${x.date.slice(5)}: ${fmt(x.predicted_close)}</span>`).join("");
    } catch (e) { console.error("outlook fetch failed", e); }
  }

  // ---------- Stock grid ----------
  function renderGrid(data) {
    const grid = $("stock-grid");
    grid.innerHTML = "";
    if (watchlist.length === 0) {
      grid.innerHTML = `<div class="empty-watchlist">No stocks in your watchlist yet — search above to add one.</div>`;
      return;
    }
    watchlist.forEach((sym) => {
      const entry = data[sym];
      const card = document.createElement("div");
      card.className = "stock-card" + (sym === activeSymbol ? " active" : "");
      card.dataset.symbol = sym;

      if (!entry || !entry.found) {
        card.innerHTML = `<div class="sym">${sym}</div><div class="price-label">Current price</div><div class="price">—</div><div class="pred-line">waiting for data…</div>
          <button class="remove-btn" title="Remove">×</button>`;
      } else {
        const pct = pctDelta(entry.actual, entry.predicted);
        const cls = deltaClass(pct);
        card.innerHTML = `
          <button class="remove-btn" title="Remove">×</button>
          <div class="sym">${sym}${symbolNames[sym] ? `<span class="name">${symbolNames[sym]}</span>` : ""}</div>
          <div class="price-label">Current price</div>
          <div class="price">${fmt(entry.actual)}</div>
          <div class="delta ${cls}">${pct === null ? "—" : arrow(pct) + " " + pct.toFixed(2) + "%"}</div>
          <div class="pred-line">${entry.prediction_label || "forecast"}: <strong>${fmt(entry.predicted)}</strong>
            <span class="model-tag">${entry.model_type || ""}</span>
          </div>`;
      }
      card.addEventListener("click", (e) => {
        if (e.target.classList.contains("remove-btn")) {
          removeFromWatchlist(sym);
          return;
        }
        selectSymbol(sym);
      });
      grid.appendChild(card);
    });
  }

  // ---------- Quotes polling ----------
  async function refreshQuotes() {
    const syms = [INDEX_SYMBOL, ...watchlist, ...(activeSymbol ? [activeSymbol] : [])];
    const unique = [...new Set(syms)];
    try {
      const res = await fetch(`/api/quotes?symbols=${encodeURIComponent(unique.join(","))}`);
      const payload = await res.json();
      const data = payload.data || {};

      renderTicker(data);
      renderHero(data);
      renderGrid(data);
      renderPredictionTypes(activeSymbol || INDEX_SYMBOL, data[activeSymbol || INDEX_SYMBOL]);

      unique.forEach((sym) => { if (data[sym] && data[sym].found) lastPrices[sym] = data[sym].actual; });

      if (activeSymbol) {
        $("detail-title").textContent = symbolNames[activeSymbol] ? `${activeSymbol} — ${symbolNames[activeSymbol]}` : activeSymbol;
        loadDetail(activeSymbol);
      }
    } catch (e) {
      console.error("quotes fetch failed", e);
    }
  }

  // ---------- Detail panel ----------
  function selectSymbol(sym) {
    activeSymbol = sym;
    document.querySelectorAll(".stock-card").forEach((c) => c.classList.toggle("active", c.dataset.symbol === sym));
    $("detail-panel").style.display = "block";
    $("detail-title").textContent = symbolNames[sym] ? `${sym} — ${symbolNames[sym]}` : sym;
    loadDetail(sym);
  }

  async function loadDetail(sym) {
    try {
      const res = await fetch(`/api/history/${sym}`);
      const payload = await res.json();
      const labels = payload.actual.map((p) => new Date(p.ts).toLocaleString());
      const actualSeries = payload.actual.map((p) => p.price);
      const predSeries = payload.predictions.map((p) => p.predicted_price);
      const padded = new Array(Math.max(actualSeries.length - predSeries.length, 0)).fill(null).concat(predSeries);

      if (detailChart) detailChart.destroy();
      const ctx = document.getElementById("detail-chart");
      detailChart = new Chart(ctx, {
        type: "line",
        data: {
          labels,
          datasets: [
            { label: "Actual", data: actualSeries, borderColor: "#E8A23D", backgroundColor: "transparent", tension: 0.25, pointRadius: 0 },
            { label: "Predicted", data: padded, borderColor: "#35B37E", backgroundColor: "transparent", borderDash: [4, 3], tension: 0.25, pointRadius: 0 },
          ],
        },
        options: {
          responsive: true,
          plugins: { legend: { display: false } },
          scales: {
            x: { ticks: { color: "#8B90AC", maxTicksLimit: 6 }, grid: { color: "#2B3163" } },
            y: { ticks: { color: "#8B90AC" }, grid: { color: "#2B3163" } },
          },
        },
      });
    } catch (e) {
      console.error("history fetch failed", e);
    }
  }

  async function initHeroSparkline() {
    try {
      const res = await fetch(`/api/history/${INDEX_SYMBOL}`);
      const payload = await res.json();
      const series = payload.actual.map((p) => p.price);
      const ctx = document.getElementById("hero-sparkline");
      heroSparkline = new Chart(ctx, {
        type: "line",
        data: { labels: series.map((_, i) => i), datasets: [{ data: series, borderColor: "#E8A23D", backgroundColor: "rgba(232,162,61,0.08)", fill: true, tension: 0.3, pointRadius: 0 }] },
        options: { responsive: true, plugins: { legend: { display: false } }, scales: { x: { display: false }, y: { display: false } } },
      });
    } catch (e) {
      console.error("sparkline load failed", e);
    }
  }

  // ---------- Tabs ----------
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      $(`tab-${btn.dataset.tab}`).classList.add("active");
      if (btn.dataset.tab === "all-stocks") loadMarketPage(marketPage);
    });
  });

  // ---------- All Stocks (paginated market browser) ----------
  let marketPage = 1;
  const PAGE_SIZE = 25;

  $("pager-prev").addEventListener("click", () => { if (marketPage > 1) loadMarketPage(marketPage - 1); });
  $("pager-next").addEventListener("click", () => loadMarketPage(marketPage + 1));

  async function loadMarketPage(page) {
    const tbody = $("market-table-body");
    tbody.innerHTML = `<tr><td colspan="6" class="table-empty">Loading…</td></tr>`;
    try {
      const res = await fetch(`/api/market?page=${page}&page_size=${PAGE_SIZE}`);
      const payload = await res.json();
      marketPage = payload.page;
      const entries = Object.entries(payload.data || {});

      if (entries.length === 0) {
        tbody.innerHTML = `<tr><td colspan="6" class="table-empty">No symbols known yet — leave the app running a moment for the directory to populate, or run "python train.py --all".</td></tr>`;
      } else {
        tbody.innerHTML = entries.map(([sym, entry]) => {
          if (entry.name) symbolNames[sym] = entry.name;
          const pct = pctDelta(entry.actual, entry.predicted);
          const cls = deltaClass(pct);
          const already = watchlist.includes(sym) || sym === INDEX_SYMBOL;
          return `<tr data-symbol="${sym}">
            <td class="mt-sym">${sym}</td>
            <td class="mt-name">${entry.name || ""}</td>
            <td class="mt-price">${entry.found ? fmt(entry.actual) : "—"}</td>
            <td class="${cls}">${entry.found && pct !== null ? arrow(pct) + " " + fmt(entry.predicted) : "—"}</td>
            <td class="mt-model">${entry.model_type || ""}</td>
            <td class="mt-action">${already ? "✓" : '<button class="mt-add">+ add</button>'}</td>
          </tr>`;
        }).join("");

        tbody.querySelectorAll("tr").forEach((tr) => {
          const sym = tr.dataset.symbol;
          tr.querySelector(".mt-sym, .mt-name").addEventListener("click", () => selectSymbol(sym));
          const addBtn = tr.querySelector(".mt-add");
          if (addBtn) addBtn.addEventListener("click", (e) => { e.stopPropagation(); addToWatchlist(sym); loadMarketPage(marketPage); });
        });
      }

      $("pager-info").textContent = `Page ${payload.page} of ${payload.total_pages} (${payload.total} symbols)`;
      $("pager-prev").disabled = payload.page <= 1;
      $("pager-next").disabled = payload.page >= payload.total_pages;
    } catch (e) {
      console.error("market page fetch failed", e);
      tbody.innerHTML = `<tr><td colspan="6" class="table-empty">Failed to load.</td></tr>`;
    }
  }

  // ---------- Boot ----------
  refreshStatus();
  refreshQuotes();
  refreshMarketOutlook();
  initHeroSparkline();
  setInterval(refreshStatus, STATUS_POLL_MS);
  setInterval(refreshQuotes, QUOTES_POLL_MS);
  setInterval(refreshMarketOutlook, 60000);
})();
