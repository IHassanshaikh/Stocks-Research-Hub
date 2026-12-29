// Dashboard, stock directory, stock page, news, learn and system status.
import { act, api, card, col, el, errorNote, fetchedAt, filled, head, lineChart, metric, niceDate, num, scoreBar, signed, state, stockLink, syncLive, table, toast, verdictBadge, watchButton, wide } from "./core.js";

const newsItem = (n, withName = true) => el("li", {},
  n.url ? el("a", { className: "news-link", href: n.url, target: "_blank", rel: "noopener noreferrer" }, n.headline) : n.headline,
  el("div", { className: "small row" },
    withName && (n.symbol ? el("a", { href: "#/stock/" + n.symbol }, n.symbol) : `${n.sector} sector`), `${niceDate(n.published_at)} · ${n.source}`,
    n.sentiment && el("span", { className: n.sentiment === "positive" ? "up" : n.sentiment === "negative" ? "down" : "" }, `${n.sentiment[0].toUpperCase()}${n.sentiment.slice(1)}${n.reason && ": " + n.reason} (${n.tagged_by === "ai" ? "AI" : "keywords"})`)));

export async function signalsPage() {
  const d = await api("/signals");
  let filter = "all";
  const sector = el("select", { "aria-label": "Sector", onchange: () => draw() }, el("option", { value: "" }, "All sectors"), state.meta.sectors.map((s) => el("option", {}, s)));
  const find = el("input", { placeholder: "Filter symbol or name", "aria-label": "Filter", oninput: () => draw() });
  const filters = [["all", "All"], ["buy", "Buy / Strong Buy"], ["hold", "Hold"], ["sell", "Sell / Strong Sell"]];
  const buttons = filters.map(([k, label]) => el("button", { type: "button", onclick: () => { filter = k; draw(); } }, label));
  const out = el("section", { className: "card" });

  const draw = () => {
    buttons.forEach((b, i) => b.setAttribute("aria-pressed", filters[i][0] === filter));
    const q = find.value.trim().toLowerCase();
    const hits = d.signals.filter((s) => {
      if (sector.value && s.sector !== sector.value) return false;
      if (q && !(s.name + " " + s.symbol).toLowerCase().includes(q)) return false;
      if (filter === "buy") return s.verdict === "Strong Buy" || s.verdict === "Buy";
      if (filter === "sell") return s.verdict === "Strong Sell" || s.verdict === "Sell";
      if (filter === "hold") return s.verdict === "Hold";
      return true;
    });
    const cols = [
      col.name,
      { label: "Verdict", get: (r) => r.score, show: (r) => verdictBadge(r.verdict) },
      { label: "Score", get: (r) => r.score, show: (r) => scoreBar(r.score), num: true },
      { label: "Conf.", get: (r) => r.confidence, show: (r) => r.confidence + "%", num: true },
      { label: "Trend", get: (r) => r.trend },
      col.close,
      { label: "1M ROI", get: (r) => r.roi["1m"], show: (r) => signed(r.roi["1m"]), num: true },
      { label: "1Y ROI", get: (r) => r.roi["1y"], show: (r) => signed(r.roi["1y"]), num: true },
      { label: "Target / Stop", get: (r) => r.levels.upside_pct, show: (r) => el("span", { className: "small" }, `T: ${num(r.levels.target_1)} · S: ${num(r.levels.stop_loss)}`), num: true },
      { label: "Primary reasoning", get: (r) => r.top_reason, show: (r) => el("span", { className: "small" }, r.top_reason) },
    ];
    out.replaceChildren(
      el("h2", {}, `${hits.length} of ${d.total} stocks`),
      hits.length ? table(cols, hits, { sort: 2, down: true }) : el("p", {}, "No stocks match this filter.")
    );
  };
  draw();

  return [
    head("Buy / Sell Signals", `Composite algorithmic scoring (Trend + Momentum + Valuation + Volume/Risk + News) as of ${niceDate(d.as_of)}. Source: ${d.source}. These are results of fixed rules on past prices, not advice.`,
      el("button", { type: "button", className: "primary", onclick: () => syncLive(() => { location.hash = "#/signals"; location.reload(); }) }, "Sync live data")),
    el("div", { className: "kpis" },
      el("div", { className: "kpi" }, el("div", { className: "label" }, "Strong Buy"), el("div", { className: "val up" }, String(d.summary["Strong Buy"] || 0))),
      el("div", { className: "kpi" }, el("div", { className: "label" }, "Buy"), el("div", { className: "val up" }, String(d.summary["Buy"] || 0))),
      el("div", { className: "kpi" }, el("div", { className: "label" }, "Hold"), el("div", { className: "val" }, String(d.summary["Hold"] || 0))),
      el("div", { className: "kpi" }, el("div", { className: "label" }, "Sell"), el("div", { className: "val down" }, String(d.summary["Sell"] || 0))),
      el("div", { className: "kpi" }, el("div", { className: "label" }, "Strong Sell"), el("div", { className: "val down" }, String(d.summary["Strong Sell"] || 0))),
    ),
    el("div", { className: "row", style: "margin-bottom:12px" }, buttons, find, sector),
    out,
    el("p", { className: "small" }, "Confidence shows how far the five parts of the score agree. It is not the chance of being right. Target and stop levels assume you own the share."),
  ];
}

