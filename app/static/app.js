// Navigation and start-up.
import { api, el, errorNote, refreshQuotes, state, syncLive, updateModeTag } from "./core.js";
import * as market from "./market.js";
import * as mine from "./mine.js";
import * as research from "./research.js";

const main = document.getElementById("main"), side = document.getElementById("side"), menu = document.getElementById("menu");
const SECTIONS = [
  ["Market", [["", "Dashboard"], ["signals", "Buy / Sell Signals"], ["stocks", "All stocks"], ["news", "Live News"]]],
  ["Research", [["screener", "Screener"], ["compare", "Compare"], ["test", "Strategy test"], ["assistant", "Assistant"]]],
  ["Yours", [["watchlist", "Watchlist"], ["screens", "Saved screens"], ["alerts", "Alerts"], ["account", "Account"]]],
  ["Help", [["learn", "Learn"], ["status", "System status"]]],
];
const PAGES = {
  "": market.dashboard, signals: market.signalsPage, stocks: market.stocksPage, stock: (part, live) => market.stockPage(part, live), news: market.newsPage, learn: market.learnPage, status: market.statusPage,
  screener: research.screenerPage, compare: research.comparePage, test: research.testPage, assistant: research.assistantPage,
  account: () => mine.accountPage(show), watchlist: () => mine.watchlistPage(show), screens: () => mine.screensPage(show), alerts: (part) => mine.alertsPage(show, part),
};
let visit = 0;

async function show() {
  const here = ++visit, live = () => here === visit;
  const [name, part = ""] = location.hash.replace(/^#\/?/, "").split("/");
  document.querySelectorAll("#nav a").forEach((a) => (a.dataset.page === (name === "stock" ? "stocks" : name) ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
  const waiting = setTimeout(() => live() && main.replaceChildren(el("p", { className: "muted" }, "Loading…")), 250);
  let content;
  try {
    if (!PAGES[name]) throw new Error("That page does not exist. Choose one from the menu.");
    content = await PAGES[name](decodeURIComponent(part), live);
  } catch (error) { console.error(error); content = [errorNote(error), el("button", { type: "button", onclick: show }, "Try again")]; }
  clearTimeout(waiting);
  if (live()) main.replaceChildren(...content.flat(2).filter(Boolean));
}
const closeMenu = () => { side.classList.remove("open"); menu.setAttribute("aria-expanded", "false"); };

document.getElementById("nav").append(...SECTIONS.flatMap(([title, links]) => [el("h2", {}, title), ...links.map(([page, label]) => { const a = el("a", { href: "#/" + page }, label); a.dataset.page = page; return a; })]));
menu.addEventListener("click", () => menu.setAttribute("aria-expanded", side.classList.toggle("open")));
addEventListener("userchange", () => { document.getElementById("who").textContent = state.user ?? "Log in"; });
addEventListener("hashchange", () => { if (location.hash === "#main") return; closeMenu(); show(); scrollTo(0, 0); main.focus({ preventScroll: true }); });

const find = document.getElementById("find");
document.getElementById("search").addEventListener("submit", (event) => { event.preventDefault(); search(); });
find.addEventListener("input", () => { if (state.stocks.some((s) => `${s.name} (${s.symbol})` === find.value)) search(); });
function search() {
  const q = find.value.trim().toLowerCase();
  if (!q) return;
  const hit = state.stocks.find((s) => s.symbol.toLowerCase() === q || `${s.name} (${s.symbol})`.toLowerCase() === q) ?? state.stocks.find((s) => (s.name + " " + s.symbol).toLowerCase().includes(q));
  if (hit) { find.value = ""; find.setCustomValidity(""); location.hash = "#/stock/" + hit.symbol; } else { find.setCustomValidity("No stock has that name or symbol."); find.reportValidity(); find.setCustomValidity(""); }
}

document.getElementById("sync-btn").addEventListener("click", () => syncLive(show));
const autoBtn = document.getElementById("auto-live");
let autoLive = true;
const AUTO_INTERVAL_MS = 60_000;
autoBtn.addEventListener("click", () => {
  autoLive = !autoLive;
  autoBtn.setAttribute("aria-pressed", String(autoLive));
  autoBtn.textContent = autoLive ? "Auto: ON" : "Auto: OFF";
});
setInterval(() => {
  if (!autoLive || document.hidden || state.meta?.mode !== "live") return;
  const page = location.hash.replace(/^#\/?/, "").split("/")[0];
  const quietRefresh = ["", "signals", "stocks", "stock", "watchlist", "alerts"].includes(page);
  refreshQuotes(quietRefresh ? show : null);
}, AUTO_INTERVAL_MS);

try {
  [state.meta, state.stocks] = await Promise.all([api("/meta"), api("/stocks"), mine.loadUser()]);
  document.getElementById("all-stocks").append(...state.stocks.map((s) => el("option", { value: `${s.name} (${s.symbol})` })));
  updateModeTag();
  await show();
} catch (error) { main.replaceChildren(errorNote(error), el("button", { type: "button", onclick: () => location.reload() }, "Try again")); }
