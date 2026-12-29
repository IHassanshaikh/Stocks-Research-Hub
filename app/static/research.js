// Screener, compare, strategy test and assistant.
import { act, api, card, col, el, errorNote, filled, head, lineChart, metric, num, ruleText, signed, state, table, toast, wide } from "./core.js";

// Shared by the screener and the strategy test. Calls `changed` after every edit.
function ruleEditor(changed) {
  const list = el("ul", { className: "rules" });
  const draw = () => {
    list.replaceChildren(...state.rules.map((rule, i) => {
      const change = (patch) => { state.rules[i] = { ...rule, ...patch }; draw(); changed(); };
      const choice = el("select", { "aria-label": "Measure", onchange: (e) => change(e.target.value === "sector" ? { metric: "sector", op: "is", value: null, sector: state.meta.sectors[0] }
        : { metric: e.target.value, op: rule.op === "is" ? "above" : rule.op, value: rule.value ?? 0, sector: null }) },
        state.meta.metrics.map((m) => el("option", { value: m.key }, m.label + (m.unit && ` (${m.unit})`))), el("option", { value: "sector" }, "Sector"));
      choice.value = rule.metric;
      const pick = (label, value, options, apply) => { const s = el("select", { "aria-label": label, onchange: (e) => apply(e.target.value) }, options.map((o) => el("option", {}, o))); s.value = value; return s; };
      return el("li", { className: "row" }, choice, ...(rule.metric === "sector" ? ["is", pick("Sector", rule.sector, state.meta.sectors, (sector) => change({ sector }))]
        : [pick("Above or below", rule.op, ["above", "below"], (op) => change({ op })), el("input", { type: "number", step: "any", value: rule.value, "aria-label": "Threshold",
          onchange: (e) => { if (e.target.value === "") e.target.value = rule.value; else change({ value: Number(e.target.value) }); } }), metric(rule.metric).unit]),
        el("button", { className: "link", type: "button", onclick: () => { state.rules.splice(i, 1); draw(); changed(); } }, "Remove"));
    }));
    if (!state.rules.length) list.append(el("li", { className: "muted" }, "No rules yet."));
  };
  draw();
  const add = el("button", { type: "button", onclick: () => { if (state.rules.length >= 12) return toast("Twelve rules is the most."); state.rules.push({ metric: "rsi_14", op: "above", value: 50, sector: null }); draw(); changed(); } }, "Add a rule");
  return { list, add, draw };
}
const presetButtons = (use) => el("div", { className: "row" }, state.meta.presets.map((p) => el("button", { type: "button", title: p.about, onclick: () => { state.rules = p.rules.map((r) => ({ ...r })); use(p); } }, p.name)));