export async function dashboard() {
  const [d, sig, watch] = await Promise.all([api("/overview"), api("/signals"), state.user ? api("/watchlist") : null]);
  const movers = (rows) => table([{ ...col.name }, col.close, col.pct("return_1d", "1 day")], rows, { sort: 2, down: rows[0]?.return_1d > 0 });
  const sectors = d.sectors.filter((s) => s.return_1m != null);
  const most = Math.max(...sectors.map((s) => Math.abs(s.return_1m)), 1);
  const topBuys = sig.signals.slice(0, 5);
  const topSells = [...sig.signals].sort((a, b) => a.score - b.score).slice(0, 5);
  const sigCols = [col.name, { label: "Signal", get: (r) => r.score, show: (r) => verdictBadge(r.verdict) }, { label: "Score", get: (r) => r.score, show: (r) => scoreBar(r.score), num: true }, { label: "1M ROI", get: (r) => r.roi["1m"], show: (r) => signed(r.roi["1m"]), num: true }];
  return [
    head("Market dashboard", d.mode === "live" ? `PSX prices at the close on ${niceDate(d.as_of)}, last fetched ${fetchedAt()}. Source: Yahoo Finance, delayed.` : `Simulated data about fictional companies, as of ${niceDate(d.as_of)}.`),
    el("div", { className: "cols" },
      wide(8, lineChart("Market index (tracked stocks, equal weight)", d.history, [["level", "Index", "--s1"]], { height: 240 })),
      el("div", { className: "w4 stack" },
        card("Index", el("div", { className: "big" }, num(d.level)), el("p", { style: "margin:0" }, signed(d.change), " on the day")),
        card("Market breadth", el("p", {}, el("strong", { className: "up" }, `${d.rising} rising`), " · ", el("strong", { className: "down" }, `${d.falling} falling`), ` · ${d.unchanged} unchanged${d.not_traded ? ` · ${d.not_traded} not traded` : ""}`),
          el("p", { style: "margin:0" }, `${d.above_200} of ${d.with_200} are above their 200-day average.`)),
        card("Start here", el("div", { className: "row" }, el("a", { className: "button", href: "#/signals" }, "Buy/Sell signals"), el("a", { className: "button", href: "#/screener" }, "Screen stocks"), el("a", { className: "button", href: "#/assistant" }, "Ask assistant"))))),
    el("div", { className: "cols" },
      wide(6, card("Top Buy / Bullish signals", table(sigCols, topBuys, { sort: 2, down: true }), el("p", { style: "margin:8px 0 0" }, el("a", { href: "#/signals" }, "View all signals")))),
      wide(6, card("Top Sell / Caution signals", table(sigCols, topSells, { sort: 2, down: false }), el("p", { style: "margin:8px 0 0" }, el("a", { href: "#/signals" }, "View all signals"))))),
    el("div", { className: "cols" }, wide(6, card("Biggest gains on the day", movers(d.gainers))), wide(6, card("Biggest falls on the day", movers(d.losers)))),
    el("div", { className: "cols" },
      wide(5, card("Sectors, average 1-month return", el("div", { className: "bars" }, sectors.map((s) => [el("a", { href: "#/stocks/" + s.sector }, s.sector),
        el("div", { className: "bar" }, el("i", { className: s.return_1m > 0 ? "pos" : "neg", style: `width:${(Math.abs(s.return_1m) / most) * 50}%` })), el("div", { className: "num" }, signed(s.return_1m))])))),
      wide(7, card("Latest headlines", el("ul", { className: "news" }, d.news.map((n) => newsItem(n))), el("a", { href: "#/news" }, "All news")))),
    card("Your watchlist", watch?.length ? table([col.name, col.close, col.pct("return_1d", "1 day"), col.pct("return_1m", "1 month")], watch)
      : el("p", { style: "margin:0" }, state.user ? "Nothing here yet. Press Watch on any stock page." : el("a", { href: "#/account" }, "Log in to follow stocks here."))),
  ];
}

