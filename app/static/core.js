// Shared helpers: page building, server calls, number formats and small charts.
export const state = { meta: null, stocks: [], user: null, watched: new Set(), rules: [], request: "", parsed: null, chat: [], touched: false };

// Text is always added as text, never as HTML.
export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node && key !== "list") node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children.flat(3).filter((c) => c != null && c !== false));
  return node;
}
const svg = (tag, attrs) => {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  return node;
};

export async function api(path, method = "GET", body) {
  let response;
  try {
    response = await fetch("/api" + path, { method, ...(body && { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }) });
  } catch { throw new Error("The server could not be reached. Check that it is running."); }
  noteSource(response.headers);
  if (response.ok) return response.json();
  const detail = (await response.json().catch(() => ({}))).detail;
  if (response.status === 401 && state.user && path !== "/login") { state.user = null; state.watched.clear(); dispatchEvent(new Event("userchange")); }
  throw new Error(typeof detail === "string" ? detail : response.status === 422 ? "Check what you entered, then try again." : "The server had a problem. Try again.");
}

// Every answer says which data it was based on. If that changes, the label at the top changes with it.
function noteSource(headers) {
  const mode = headers.get("X-Data-Mode"), as_of = headers.get("X-Data-As-Of");
  if (!mode || !state.meta || (mode === state.meta.mode && as_of === state.meta.as_of)) return;
  const switched = mode !== state.meta.mode;
  state.meta = { ...state.meta, mode, as_of, last_synced: headers.get("X-Data-Synced") || null };
  updateModeTag();
  if (switched) loadBasics().catch((error) => console.warn(error.message));
}
export async function loadBasics() {
  [state.meta, state.stocks] = await Promise.all([api("/meta"), api("/stocks")]);
  document.getElementById("all-stocks").replaceChildren(...state.stocks.map((s) => el("option", { value: `${s.name} (${s.symbol})` })));
  updateModeTag();
}

export const errorNote = (error) => el("div", { className: "note bad", role: "alert" }, error.message);
let toastTimer;
export function toast(text) {
  const box = document.getElementById("toast");
  box.textContent = text; clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.textContent = ""; }, 3500);
}
// Runs an action from a button: blocks double clicks and shows failures.
export const act = (work) => async (event) => {
  const button = event?.currentTarget?.tagName === "BUTTON" ? event.currentTarget : null;
  if (button) button.disabled = true;
  try { await work(event); } catch (error) { toast(error.message); }
  if (button) button.disabled = false;
};