export function screenerPage() {
  const box = el("input", { value: state.request, maxLength: 300, placeholder: "calm stocks above their 200-day average", "aria-label": "Describe the stocks you want" });
  const go = el("button", { className: "primary", type: "submit" }, "Find stocks");
  const message = el("div", { "aria-live": "polite" });
  const results = el("section", { className: "card", "aria-live": "polite" });
  let latest = 0;
  const run = async () => {
    const mine = ++latest;
    try { const d = await api("/screen", "POST", { rules: state.rules }); if (mine === latest) results.replaceChildren(...resultView(d)); }
    catch (error) { if (mine === latest) results.replaceChildren(errorNote(error)); }
  };
  const editor = ruleEditor(run);
  const showParsed = () => {
    const p = state.parsed;
    message.replaceChildren(...(!p ? [] : [
      p.rules.length === 0 ? el("div", { className: "note" }, "That request did not match any measure, so the rules were left as they were. Try naming a sector, return, volatility, RSI, P/E, dividend or moving average.")
        : el("div", { className: "note" }, p.source === "ai" ? "AI turned your request into the rules below. You can change them." : `Rules were matched by keyword, without AI (${p.note}). You can change them.`,
          p.not_covered.length > 0 && el("div", { style: "margin-top:4px" }, `Left out, because the screener has no rule for it: ${p.not_covered.join("; ")}.`))]));
  };
  const ask = async (event) => {
    event?.preventDefault();
    state.request = box.value.trim();
    if (!state.request) return box.focus();
    go.disabled = true; go.textContent = "Reading…";
    try { state.parsed = await api("/screen/parse", "POST", { text: state.request }); if (state.parsed.rules.length) state.rules = state.parsed.rules; showParsed(); editor.draw(); await run(); }
    catch (error) { message.replaceChildren(errorNote(error)); }
    go.disabled = false; go.textContent = "Find stocks";
  };
  const name = el("input", { placeholder: "Name this screen", maxLength: 60, "aria-label": "Name this screen" });
  const save = el("button", { type: "button", onclick: act(async () => {
    if (!state.user) { location.hash = "#/account"; return toast("Log in to save screens. Your rules are kept."); }
    if (!name.value.trim()) return name.focus();
    await api("/screens", "POST", { name: name.value, rules: state.rules }); name.value = ""; toast("Screen saved");
  }) }, "Save screen");
  showParsed(); run();
  return [
    head("Screener", "Describe what you want, start from an example, or build the rules yourself."),
    el("form", { className: "row ask", onsubmit: ask }, box, go), message,
    card("Rules", el("div", { style: "margin-bottom:14px" }, presetButtons(() => { state.parsed = null; showParsed(); editor.draw(); run(); })), editor.list,
      el("div", { className: "row between" }, el("div", { className: "row" }, editor.add, el("a", { className: "button", href: "#/test" }, "Test on past prices")), el("div", { className: "row" }, name, save)),
      el("p", { className: "small", style: "margin:10px 0 0" }, "A stock must pass every rule. If you add several sectors, it can be in any of them.")),
    results,
  ];
}