export async function stocksPage(sectorName) {
  const rows = await api("/stocks");
  const find = el("input", { placeholder: "Name or symbol", "aria-label": "Filter by name or symbol", oninput: () => draw() });
  const sector = el("select", { "aria-label": "Sector", onchange: () => draw() }, el("option", { value: "" }, "All sectors"), state.meta.sectors.map((s) => el("option", {}, s)));
  sector.value = state.meta.sectors.includes(sectorName) ? sectorName : "";
  const out = el("section", { className: "card" });
  const draw = () => {
    const q = find.value.trim().toLowerCase();
    const hits = rows.filter((r) => (!sector.value || r.sector === sector.value) && (r.name + " " + r.symbol).toLowerCase().includes(q));
    out.replaceChildren(el("h2", {}, `${hits.length} of ${rows.length} stocks`), hits.length ? table([col.name, col.sector, col.close, col.recent, col.pct("return_1d", "1 day"), col.pct("return_1m", "1 month"), col.pct("return_1y", "1 year"),
      col.plain("rsi_14", "RSI (14)"), col.plain("pe", "P/E"), col.plain("dividend_yield", "Dividend", "%")], hits) : el("p", {}, "No stock matches. Try part of the name, or another sector."));
  };
  draw();
  return [head("All stocks", "Every company in the system. Select a column heading to sort."), el("div", { className: "row", style: "margin-bottom:12px" }, find, sector), out];
}

