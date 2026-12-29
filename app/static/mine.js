// Account, watchlist, saved screens and alerts.
import { act, api, card, col, el, errorNote, head, num, ruleText, state, stockLink, table, toast } from "./core.js";

export async function loadUser() {
  state.user = (await api("/me")).email;
  state.watched = new Set(state.user ? (await api("/watchlist")).map((s) => s.symbol) : []);
  dispatchEvent(new Event("userchange"));
}

function loginForm(then) {
  let joining = false;
  const email = el("input", { type: "email", required: true, autocomplete: "email" });
  const password = el("input", { type: "password", required: true, minLength: 8, autocomplete: "current-password" });
  const title = el("h2"), submit = el("button", { className: "primary" }), other = el("button", { type: "button", className: "link", onclick: () => { joining = !joining; label(); } }), problem = el("div");
  const label = () => {
    title.textContent = submit.textContent = joining ? "Create account" : "Log in";
    other.textContent = joining ? "I already have an account" : "Create an account";
    password.autocomplete = joining ? "new-password" : "current-password"; problem.replaceChildren();
  };
  label();
  return el("form", { className: "card", style: "max-width:420px", onsubmit: async (e) => {
    e.preventDefault(); submit.disabled = true;
    try { await api(joining ? "/signup" : "/login", "POST", { email: email.value, password: password.value }); await loadUser(); then(); }
    catch (error) { problem.replaceChildren(errorNote(error)); }
    submit.disabled = false;
  } }, title, el("label", { className: "field" }, "Email", email), el("label", { className: "field" }, "Password (at least 8 characters)", password), problem, el("div", { className: "row" }, submit, other),
    el("p", { className: "small", style: "margin:12px 0 0" }, (state.meta.storage === "temporary" ? "This is a demo without permanent storage: your account and everything you save can disappear at any time, and you may be logged out without warning. " : "Accounts are stored only on this computer. ") + "Use a password you don't use anywhere else."));
}
const needLogin = (title, lead, reload) => [head(title, lead), loginForm(reload)];

export function accountPage(reload) {
  if (!state.user) return needLogin("Your account", "Log in to keep a watchlist, saved screens and alerts.", reload);
  const remove = el("button", { type: "button", className: "danger", onclick: act(async () => {
    if (!confirm("Delete your account, watchlist, saved screens and alerts? This cannot be undone.")) return;
    await api("/me", "DELETE"); await loadUser(); toast("Account deleted"); reload();
  }) }, "Delete account");
  return [head("Your account", `Logged in as ${state.user}.`),
    state.meta.storage === "temporary" && el("div", { className: "note bad" }, "This demo has no permanent storage. Your account and everything you save can disappear at any time."),
    card("Your pages", el("div", { className: "row" }, el("a", { className: "button", href: "#/watchlist" }, "Watchlist"), el("a", { className: "button", href: "#/screens" }, "Saved screens"), el("a", { className: "button", href: "#/alerts" }, "Alerts"))),
    card("Manage", el("div", { className: "row" }, el("button", { type: "button", onclick: act(async () => { await api("/logout", "POST"); await loadUser(); toast("Logged out"); reload(); }) }, "Log out"), remove))];
}

export async function watchlistPage(reload) {
  const lead = "Stocks you are following, with your own notes.";
  if (!state.user) return needLogin("Watchlist", lead, reload);
  const rows = await api("/watchlist");
  const note = { label: "Your note", get: (r) => r.note, show: (r) => el("input", { value: r.note, maxLength: 500, placeholder: "Why are you watching it?", "aria-label": "Note for " + r.name, onchange: act(async (e) => { r.note = e.target.value; await api("/watchlist/" + r.symbol, "PUT", { note: r.note }); toast("Note saved"); }) }) };
  const remove = { label: "", show: (r) => el("button", { type: "button", className: "link", "aria-label": "Remove " + r.name, onclick: act(async () => { await api("/watchlist/" + r.symbol, "DELETE"); state.watched.delete(r.symbol); reload(); }) }, "Remove") };
  const first = rows.slice(0, 4).map((r) => r.symbol);
  return [head("Watchlist", lead, rows.length > 1 && el("a", { className: "button", href: "#/compare/" + first.join(",") }, rows.length > 4 ? "Compare the first four" : "Compare these")),
    card(null, rows.length ? table([col.name, col.close, col.recent, col.pct("return_1d", "1 day"), col.pct("return_1m", "1 month"), col.plain("rsi_14", "RSI (14)"), note, remove], rows)
      : el("p", { style: "margin:0" }, "Nothing here yet. Open a stock from ", el("a", { href: "#/stocks" }, "All stocks"), " and press Watch."))];
}

