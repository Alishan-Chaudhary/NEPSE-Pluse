(() => {
  const body = document.body;
  const INDEX_SYMBOL = body.dataset.indexSymbol || "NEPSE_INDEX";
  const DEFAULT_WATCHLIST = (body.dataset.defaultWatchlist || "NABIL,EBL,HIDCL").split(",").filter(Boolean);
  const WATCHLIST_KEY = "nepse_pulse_watchlist_v2";

  const QUOTES_POLL_MS = 15000;
  const STATUS_POLL_MS = 20000;

  let activeSymbol = "NABIL";
  let detailChart = null;
  let heroSparkline = null;
  let lastPrices = {};
<<<<<<< HEAD
  let symbolMeta = {}; // symbol -> {name, sector}
=======
  let symbolNames = {}; // symbol -> display name, filled in from search results
>>>>>>> parent of 4839bd4 (Add prediction performance metrics)

  const $ = (id) => document.getElementById(id);

  // ---------- Watchlist ----------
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
    refreshQuotes();
  }

  function fmt(n) {
    if (n === null || n === undefined || isNaN(n)) return "—";
    return Number(n).toLocaleString(undefined, { maximumFractionDigits: 2, minimumFractionDigits: 2 });
  }

  function fmtInt(n) {
    if (n === null || n === undefined || isNaN(n)) return "—";
    return Number(n).toLocaleString();
  }

  function fmtCurrency(n) {
    if (!n) return "—";
    if (n >= 1e9) return (n / 1e9).toFixed(2) + " Arba";
    if (n >= 1e7) return (n / 1e7).toFixed(2) + " Crore";
    if (n >= 1e5) return (n / 1e5).toFixed(2) + " Lakh";
    return fmt(n);
  }

  function deltaClass(pct) {
    if (pct === null || pct === undefined || isNaN(pct)) return "flat";
    if (pct > 0.01) return "up";
    if (pct < -0.01) return "down";
    return "flat";
  }

  function arrow(pct) {
    if (pct === null || pct === undefined || isNaN(pct)) return "→";
    if (pct > 0.01) return "▲";
    if (pct < -0.01) return "▼";
    return "→";
  }

  // ---------- Clock ----------
  function tickClock() {
    const nepalNow = new Date().toLocaleTimeString("en-US", { timeZone: "Asia/Kathmandu", hour12: false });
    const el = $("clock");
    if (el) el.textContent = nepalNow + " NPT";
  }
  setInterval(tickClock, 1000);
  tickClock();

  // ---------- Status ----------
  async function refreshStatus() {
    try {
      const res = await fetch("/api/status");
      const data = await res.json();
      const badge = $("market-badge");
      const text = $("market-badge-text");
      if (data.is_market_open) {
        badge.className = "badge open";
        text.textContent = "Market open";
      } else {
        badge.className = "badge closed";
        text.textContent = data.is_trading_day ? "Market closed (11:00 - 15:00)" : "Market closed (Holiday / Weekend)";
      }
    } catch (e) {
      console.error("status fetch failed", e);
    }
  }

  // ---------- Symbol search ----------
  let searchDebounce = null;
  const searchInput = $("symbol-search");
  const searchResultsEl = $("search-results");

  if (searchInput) {
    searchInput.addEventListener("input", () => {
      clearTimeout(searchDebounce);
      const q = searchInput.value.trim();
      searchDebounce = setTimeout(() => runSearch(q), 150);
    });
  }

  document.addEventListener("click", (e) => {
    if (!e.target.closest(".search-bar")) searchResultsEl.style.display = "none";
  });

  async function runSearch(q) {
    if (!q) {
      searchResultsEl.style.display = "none";
      return;
    }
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
      searchResultsEl.innerHTML = `<div class="search-empty">No matching listed security found. Check symbol or company name.</div>`;
      searchResultsEl.style.display = "block";
      return;
    }
    searchResultsEl.innerHTML = results.map((r) => {
      symbolMeta[r.symbol] = { name: r.name || r.symbol, sector: r.sector || "Stock" };
      const already = watchlist.includes(r.symbol) || r.symbol === INDEX_SYMBOL;
      return `<div class="search-result" data-symbol="${r.symbol}">
        <div class="sr-main">
          <span class="sr-symbol">${r.symbol}</span>
          <span class="sr-name">${r.name || ""}</span>
          <span class="sr-sector">${r.sector || "Stock"}</span>
        </div>
        <span class="sr-action">${already ? "✓ Tracking" : "+ Add"}</span>
      </div>`;
    }).join("");
    searchResultsEl.style.display = "block";
    searchResultsEl.querySelectorAll(".search-result").forEach((el) => {
      el.addEventListener("click", () => {
        const sym = el.dataset.symbol;
        selectSymbol(sym);
        addToWatchlist(sym);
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
      const pct = entry.pct_change ?? 0;
      const cls = deltaClass(pct);
      const label = sym === INDEX_SYMBOL ? "NEPSE" : sym;
      return `<span class="item ${cls}">${label} Rs ${fmt(entry.actual)} ${arrow(pct)} ${Math.abs(pct).toFixed(2)}%</span>`;
    }).join("");
    $("ticker-track").innerHTML = parts + parts;
  }

  // ---------- Hero & Overall Outlook ----------
  async function refreshMarketOutlook() {
    try {
      const res = await fetch("/api/market-outlook");
      const payload = await res.json();
      if (!payload.available) return;

      const stats = payload.market_stats || {};
      const forecast = payload.next_week_forecast || {};
      const indexQ = payload.index_quote || {};

      // Hero index card
      $("hero-price").textContent = fmt(stats.current_index);
      const deltaCls = deltaClass(stats.percent_change);
      $("hero-delta").className = `delta ${deltaCls}`;
      $("hero-delta").textContent = `${arrow(stats.percent_change)} ${stats.point_change >= 0 ? "+" : ""}${fmt(stats.point_change)} (${stats.percent_change >= 0 ? "+" : ""}${fmt(stats.percent_change)}%)`;

      $("hero-turnover").textContent = `Rs ${fmtCurrency(stats.turnover)}`;
      $("hero-breadth").textContent = `🟢 ${stats.gainers || 0}  🔴 ${stats.losers || 0}  ⚪ ${stats.unchanged || 0}`;
      $("hero-range").textContent = `${fmt(indexQ.low || stats.current_index)} - ${fmt(indexQ.high || stats.current_index)}`;

      // Next Trading Week Outlook Card
      const sentBadge = $("outlook-sentiment-badge");
      sentBadge.textContent = forecast.sentiment || "Neutral";
      sentBadge.className = `outlook-badge ${(forecast.week_trend || "").toLowerCase()}`;
      $("outlook-narrative").textContent = forecast.summary || "Weekly market analysis generated from technical indicator ensembles.";

      const projMove = forecast.projected_change_pct || 0;
      $("outlook-projected-pct").textContent = `${projMove >= 0 ? "+" : ""}${fmt(projMove)}% (${forecast.week_trend || "Neutral"})`;
      $("outlook-projected-target").textContent = `Rs ${fmt(forecast.projected_close)}`;

      const tRange = forecast.target_range || {};
      $("outlook-target-range").textContent = `Support: ${fmt(tRange.support)} | Resist: ${fmt(tRange.resistance)}`;
      $("outlook-traded-count").textContent = `${stats.traded_companies || 344} Traded / ${stats.listed_companies || 435} Listed`;

    } catch (e) {
      console.error("market outlook fetch failed", e);
    }
  }

  // ---------- Active Selection & 3 Prediction Sections ----------
  function selectSymbol(sym) {
    activeSymbol = sym;
    document.querySelectorAll(".stock-card").forEach((c) => c.classList.toggle("active", c.dataset.symbol === sym));
    loadActiveSymbolQuote(sym);
    loadDetailHistory(sym);
  }

  async function loadActiveSymbolQuote(sym) {
    try {
      const res = await fetch(`/api/quote/${encodeURIComponent(sym)}`);
      const q = await res.json();
      if (!q.found) return;

      symbolMeta[sym] = { name: q.name || sym, sector: q.sector || "Stock" };

      // Header Focus
      $("active-symbol-sector").textContent = q.sector || "Stock";
      $("active-symbol-title").textContent = `${q.symbol} — ${q.name || q.symbol}`;
      $("active-symbol-price").textContent = `Rs ${fmt(q.actual)}`;

      const pct = q.pct_change || 0;
      const cls = deltaClass(pct);
      $("active-symbol-delta").className = `sel-delta ${cls}`;
      $("active-symbol-delta").textContent = `${arrow(pct)} ${q.diff >= 0 ? "+" : ""}${fmt(q.diff)} (${pct >= 0 ? "+" : ""}${fmt(pct)}%) ${q.is_live ? "• Live" : "• Official Close"}`;

      const preds = q.predictions || {};
      const liveP = preds.live || {};
      const dailyP = preds.daily || {};
      const weekP = preds.week || {};

      // 1. Live Prediction Section
      $("live-pred-price").textContent = `Rs ${fmt(liveP.predicted_price || q.actual)}`;
      const liveSignal = $("live-signal-badge");
      liveSignal.textContent = liveP.signal || "Neutral";
      liveSignal.className = `p-badge ${(liveP.signal || "neutral").toLowerCase().replace(" ", "-")}`;

      const move = liveP.target_change_pct || 0;
      $("live-pred-move").textContent = `${move >= 0 ? "+" : ""}${fmt(move)}%`;
      $("live-pred-conf").textContent = `${liveP.confidence || 75}%`;
      $("live-pred-rsi").textContent = `${liveP.rsi || 50} (${liveP.rsi > 70 ? "Overbought" : (liveP.rsi < 30 ? "Oversold" : "Neutral")})`;

      // 2. Daily Prediction Section
      $("daily-pred-open").textContent = `Rs ${fmt(dailyP.next_open || q.actual)}`;
      $("daily-pred-close").textContent = `Rs ${fmt(dailyP.next_close || q.actual)}`;
      const dailyTrend = $("daily-trend-badge");
      dailyTrend.textContent = dailyP.trend || "Sideways";
      dailyTrend.className = `p-badge ${(dailyP.trend || "neutral").toLowerCase()}`;

      $("daily-pred-low").textContent = `Rs ${fmt(dailyP.expected_low || q.actual * 0.98)}`;
      $("daily-pred-high").textContent = `Rs ${fmt(dailyP.expected_high || q.actual * 1.02)}`;

      // 3. Next Trading Week Prediction Section
      const weekTrend = $("weekly-trend-badge");
      weekTrend.textContent = weekP.week_trend || "Neutral";
      weekTrend.className = `p-badge ${(weekP.week_trend || "neutral").toLowerCase()}`;

      const daysList = $("weekly-days-list");
      const days = weekP.days || [];
      if (days.length) {
        daysList.innerHTML = days.map((d) => `
          <div class="day-row">
            <span class="d-name">${d.day} (${d.date.slice(5)})</span>
            <span class="d-price">Rs ${fmt(d.predicted_close)}</span>
          </div>
        `).join("");
      } else {
        daysList.innerHTML = `<div class="day-row"><span class="d-name">Estimating next 5 sessions…</span></div>`;
      }

      const wMove = weekP.total_change_pct || 0;
      $("weekly-total-move").textContent = `${wMove >= 0 ? "+" : ""}${fmt(wMove)}%`;

    } catch (e) {
      console.error("active symbol quote fetch failed", e);
    }
  }

  // ---------- Stock Grid (Watchlist) ----------
  function renderGrid(data) {
    const grid = $("stock-grid");
    grid.innerHTML = "";
    if (watchlist.length === 0) {
      grid.innerHTML = `<div class="empty-watchlist">No stocks in your watchlist yet. Search any listed stock above to track it!</div>`;
      return;
    }
    watchlist.forEach((sym) => {
      const entry = data[sym];
      const card = document.createElement("div");
      card.className = "stock-card" + (sym === activeSymbol ? " active" : "");
      card.dataset.symbol = sym;

      if (!entry || !entry.found) {
        card.innerHTML = `
          <button class="remove-btn" title="Remove">×</button>
          <div class="sym">${sym}</div>
          <div class="price-label">Current price</div>
          <div class="price">—</div>
          <div class="card-preds"><span>Syncing exchange data…</span></div>
        `;
      } else {
        const pct = entry.pct_change || 0;
        const cls = deltaClass(pct);
        const preds = entry.predictions || {};
        const liveT = preds.live?.predicted_price;
        const nextC = preds.daily?.next_close;

        card.innerHTML = `
          <button class="remove-btn" title="Remove">×</button>
          <div class="sym">${sym}<span class="name">${entry.name || sym}</span></div>
          <div class="price-label">Current Price (LTP)</div>
          <div class="price">Rs ${fmt(entry.actual)}</div>
          <div class="delta ${cls}">${arrow(pct)} ${pct >= 0 ? "+" : ""}${fmt(pct)}%</div>
          <div class="card-preds">
            <span>Live Target: <strong>Rs ${fmt(liveT)}</strong></span>
            <span>Next Close: <strong>Rs ${fmt(nextC)}</strong></span>
          </div>
        `;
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

  // ---------- Quotes Polling ----------
  async function refreshQuotes() {
    const syms = [INDEX_SYMBOL, ...watchlist, ...(activeSymbol ? [activeSymbol] : [])];
    const unique = [...new Set(syms)];
    try {
      const res = await fetch(`/api/quotes?symbols=${encodeURIComponent(unique.join(","))}`);
      const payload = await res.json();
      const data = payload.data || {};

      renderTicker(data);
      renderGrid(data);

      unique.forEach((sym) => {
        if (data[sym] && data[sym].found) lastPrices[sym] = data[sym].actual;
      });

<<<<<<< HEAD
      if (activeSymbol && data[activeSymbol]) {
        loadActiveSymbolQuote(activeSymbol);
=======
      if (activeSymbol) {
        $("detail-title").textContent = symbolNames[activeSymbol] ? `${activeSymbol} — ${symbolNames[activeSymbol]}` : activeSymbol;
        loadDetail(activeSymbol);
>>>>>>> parent of 4839bd4 (Add prediction performance metrics)
      }
    } catch (e) {
      console.error("quotes fetch failed", e);
    }
  }

<<<<<<< HEAD
  // ---------- Detail Chart ----------
  async function loadDetailHistory(sym) {
    try {
      const res = await fetch(`/api/history/${encodeURIComponent(sym)}`);
      const payload = await res.json();
      const labels = payload.actual.map((p) => new Date(p.ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }));
=======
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
>>>>>>> parent of 4839bd4 (Add prediction performance metrics)
      const actualSeries = payload.actual.map((p) => p.price);
      const predSeries = payload.predictions.map((p) => p.predicted_price);
      const padded = new Array(Math.max(actualSeries.length - predSeries.length, 0)).fill(null).concat(predSeries);

      $("chart-title").textContent = `${sym} — Historical Price & AI Prediction Trajectory`;

      if (detailChart) detailChart.destroy();
      const ctx = document.getElementById("detail-chart");
      detailChart = new Chart(ctx, {
        type: "line",
        data: {
          labels: labels.length ? labels : ["No data"],
          datasets: [
            {
              label: "Actual Price",
              data: actualSeries,
              borderColor: "#F5A623",
              backgroundColor: "rgba(245, 166, 35, 0.08)",
              tension: 0.25,
              pointRadius: 1,
              fill: true,
            },
            {
              label: "AI Prediction",
              data: padded,
              borderColor: "#00D084",
              backgroundColor: "transparent",
              borderDash: [4, 4],
              tension: 0.25,
              pointRadius: 1,
            },
          ],
        },
        options: {
          responsive: true,
          plugins: { legend: { display: false } },
          scales: {
            x: { ticks: { color: "#929BBF", maxTicksLimit: 8 }, grid: { color: "#222B57" } },
            y: { ticks: { color: "#929BBF" }, grid: { color: "#222B57" } },
          },
        },
      });
    } catch (e) {
      console.error("history fetch failed", e);
    }
  }

  async function initHeroSparkline() {
    try {
      const res = await fetch(`/api/history/${encodeURIComponent(INDEX_SYMBOL)}`);
      const payload = await res.json();
      const series = payload.actual.map((p) => p.price);
      const ctx = document.getElementById("hero-sparkline");
      heroSparkline = new Chart(ctx, {
        type: "line",
        data: {
          labels: series.map((_, i) => i),
          datasets: [{
            data: series,
            borderColor: "#00D084",
            backgroundColor: "rgba(0, 208, 132, 0.12)",
            fill: true,
            tension: 0.3,
            pointRadius: 0,
          }],
        },
        options: {
          responsive: true,
          plugins: { legend: { display: false } },
          scales: { x: { display: false }, y: { display: false } },
        },
      });
    } catch (e) {
      console.error("hero sparkline load failed", e);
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

  // ---------- All Stocks Catalog ----------
  let marketPage = 1;
  const PAGE_SIZE = 25;
  let selectedSector = "All";
  let tableFilterQuery = "";
  let tableFilterDebounce = null;

  async function loadSectors() {
    try {
      const res = await fetch("/api/sectors");
      const data = await res.json();
      const select = $("sector-filter");
      if (select && data.sectors) {
        select.innerHTML = data.sectors.map((s) => `<option value="${s}">${s}</option>`).join("");
      }
    } catch (e) {
      console.error("sectors fetch failed", e);
    }
  }

  const sectorFilter = $("sector-filter");
  if (sectorFilter) {
    sectorFilter.addEventListener("change", () => {
      selectedSector = sectorFilter.value;
      marketPage = 1;
      loadMarketPage(1);
    });
  }

  const tableFilterInput = $("table-filter-input");
  if (tableFilterInput) {
    tableFilterInput.addEventListener("input", () => {
      clearTimeout(tableFilterDebounce);
      tableFilterDebounce = setTimeout(() => {
        tableFilterQuery = tableFilterInput.value.trim();
        marketPage = 1;
        loadMarketPage(1);
      }, 200);
    });
  }

  $("pager-prev").addEventListener("click", () => { if (marketPage > 1) loadMarketPage(marketPage - 1); });
  $("pager-next").addEventListener("click", () => loadMarketPage(marketPage + 1));

  async function loadMarketPage(page) {
    const tbody = $("market-table-body");
    tbody.innerHTML = `<tr><td colspan="9" class="table-empty">Loading page ${page}…</td></tr>`;
    try {
      const sectorParam = selectedSector === "All" ? "" : selectedSector;
      const res = await fetch(`/api/market?page=${page}&page_size=${PAGE_SIZE}&sector=${encodeURIComponent(sectorParam)}&q=${encodeURIComponent(tableFilterQuery)}`);
      const payload = await res.json();
      marketPage = payload.page;
      const entries = Object.entries(payload.data || {});

      $("all-count-badge").textContent = `${payload.total} Stocks`;

      if (entries.length === 0) {
        tbody.innerHTML = `<tr><td colspan="9" class="table-empty">No securities found matching criteria.</td></tr>`;
      } else {
        tbody.innerHTML = entries.map(([sym, entry]) => {
          symbolMeta[sym] = { name: entry.name || sym, sector: entry.sector || "Stock" };
          const pct = entry.pct_change || 0;
          const cls = deltaClass(pct);
          const already = watchlist.includes(sym) || sym === INDEX_SYMBOL;
          const preds = entry.predictions || {};
          const liveT = preds.live?.predicted_price;
          const nextC = preds.daily?.next_close;
          const weekT = preds.week?.week_trend || "—";

          return `<tr data-symbol="${sym}">
            <td class="mt-sym">${sym}</td>
            <td class="mt-name">${entry.name || sym}</td>
            <td class="mt-sector">${entry.sector || "Stock"}</td>
            <td class="mt-price">${entry.found ? `Rs ${fmt(entry.actual)}` : "—"}</td>
            <td class="${cls}">${entry.found ? `${arrow(pct)} ${pct >= 0 ? "+" : ""}${fmt(pct)}%` : "—"}</td>
            <td>${entry.found && liveT ? `Rs ${fmt(liveT)}` : "—"}</td>
            <td>${entry.found && nextC ? `Rs ${fmt(nextC)}` : "—"}</td>
            <td><span class="p-badge ${(weekT || "").toLowerCase()}">${weekT}</span></td>
            <td>${already ? '<span style="color:var(--jade);font-weight:600;">✓ Tracked</span>' : '<button class="mt-add">+ Track</button>'}</td>
          </tr>`;
        }).join("");

        tbody.querySelectorAll("tr").forEach((tr) => {
          const sym = tr.dataset.symbol;
          tr.addEventListener("click", () => selectSymbol(sym));
          const addBtn = tr.querySelector(".mt-add");
          if (addBtn) {
            addBtn.addEventListener("click", (e) => {
              e.stopPropagation();
              addToWatchlist(sym);
              loadMarketPage(marketPage);
            });
          }
        });
      }

      $("pager-info").textContent = `Page ${payload.page} of ${payload.total_pages} (${payload.total} total securities)`;
      $("pager-prev").disabled = payload.page <= 1;
      $("pager-next").disabled = payload.page >= payload.total_pages;
    } catch (e) {
      console.error("market page fetch failed", e);
      tbody.innerHTML = `<tr><td colspan="9" class="table-empty">Failed to load market directory.</td></tr>`;
    }
  }

  // ---------- Initialization ----------
  refreshStatus();
  refreshMarketOutlook();
  selectSymbol(activeSymbol);
  refreshQuotes();
  initHeroSparkline();
  loadSectors();

  setInterval(refreshStatus, STATUS_POLL_MS);
  setInterval(refreshQuotes, QUOTES_POLL_MS);
  setInterval(refreshMarketOutlook, 45000);
})();