function resultView(d) {
  const extra = (d.matches[0]?.reasons ?? []).map((c, i) => ({ label: c.label, sub: `${c.op} ${c.threshold}${c.unit}`, num: true, get: (r) => r.reasons[i].actual, show: (r) => num(r.reasons[i].actual, c.unit) }));
  const download = () => {
    const quote = (v) => `"${String(v).replaceAll('"', '""')}"`;
    const lines = [["Symbol", "Name", "Sector", "Close (Rs)", ...extra.map((c) => c.label), "Note"], ...d.matches.map((m) => [m.symbol, m.name, m.sector, m.close, ...m.reasons.map((r) => r.actual.toFixed(2)), d.mode === "live" ? `Delayed PSX close, ${d.as_of}` : "Simulated data"])];
    const url = URL.createObjectURL(new Blob([lines.map((l) => l.map(quote).join(",")).join("\r\n")], { type: "text/csv" }));
    el("a", { href: url, download: `screen-${d.as_of}.csv` }).click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  return [
    el("div", { className: "row between" }, el("h2", { style: "margin:0" }, state.rules.length ? `${d.matches.length} of ${d.checked} stocks match` : `All ${d.checked} stocks`), d.matches.length > 0 && el("button", { type: "button", onclick: download }, "Download CSV")),
    d.matches.length ? table([col.name, col.sector, col.close, ...extra], d.matches) : el("p", {}, "No stock passes all of these rules. Loosen a threshold or remove a rule."),
    d.missing.length > 0 && el("p", { className: "small", style: "margin:12px 0 0" }, "Not checked, because data is missing: " + d.missing.map((m) => `${m.name} (${m.missing.join(", ")})`).join("; ") + "."),
    el("p", { className: "small", style: "margin:8px 0 0" }, "Listed by name, not ranked. A match is not a recommendation."),
  ].filter(Boolean);
}

export async function comparePage(list) {
  const picked = [...new Set((list ? list.split(",") : state.meta.mode === "live" ? ["OGDC", "HBL", "LUCK"] : ["INDVX", "PNJFX", "SHNBX"]).map((s) => s.toUpperCase()))].filter((s) => state.stocks.some((k) => k.symbol === s)).slice(0, 4);
  const go = (symbols) => { location.hash = "#/compare/" + symbols.join(","); };
  const add = el("select", { "aria-label": "Add a stock", onchange: (e) => go([...picked, e.target.value]) }, el("option", { value: "" }, "Add a stock…"), state.stocks.filter((s) => !picked.includes(s.symbol)).map((s) => el("option", { value: s.symbol }, `${s.name} (${s.symbol})`)));
  add.disabled = picked.length >= 4;
  const chosen = el("div", { className: "row", style: "margin-bottom:16px" }, picked.map((s) => el("button", { type: "button", disabled: picked.length <= 2, "aria-label": "Remove " + s, onclick: () => go(picked.filter((p) => p !== s)) }, s + " ×")), add);
  const top = [head("Compare stocks", "See two to four stocks side by side."), chosen];
  if (picked.length < 2) return [...top, card(null, el("p", { style: "margin:0" }, "Add one more stock to start."))];
  const { stocks } = await api("/compare?symbols=" + picked.join(","));
  const byDate = new Map();
  stocks.forEach((s) => s.history.forEach((h) => { if (!byDate.has(h.date)) byDate.set(h.date, { date: h.date }); byDate.get(h.date)[s.symbol] = h.close; }));
  const history = [...byDate.values()].sort((a, b) => a.date.localeCompare(b.date));
  const line = (label, show) => el("tr", {}, el("th", { scope: "row" }, label), stocks.map((s) => el("td", { className: "num" }, show(s))));
  return [...top,
    lineChart("Growth of 100 over the chosen period", history, stocks.map((s, i) => [s.symbol, s.name, "--s" + (i + 1)]), { rebase: true }),
    card("Side by side", el("div", { className: "scroll" }, el("table", {}, el("thead", {}, el("tr", {}, el("td"), stocks.map((s) => el("th", { className: "num", scope: "col" }, el("a", { href: "#/stock/" + s.symbol }, s.name))))),
      el("tbody", {}, line("Sector", (s) => s.sector), line("Close (Rs)", (s) => num(s.close)), state.meta.metrics.map((m) => line(m.label, (s) => (m.key.startsWith("return") || m.key.startsWith("gap") ? signed(s[m.key]) : num(s[m.key], m.unit)))))))),
  ];
}

export function testPage() {
  const out = el("div", { "aria-live": "polite" });
  if (!state.rules.length) state.rules = state.meta.presets[0].rules.map((r) => ({ ...r }));
  const editor = ruleEditor(() => out.replaceChildren());
  const run = el("button", { className: "primary", type: "button", onclick: act(async () => {
    out.replaceChildren(el("p", { className: "muted" }, "Testing…"));
    try { out.replaceChildren(...testView(await api("/backtest", "POST", { rules: state.rules }))); } catch (error) { out.replaceChildren(errorNote(error)); }
  }) }, "Run test");
  return [
    head("Strategy test", "See what would have happened if you had followed your rules every month, using past prices."),
    card("Rules to test", el("div", { style: "margin-bottom:14px" }, presetButtons(() => { editor.draw(); out.replaceChildren(); })), editor.list, el("div", { className: "row" }, editor.add, run)), out,
  ];
}
function testView(d) {
  const row = (label, r) => el("tr", {}, el("th", { scope: "row" }, label), el("td", { className: "num" }, signed(r.total)), el("td", { className: "num" }, num(r.worst_drop, "%")));
  return [
    lineChart("Value of 100 invested", d.history, [["strategy", "Your rules", "--s1"], ["everything", "All stocks equally", "--s2"]], { ranges: false }),
    el("div", { className: "cols" },
      wide(6, card("Result", el("table", {}, el("thead", {}, el("tr", {}, el("td"), el("th", { className: "num" }, "Total return"), el("th", { className: "num" }, "Worst fall"))), el("tbody", {}, row("Your rules", d.strategy), row("All stocks equally", d.everything))),
        el("p", { style: "margin:12px 0 0" }, `The stocks were chosen again ${d.rebalances} times. ${d.average_held.toFixed(1)} were held on average${d.empty ? `, and nothing matched ${d.empty} ${d.empty === 1 ? "time" : "times"}, so money stayed in cash` : ""}.`))),
      wide(6, card("How to read this", el("ul", { className: "points" }, el("li", {}, d.mode === "live" ? "Only companies listed today are tested. Ones that failed or left the exchange are missing, which makes past results look better than they were." : "These prices are simulated, so the result says nothing about real PSX stocks."), el("li", {}, "Stocks are bought in equal amounts at the next day's close, once every 21 trading days."),
        el("li", {}, `Each purchase or sale is assumed to cost ${d.cost_pct.toFixed(1)}%. Dividends and taxes are left out.`), el("li", {}, `The test covers ${(d.history.length / 252).toFixed(1)} years. A good past result can be luck.`))))),
  ];
}

const STARTERS = ["Which stocks are Buy signals right now?", "Which stocks are Sell signals right now?", "Which sectors look strongest over the past month?", "What does RSI mean?"];
export function assistantPage() {
  const log = el("div", { className: "chat", "aria-live": "polite" });
  const box = el("input", { maxLength: 300, placeholder: "Ask about any stock, sector or measure", "aria-label": "Your question" });
  const send = el("button", { className: "primary" }, "Ask");
  const starters = el("div", { className: "row", style: "margin-bottom:16px" }, STARTERS.map((q) => el("button", { type: "button", onclick: () => ask(q) }, q)));
  const draw = () => {
    starters.hidden = state.chat.length > 0;
    log.replaceChildren(...state.chat.flatMap(({ question, answer: a }) => [el("div", { className: "you" }, question),
      card(null, !a ? el("p", { className: "muted", style: "margin:0" }, "Checking the data…")
        : a.status === "ok" ? [a.paragraphs.map((p) => el("p", {}, filled(p))), a.left_out > 0 && el("p", { className: "small" }, "Part of this answer was left out because it broke the number or advice rules."), a.stocks.length > 0 && el("p", { className: "row" }, a.stocks.map((s) => el("a", { className: "button", href: "#/stock/" + s.symbol }, s.name))),
          el("p", { className: "small", style: "margin:0" }, a.source === "ai" ? `AI-generated by ${a.model}. Highlighted values come from the database. Not financial advice.` : `Answered by fixed rules, not AI${a.note ? ` (${a.note})` : ""}. Not financial advice.`)]
          : a.status === "blocked" ? el("div", { className: "note bad" }, "The answer was blocked because it broke the number or advice rules:", el("ul", {}, a.problems.slice(0, 5).map((p) => el("li", {}, p))), "Try asking in a different way.")
            : el("div", { className: "note bad" }, `The assistant needs AI, which is not available right now: ${a.note}. The screener and all data pages still work.`))]));
  };
  const ask = async (question) => {
    if (!question || send.disabled) return;
    box.value = ""; send.disabled = true;
    const entry = { question }; const earlier = state.chat.slice(-3).map((c) => c.question);
    state.chat.push(entry); draw();
    try { entry.answer = await api("/assistant", "POST", { text: question, earlier }); } catch (error) { entry.answer = { status: "unavailable", note: error.message.replace(/\.$/, "") }; }
    send.disabled = false; draw(); log.lastElementChild?.scrollIntoView({ block: "nearest" });
  };
  draw();
  return [head("Research assistant", "Ask in plain words. It explains the data here. Signals come from fixed rules and are not advice.", el("button", { type: "button", onclick: () => { state.chat = []; draw(); } }, "Clear")), starters, log,
    el("form", { className: "row ask", onsubmit: (e) => { e.preventDefault(); ask(box.value.trim()); } }, box, send)];
}