export async function stockPage(symbol, live) {
  const [s, a] = await Promise.all([api("/stocks/" + encodeURIComponent(symbol)), api("/stocks/" + encodeURIComponent(symbol) + "/analysis")]);
  const summary = card("Summary", el("p", { className: "muted" }, "Writing the summary…"));
  summary.setAttribute("aria-live", "polite");
  api(`/stocks/${s.symbol}/summary`).then((d) => live() && summary.replaceChildren(...summaryView(d).flat(2).filter(Boolean)), (e) => summary.replaceChildren(el("h2", {}, "Summary"), errorNote(e)));
  const rsi = s.history.filter((h) => h.rsi_14 != null);
  const algoCard = card("Algorithmic analysis & signal",
    el("div", { className: "row between", style: "margin-bottom:10px" },
      el("div", { className: "row" }, verdictBadge(a.verdict), el("strong", {}, a.trend)),
      el("div", { className: "row" }, scoreBar(a.score), el("span", { className: "small" }, `${a.confidence}% confidence`))),
    el("dl", { className: "facts", style: "margin-bottom:12px" },
      el("div", {}, el("dt", {}, "Stop-loss level"), el("dd", { className: "down" }, `Rs ${num(a.levels.stop_loss)}`, el("span", { className: "small" }, signed(a.levels.downside_pct)))),
      el("div", {}, el("dt", {}, "Target 1 (Resist)"), el("dd", { className: "up" }, `Rs ${num(a.levels.target_1)}`, el("span", { className: "small" }, signed(a.levels.upside_pct)))),
      el("div", {}, el("dt", {}, "Target 2"), el("dd", {}, `Rs ${num(a.levels.target_2)}`)),
      el("div", {}, el("dt", {}, "Risk / Reward"), el("dd", {}, `${a.levels.risk_reward}x`)),
      el("div", {}, el("dt", {}, "Sharpe Ratio"), el("dd", {}, num(a.roi.sharpe))),
      el("div", {}, el("dt", {}, "Max Drawdown (1Y)"), el("dd", { className: "down" }, num(a.roi.max_drawdown, "%"))),
      el("div", {}, el("dt", {}, "MACD Hist."), el("dd", {}, a.indicators.macd_hist != null ? (a.indicators.macd_hist > 0 ? "+" : "") + a.indicators.macd_hist.toFixed(2) : "n/a")),
      el("div", {}, el("dt", {}, "Bollinger %B"), el("dd", {}, a.indicators.bb_pct != null ? a.indicators.bb_pct + "%" : "n/a")),
    ),
    a.price_jumps.length > 0 && el("div", { className: "note" }, `The price moved ${a.price_jumps.map((j) => `${j.pct > 0 ? "+" : ""}${j.pct}% on ${niceDate(j.date)}`).join(", ")}. That is more than PSX allows in a day's trading, so it is probably a bonus or rights issue, or a fault in the source. Returns and averages across that date can mislead.`),
    el("h3", {}, "ROI Breakdown"),
    el("div", { className: "row", style: "margin-bottom:10px" },
      [["1D", a.roi["1d"]], ["1W", a.roi["1w"]], ["1M", a.roi["1m"]], ["3M", a.roi["3m"]], ["6M", a.roi["6m"]], ["1Y", a.roi["1y"]], ["Per year", a.roi.annualized]].map(([l, v]) =>
        el("span", { className: "tag" }, el("span", { className: "small" }, l + " "), signed(v)))),
    el("h3", {}, "Reasoning"),
    el("ul", { className: "reason-list" }, a.reasons.map((r) => el("li", {}, el("span", { className: "impact " + r.impact }, r.impact), el("span", {}, el("strong", {}, r.factor + ": "), r.text)))),
    el("p", { className: "small", style: "margin:10px 0 0" }, "Rule-based quantitative signal combining trend, momentum, valuation, volume/risk, and news sentiment. Confidence is how far those parts agree, not the chance of being right. Target and stop levels assume you own the share. The Sharpe ratio assumes a safe rate of 12% a year. Not licensed financial advice."));
  return [
    head(s.name, `${s.symbol} · ${s.sector} · ${s.facts.close.shown} at close, ${niceDate(s.as_of)}`, watchButton(s.symbol),
      el("a", { className: "button", href: "#/compare/" + [s.symbol, ...s.peers.slice(0, 1).map((p) => p.symbol)].join(",") }, "Compare"), el("a", { className: "button", href: "#/alerts/" + s.symbol }, "Set alert")),
    algoCard,
    lineChart("Price (Rs)", s.history, [["close", "Close", "--s1"], ["sma_50", "50-day average", "--s2"], ["sma_200", "200-day average", "--s3"]]),
    el("div", { className: "cols" }, el("div", { className: "w7 stack" }, summary, guardCard(s)),
      el("div", { className: "w5 stack" }, card("Headlines", el("ul", { className: "news" }, s.news.length ? s.news.map((n) => newsItem(n, false)) : el("li", { className: "muted" }, "No headlines yet for this stock."))),
        lineChart("RSI (14)", rsi, [["rsi_14", "RSI (14)", "--s1"]], { height: 160, ranges: false }))),
    card("Data", el("dl", { className: "facts" }, Object.values(s.facts).map((f) => el("div", {}, el("dt", {}, f.label), el("dd", {}, f.shown, el("span", { className: "small" }, niceDate(f.date)))))),
      s.missing.length > 0 && el("p", { style: "margin:14px 0 0" }, "Not available: " + s.missing.join(", "))),
    card(`Others in ${s.sector}`, table([col.name, col.close, col.pct("return_1m", "1 month"), col.pct("return_1y", "1 year"), col.plain("pe", "P/E"), col.plain("dividend_yield", "Dividend", "%")], s.peers)),
  ];
}

function summaryView(d) {
  if (d.status === "blocked") return [el("h2", {}, "Summary unavailable"), el("div", { className: "note bad" }, "The AI's text was blocked because it broke the number rules:", el("ul", {}, d.problems.map((p) => el("li", {}, p)))), el("p", {}, "The stock's data is still shown on this page.")];
  const group = (title, items) => items.length > 0 && [el("h3", {}, title), el("ul", { className: "points" }, items.map((parts) => el("li", {}, filled(parts))))];
  return [el("h2", {}, d.source === "ai" ? "AI-generated summary" : "Template summary (no AI)"), el("p", {}, filled(d.overview)),
    group("Positives", d.positives), group("Negatives", d.negatives), group("Risks", d.risks),
    d.missing.length > 0 && [el("h3", {}, "Missing data"), el("p", {}, d.missing.join(", "))],
    el("p", { className: "small", style: "margin:14px 0 0" }, (d.source === "ai" ? `Written by ${d.model}. ` : `${d.note}, so fixed sentences are shown instead. `) + `Highlighted values were filled in from the database, as of ${niceDate(d.as_of)}. Not financial advice.`)];
}