export async function screensPage(reload) {
  const lead = "Run a saved set of rules again at any time.";
  if (!state.user) return needLogin("Saved screens", lead, reload);
  const screens = await api("/screens");
  const open = (s, where) => () => { state.rules = s.rules.map((r) => ({ ...r })); state.parsed = null; state.request = ""; location.hash = where; };
  return [head("Saved screens", lead), ...(screens.length ? screens.map((s) => card(s.name, el("p", {}, s.rules.map(ruleText).join("; ")), el("div", { className: "row" }, el("strong", {}, `${s.matches} ${s.matches === 1 ? "match" : "matches"} now`),
    el("button", { type: "button", onclick: open(s, "#/screener") }, "Open"), el("button", { type: "button", onclick: open(s, "#/test") }, "Test"), el("button", { type: "button", className: "link", onclick: act(async () => { await api("/screens/" + s.id, "DELETE"); reload(); }) }, "Delete"))))
    : [card(null, el("p", { style: "margin:0" }, "No saved screens yet. Build one in the ", el("a", { href: "#/screener" }, "screener"), " and give it a name."))])];
}

export async function alertsPage(reload, symbol) {
  const lead = "Pick a limit and see here when a stock passes it. Alerts are checked when you open this page; no emails are sent.";
  if (!state.user) return needLogin("Alerts", lead, reload);
  const items = await api("/alerts");
  const stock = el("select", { "aria-label": "Stock" }, state.stocks.map((s) => el("option", { value: s.symbol }, `${s.name} (${s.symbol})`)));
  if (state.stocks.some((s) => s.symbol === symbol)) stock.value = symbol;
  const measure = el("select", { "aria-label": "Measure" }, state.meta.metrics.map((m) => el("option", { value: m.key }, m.label + (m.unit && ` (${m.unit})`)))); measure.value = "rsi_14";
  const op = el("select", { "aria-label": "Above or below" }, el("option", {}, "above"), el("option", {}, "below"));
  const value = el("input", { type: "number", step: "any", value: 70, required: true, "aria-label": "Limit" });
  const add = el("form", { className: "card", onsubmit: act(async (e) => { e.preventDefault(); await api("/alerts", "POST", { symbol: stock.value, rule: { metric: measure.value, op: op.value, value: Number(value.value) } }); toast("Alert added"); reload(); }) },
    el("h2", {}, "New alert"), el("div", { className: "row" }, stock, measure, op, value, el("button", { className: "primary" }, "Add alert")));
  return [head("Alerts", lead), add, card("Your alerts", items.length ? table([
    { label: "Stock", get: (a) => a.name, show: stockLink }, { label: "Alert", get: (a) => a.metric, show: ruleText },
    { label: "Now", num: true, get: (a) => a.actual, show: (a) => num(a.actual, state.meta.metrics.find((m) => m.key === a.metric).unit) },
    { label: "Status", get: (a) => String(a.met), show: (a) => (a.met == null ? "No data" : a.met ? el("strong", {}, "Limit passed") : "Not yet") },
    { label: "", show: (a) => el("button", { type: "button", className: "link", onclick: act(async () => { await api("/alerts/" + a.id, "DELETE"); reload(); }) }, "Delete") }], items) : el("p", { style: "margin:0" }, "No alerts yet."))];
}