export const niceDate = (iso, short) => new Date(iso + "T00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: short ? "2-digit" : "numeric" });
export const num = (v, unit = "") => (v == null ? "n/a" : v.toLocaleString("en-US", { minimumFractionDigits: unit === "%" ? 1 : 2, maximumFractionDigits: unit === "%" ? 1 : 2 }) + unit);
export const signed = (v) => (v == null ? "n/a" : el("span", { className: v > 0.049 ? "up" : v < -0.049 ? "down" : "" }, (v > 0.049 ? "+" : "") + num(v, "%").replace("-0.0", "0.0")));
export const metric = (key) => state.meta.metrics.find((m) => m.key === key);
export const stockLink = (s) => el("a", { href: "#/stock/" + s.symbol }, s.name);
export const ruleText = (r) => (r.metric === "sector" ? `Sector is ${r.sector}` : `${metric(r.metric).label} ${r.op} ${r.value}${metric(r.metric).unit}`);

export const verdictClass = (v) => "badge sig-" + (v || "hold").toLowerCase().replace(/\s+/g, "-");
export const verdictBadge = (v) => el("span", { className: verdictClass(v) }, v);
export const scoreBar = (score) => el("span", { className: "score-wrap" },
  el("span", { className: "score-track", title: `Score ${score} / 100` },
    el("i", { className: score >= 0 ? "pos" : "neg", style: `width:${Math.min(50, Math.abs(score) / 2)}%` })),
  el("span", {}, (score > 0 ? "+" : "") + Math.round(score)));

export async function syncLive(onDone) {
  const btn = document.getElementById("sync-btn");
  const old = btn ? btn.textContent : "";
  if (btn) { btn.disabled = true; btn.textContent = "Syncing…"; }
  try {
    const meta = await api("/live/sync", "POST");
    await loadBasics();
    toast(meta.mode !== "live" ? meta.live_error ?? "Real prices could not be loaded."
      : meta.skipped ? "Already up to date. Prices were fetched less than a minute ago."
      : `Fetched ${meta.stocks_fetched} PSX stocks and ${meta.news_fetched} headlines. Latest close: ${niceDate(meta.as_of)}.`);
    if (onDone) await onDone();
  } catch (e) { toast("Sync failed: " + e.message); }
  if (btn) { btn.disabled = false; btn.textContent = old || "Sync live"; }
}
export function updateModeTag() {
  const tag = document.getElementById("mode-tag");
  const foot = document.getElementById("footer");
  if (tag && state.meta) {
    const isLive = state.meta.mode === "live";
    tag.textContent = isLive ? `PSX close ${niceDate(state.meta.as_of, true)} · delayed` : "Simulated data";
    tag.title = isLive ? `Real PSX closing prices, not real-time quotes. Last fetched ${fetchedAt()}.` : "Fictional companies and prices.";
    tag.classList.toggle("live", isLive && !state.meta.stale);
    document.getElementById("auto-live").hidden = !isLive; // there is nothing to refresh in simulated data
    const notice = document.getElementById("notice");
    notice.textContent = !isLive && state.meta.live_error ? `Real PSX prices could not be loaded, so you are seeing simulated data about fictional companies. ${state.meta.live_error}`
      : isLive && state.meta.stale ? `These prices are ${state.meta.days_behind} weekdays old. The price source has published nothing newer.` : "";
    notice.hidden = !notice.textContent;
  }
  if (foot && state.meta) foot.textContent = state.meta.disclaimer;
}

export const fetchedAt = () => (state.meta.last_synced ? new Date(state.meta.last_synced).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "never");

// Calls onDone only when prices really changed.
export async function refreshQuotes(onDone) {
  try {
    const before = state.meta.last_synced, meta = await api("/live/quotes", "POST");
    const changed = meta.last_synced !== before && meta.quotes_updated !== 0;
    state.meta = { ...state.meta, ...meta };
    updateModeTag();
    if (!changed) return;
    await loadBasics();
    if (onDone) await onDone();
  } catch (e) { console.warn("Price refresh failed:", e.message); }
}

export const filled = (parts) => parts.map((p) => (p.fact
  ? el("span", { className: "fact", title: `${p.fact.symbol ? p.fact.symbol + ", from" : "From"} the database, ${niceDate(p.fact.date)}` }, `${p.fact.label}: ${p.fact.shown}`) : p.text));

export function head(title, lead, ...actions) {
  document.title = `${title} · PSX Research Hub`;
  return el("div", { className: "row between", style: "margin-bottom:14px" }, el("div", {}, el("h1", {}, title), lead && el("p", { className: "lead" }, lead)), el("div", { className: "row" }, actions));
}
export const card = (title, ...children) => el("section", { className: "card" }, title && el("h2", {}, title), children);
export const wide = (width, node) => { node.classList.add("w" + width); return node; };

export function watchButton(symbol, after) {
  const button = el("button", { type: "button", onclick: act(async () => {
    if (!state.user) { location.hash = "#/account"; toast("Log in to keep a watchlist."); return; }
    if (state.watched.has(symbol)) { await api("/watchlist/" + symbol, "DELETE"); state.watched.delete(symbol); toast("Removed from watchlist"); }
    else { await api("/watchlist/" + symbol, "PUT", {}); state.watched.add(symbol); toast("Added to watchlist"); }
    label(); after?.();
  }) });
  const label = () => { button.textContent = state.watched.has(symbol) ? "Watching" : "Watch"; button.setAttribute("aria-pressed", state.watched.has(symbol)); };
  label();
  return button;
}

// A table the user can sort. Column: { label, get, show, num, sort }.
export function table(columns, rows, { sort = 0, down = false } = {}) {
  const body = el("tbody"), heads = [];
  const order = (i) => { if (i === sort) down = !down; else { sort = i; down = !!columns[i].num; } draw(); };
  const draw = () => {
    const get = columns[sort].get;
    const sorted = [...rows].sort((a, b) => {
      const x = get(a), y = get(b);
      if (x == null || y == null) return (x == null) - (y == null); // missing values always go last
      return (typeof x === "string" ? x.localeCompare(y) : x - y) * (down ? -1 : 1);
    });
    heads.forEach((h, i) => (i === sort ? h.setAttribute("aria-sort", down ? "descending" : "ascending") : h.removeAttribute("aria-sort")));
    body.replaceChildren(...sorted.map((r) => el("tr", {}, columns.map((c) => el("td", { className: c.num ? "num" : "" }, c.show ? c.show(r) : c.get(r))))));
  };
  columns.forEach((c, i) => heads.push(el("th", { className: c.num ? "num" : "", scope: "col" }, c.get ? el("button", { type: "button", onclick: () => order(i) }, c.label) : c.label, c.sub && el("span", { className: "small", style: "display:block" }, c.sub))));
  draw();
  return el("div", { className: "scroll" }, el("table", {}, el("thead", {}, el("tr", {}, heads)), body));
}
export const col = {
  name: { label: "Stock", get: (r) => r.name, show: (r) => [stockLink(r), el("span", { className: "small" }, r.symbol)] },
  sector: { label: "Sector", get: (r) => r.sector },
  close: { label: "Close (Rs)", get: (r) => r.close, show: (r) => num(r.close), num: true },
  recent: { label: "Last 30 days", show: (r) => spark(r.recent) },
  pct: (key, label) => ({ label, get: (r) => r[key], show: (r) => signed(r[key]), num: true }),
  plain: (key, label, unit = "") => ({ label, get: (r) => r[key], show: (r) => num(r[key], unit), num: true }),
};

export function spark(values) {
  if (values.length < 2) return "n/a";
  const lo = Math.min(...values), hi = Math.max(...values);
  const points = values.map((v, i) => `${(2 + (i / (values.length - 1)) * 86).toFixed(1)},${(24 - ((v - lo) / (hi - lo || 1)) * 20).toFixed(1)}`).join(" ");
  const root = svg("svg", { width: 90, height: 28, class: "spark", role: "img", "aria-label": `From ${num(values[0])} to ${num(values.at(-1))}` });
  root.append(svg("polyline", { points, fill: "none", stroke: "var(--s1)", "stroke-width": 1.5, "stroke-linejoin": "round" }));
  return root;
}

// Line chart with range buttons, a hover readout and a table of the same values.
// series: [key, label, colour]. With `rebase`, every line starts the visible range at 100.
export function lineChart(title, history, series, { rebase = false, height = 280, range = 252, ranges = true } = {}) {
  if (history.length < 2) return card(title, el("p", { className: "muted", style: "margin:0" }, "There is not enough history to draw this yet."));
  const holder = el("div", { className: "chart" });
  const options = [["3M", 63], ["6M", 126], ["1Y", 252], ["All", 9999]];
  let days = ranges ? range : 9999, shown = history;
  const buttons = options.map(([label, n]) => el("button", { type: "button", onclick: () => { days = n; draw(); } }, label));
  const rows = el("tbody");
  const draw = () => {
    buttons.forEach((b, i) => b.setAttribute("aria-pressed", options[i][1] === days));
    shown = history.slice(-days);
    if (rebase) {
      const first = Object.fromEntries(series.map(([k]) => [k, shown.find((p) => p[k] != null)?.[k]]));
      shown = shown.map((p) => ({ date: p.date, ...Object.fromEntries(series.map(([k]) => [k, p[k] == null ? null : (p[k] / first[k]) * 100])) }));
    }
    rows.replaceChildren(...shown.slice(-20).reverse().map((d) => el("tr", {}, el("td", {}, niceDate(d.date)), series.map(([k]) => el("td", { className: "num" }, num(d[k]))))));
    if (holder.clientWidth) plot(holder, shown, series, height);
  };
  new ResizeObserver(() => requestAnimationFrame(draw)).observe(holder);
  draw();
  return el("section", { className: "card" },
    el("div", { className: "row between" }, el("h2", { style: "margin:0" }, title), ranges && el("div", { className: "row" }, buttons)),
    series.length > 1 && el("div", { className: "legend", style: "margin-top:8px" }, series.map(([key, label, color]) => el("span", {}, el("i", { style: `background:var(${color})` }), label, history.at(-1)[key] == null && " (not enough history)"))),
    holder,
    el("details", {}, el("summary", {}, "Last 20 days as a table"), el("div", { className: "scroll" }, el("table", {},
      el("thead", {}, el("tr", {}, el("th", {}, "Date"), series.map((s) => el("th", { className: "num" }, s[1])))), rows))));
}

function plot(holder, points, series, height) {
  const width = holder.clientWidth, left = 50, right = 10, top = 10, bottom = 26;
  const values = points.flatMap((p) => series.map(([k]) => p[k])).filter((v) => v != null);
  const lo = Math.min(...values), hi = Math.max(...values);
  const rough = (hi - lo || 1) / 4, power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].map((m) => m * power).find((s) => s >= rough);
  const min = Math.floor(lo / step) * step, max = Math.max(Math.ceil(hi / step) * step, min + step);
  const x = (i) => left + (i / Math.max(1, points.length - 1)) * (width - left - right);
  const y = (v) => top + (1 - (v - min) / (max - min)) * (height - top - bottom);
  const root = svg("svg", { viewBox: `0 0 ${width} ${height}`, height, role: "img",
    "aria-label": `${series.map(([k, label]) => `${label}: latest ${num(points.at(-1)[k])}`).join("; ")}. From ${niceDate(points[0].date)} to ${niceDate(points.at(-1).date)}.` });
  const label = (px, py, text, anchor) => { const t = svg("text", { x: px, y: py, "text-anchor": anchor }); t.textContent = text; root.append(t); };
  for (let k = 0; min + k * step <= max + step / 2; k++) {
    const v = min + k * step;
    root.append(svg("line", { x1: left, x2: width - right, y1: y(v), y2: y(v), stroke: "var(--line)" }));
    label(left - 8, y(v) + 4, step < 1 ? v.toFixed(1) : v.toLocaleString("en-US", { maximumFractionDigits: 0 }), "end");
  }
  const ticks = width < 500 ? 3 : 5;
  for (let k = 0; k < ticks; k++) {
    const i = Math.round((k / (ticks - 1)) * (points.length - 1));
    label(x(i), height - 6, niceDate(points[i].date, true), k === 0 ? "start" : k === ticks - 1 ? "end" : "middle");
  }
  for (const [key, , color] of [...series].reverse()) {
    let path = "", pen = false;
    points.forEach((p, i) => { if (p[key] == null) { pen = false; return; } path += `${pen ? "L" : "M"}${x(i).toFixed(1)} ${y(p[key]).toFixed(1)}`; pen = true; });
    if (path) root.append(svg("path", { d: path, fill: "none", stroke: `var(${color})`, "stroke-width": 2, "stroke-linejoin": "round" }));
  }
  const cursor = svg("line", { y1: top, y2: height - bottom, stroke: "var(--ink-2)", visibility: "hidden" });
  root.append(cursor);
  const tip = el("div", { className: "tip", hidden: true });
  root.addEventListener("pointermove", (event) => {
    const share = (event.clientX - root.getBoundingClientRect().left - left) / (width - left - right);
    const i = Math.max(0, Math.min(points.length - 1, Math.round(share * (points.length - 1)))), p = points[i];
    cursor.setAttribute("x1", x(i)); cursor.setAttribute("x2", x(i)); cursor.setAttribute("visibility", "visible");
    tip.replaceChildren(el("b", {}, niceDate(p.date)), ...series.filter(([k]) => p[k] != null).map(([k, name]) => el("div", {}, `${name}: ${num(p[k])}`)));
    tip.hidden = false;
    tip.style.left = Math.max(0, x(i) > width / 2 ? x(i) - tip.offsetWidth - 12 : x(i) + 12) + "px";
  });
  root.addEventListener("pointerleave", () => { tip.hidden = true; cursor.setAttribute("visibility", "hidden"); });
  holder.replaceChildren(root, tip);
}