function guardCard(stock) {
  const text = el("textarea", { rows: 2, maxLength: 300, "aria-label": "Text to check", value: "Profit jumped 45% and momentum is strong ({{rsi_14}})." });
  const output = el("div", { "aria-live": "polite" });
  const check = async (event) => {
    event?.preventDefault();
    if (!text.value.trim()) return text.focus();
    try {
      const d = await api(`/stocks/${stock.symbol}/guard`, "POST", { text: text.value });
      output.replaceChildren(d.allowed ? el("div", { className: "note ok" }, el("strong", {}, "Allowed. "), filled(d.parts)) : el("div", { className: "note bad" }, el("strong", {}, "Blocked."), el("ul", {}, d.problems.map((p) => el("li", {}, p)))));
    } catch (error) { output.replaceChildren(errorNote(error)); }
  };
  const example = (label, value) => el("button", { type: "button", onclick: () => { text.value = value; check(); } }, label);
  return el("form", { className: "card", onsubmit: check }, el("h2", {}, "Try to get a made-up number past the guard"),
    el("p", { className: "muted" }, "Every AI text goes through this check. The AI can only point to a stored value, such as {{rsi_14}}."), text,
    el("div", { className: "row", style: "margin-top:8px" }, el("button", { className: "primary" }, "Check text"), example("Honest example", "Recent gains and losses are compared by the RSI ({{rsi_14}})."), example("Sneaky example", "Profit nearly doubled, so you should buy.")), output);
}

export async function newsPage() {
  let items = await api("/news");
  const sector = el("select", { "aria-label": "Sector", onchange: () => draw() }, el("option", { value: "" }, "All sectors"), state.meta.sectors.map((s) => el("option", {}, s)));
  const mood = el("select", { "aria-label": "Sentiment", onchange: () => draw() }, [["", "Any sentiment"], ["positive", "Positive"], ["neutral", "Neutral"], ["negative", "Negative"], ["none", "Not tagged"]].map(([value, label]) => el("option", { value }, label)));
  const find = el("input", { placeholder: "Search headlines", "aria-label": "Search headlines", oninput: () => draw() });
  const tagRules = el("button", { type: "button", onclick: act(async () => {
    const d = await api("/news/tag-rules", "POST");
    items = await api("/news");
    toast(`Tagged ${d.tagged} headlines instantly.`);
    draw();
  }) });
  const tag = el("button", { type: "button", onclick: act(async () => {
    tag.textContent = "Tagging…";
    try {
      const d = await api("/news/tag", "POST");
      items = await api("/news");
      toast(d.left ? `Tagged ${d.tagged}. ${d.left} left: ${d.note ?? "press again to continue"}.` : `Tagged ${d.tagged} headlines.`);
    } finally { draw(); }
  }) });
  const out = el("section", { className: "card" });
  const draw = () => {
    const left = items.filter((n) => !n.sentiment).length, noAi = items.filter((n) => n.tagged_by !== "ai").length;
    tagRules.textContent = `Auto-tag ${left} (instant)`; tagRules.hidden = !left;
    tag.textContent = `Tag ${noAi} with AI`; tag.hidden = !noAi;
    const hits = items.filter((n) => (!sector.value || n.sector === sector.value) && (!mood.value || (n.sentiment ?? "none") === mood.value) && (n.headline.toLowerCase().includes(find.value.trim().toLowerCase())));
    out.replaceChildren(el("h2", {}, `${hits.length} headlines`), hits.length ? el("ul", { className: "news" }, hits.map((n) => newsItem(n))) : el("p", {}, "Nothing matches these filters."));
  };
  draw();
  const real = state.meta.mode === "live", feeds = [...new Set(items.map((n) => n.source))];
  return [head(real ? "Latest News" : "News", !real ? "Made-up headlines about fictional companies. Press Sync live for real news."
    : items.length ? `Business headlines from ${feeds.join(", ")}, fetched ${fetchedAt()}. Select one to open its source.` : "No business headlines could be fetched. Press Sync live to try again.", tagRules, tag), el("div", { className: "row", style: "margin-bottom:12px" }, find, sector, mood), out];
}

const LESSONS = [
  ["Price vs 50-day and 200-day average", "How far today's price is above or below its average over that many trading days. Above zero means the price is higher than usual for that period. The 200-day version describes the longer trend.", "Averages react late. A price can cross one and turn back at once.", "gap_sma_200"],
  ["RSI (14)", "Compares recent gains with recent losses, from 0 to 100. Many people call above 70 overbought and below 30 oversold.", "A strong stock can stay above 70 for weeks. It is a description, not a signal.", "rsi_14"],
  ["Volatility", "How much the daily price has jumped around over 30 days, scaled to a year. Higher means bigger swings, both up and down.", "A calm past does not promise a calm future.", "volatility_30d"],
  ["Volume vs 20-day average", "Today's trading compared with a normal day. 2x means twice as many shares changed hands.", "High volume shows attention, not whether the news is good.", "volume_ratio"],
  ["P/E ratio", "The price divided by yearly earnings per share. A P/E of 10 means you pay Rs 10 for each Rs 1 of yearly profit.", "A low P/E can mean cheap, or that people expect profits to fall. It does not exist for companies making a loss.", "pe"],
  ["Dividend yield", "The yearly dividend as a share of the price.", "A very high yield often means the price has fallen, and dividends can be cut.", "dividend_yield"],
  ["Return", "How much the price has changed over the period. Dividends are not included.", "Past returns say nothing certain about future ones.", "return_1y"],
];
export const learnPage = () => [
  head("Learn the measures", "What each measure means, and where it can mislead you."),
  el("div", { className: "cols" }, LESSONS.map(([title, text, warning, key]) => wide(6, card(title, el("p", {}, text), el("p", {}, el("strong", {}, "Watch out: "), warning),
    el("a", { href: "#/screener", onclick: () => { state.rules = [{ metric: key, op: "above", value: { rsi_14: 70, volatility_30d: 35, volume_ratio: 1.5, pe: 15, dividend_yield: 4 }[key] ?? 0, sector: null }]; state.parsed = null; } }, `Screen by ${metric(key).label}`))))),
];

export async function statusPage() {
  const d = await api("/status");
  return [
    head("System status", `Data: ${d.source}, as of ${niceDate(d.as_of)}.`),
    d.mode === "live" && card("Price source", el("ul", { className: "points" },
      el("li", {}, `Prices were last fetched ${fetchedAt()}. The newest close is ${niceDate(d.as_of)}${d.days_behind ? `, ${d.days_behind} weekday${d.days_behind === 1 ? "" : "s"} behind` : ""}. These are not real-time quotes.`),
      d.split_adjusted.length > 0 && el("li", {}, `Older prices were rescaled for share splits: ${d.split_adjusted.join(", ")}.`),
      d.not_updated.length > 0 && el("li", {}, `The source did not answer for: ${d.not_updated.join(", ")}.`),
      d.news_errors.length > 0 && el("li", {}, `News feeds that failed: ${d.news_errors.join("; ")}.`))),
    d.storage === "temporary" && card("Accounts on this site", el("p", { style: "margin:0" }, "This hosted copy has no permanent storage. Accounts, watchlists, saved screens and alerts can disappear at any time.")),
    el("div", { className: "cols" },
      wide(6, card("What is stored", el("table", {}, el("tbody", {}, Object.entries(d.counts).map(([k, v]) => el("tr", {}, el("td", {}, k), el("td", { className: "num" }, v.toLocaleString("en-US")))))))),
      wide(6, card("Data checks", el("table", {}, el("tbody", {}, d.checks.map((c) => el("tr", {}, el("td", {}, c.name), el("td", { className: "num " + (c.problems ? "down" : "up") }, c.problems ? `${c.problems} problems` : "Passed"))))))),
      wide(12, card("AI", el("p", {}, `Provider: ${d.ai.provider}. Summaries use ${d.ai.summary_model}. Search, the assistant and headline tags use ${d.ai.fast_model}.`),
        el("p", { style: "margin:0" }, "All AI text passes the number guard before it is shown. If the AI is unavailable, the page says so.")))),
  ];
}
