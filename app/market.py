"""Market overview, comparison, strategy test and data checks."""
from collections import defaultdict

from fastapi import HTTPException

from . import data, screener
from .limits import DAY_LIMIT

REBALANCE_DAYS = 21
COST = 0.003  # assumed cost of each buy or sell, as a share of its value
WARM_UP = {"gap_sma_50": 50, "gap_sma_200": 200, "return_3m": 63, "return_1y": 252}
NOT_TESTABLE = {"pe", "dividend_yield"}  # only today's earnings are stored, so past values would be wrong


def overview(db):
    rows = data.latest(db)
    history = [dict(r) for r in db.execute("SELECT trade_date AS date, level, rising, falling FROM market_daily ORDER BY trade_date")]
    today, before = history[-1], history[-2]
    # A stock that did not trade on the last day keeps its older price, which is not a move "today".
    traded = [r for r in rows if r["trade_date"] == today["date"] and r["return_1d"] is not None]
    ranked = sorted(traded, key=lambda r: r["return_1d"], reverse=True)
    sectors = defaultdict(list)
    for r in rows:
        sectors[r["sector"]].append(r)
    def average(items, key):
        values = [i[key] for i in items if i[key] is not None]
        return sum(values) / len(values) if values else None
    pick = lambda items: [{k: r[k] for k in ("symbol", "name", "close", "return_1d")} for r in items]
    return {
        "as_of": today["date"], "level": today["level"], "change": (today["level"] / before["level"] - 1) * 100,
        "rising": today["rising"], "falling": today["falling"], "total": len(rows),
        "unchanged": sum(1 for r in traded if r["return_1d"] == 0), "not_traded": len(rows) - len(traded),
        "above_200": sum(1 for r in rows if (r["gap_sma_200"] or 0) > 0),
        "with_200": sum(1 for r in rows if r["gap_sma_200"] is not None),
        "history": history,
        "gainers": pick([r for r in ranked if r["return_1d"] > 0][:5]),
        "losers": pick([r for r in reversed(ranked) if r["return_1d"] < 0][:5]),
        "active": sorted(({k: r[k] for k in ("symbol", "name", "volume_ratio")} for r in traded if r["volume_ratio"] is not None), key=lambda r: -r["volume_ratio"])[:5],
        "sectors": sorted(({"sector": s, "count": len(v), "return_1d": average(v, "return_1d"), "return_1m": average(v, "return_1m")}
                           for s, v in sectors.items()), key=lambda s: (s["return_1m"] is None, -(s["return_1m"] or 0))),
    }


def _max_drop(values):
    peak, worst = values[0], 0.0
    for v in values:
        peak = max(peak, v)
        worst = min(worst, v / peak - 1)
    return worst * 100


def backtest(db, rules):
    """Once a month, hold every stock that passed the rules, in equal amounts.

    The rules are read at one day's close and trades happen at the next day's close,
    so the test never uses information it would not have had.
    """
    days = [r[0] for r in db.execute("SELECT trade_date FROM market_daily ORDER BY trade_date")]
    index = {day: i for i, day in enumerate(days)}
    closes, features = defaultdict(dict), defaultdict(dict)
    for r in db.execute("""SELECT i.*, p.close, c.sector FROM indicators_daily i
                           JOIN prices_daily p USING (symbol, trade_date) JOIN companies c USING (symbol)"""):
        i = index[r["trade_date"]]
        closes[i][r["symbol"]] = r["close"]
        features[i][r["symbol"]] = dict(r)
    start = max([30] + [WARM_UP.get(r.metric, 0) for r in rules])
    if len(days) < start + 2 * REBALANCE_DAYS:
        raise HTTPException(400, "There is not enough price history to test these rules.")
    # On a day without a trade, a holding is worth its last price. Before a stock's first day it has none.
    known, last = [], {}
    for i in range(len(days)):
        last = {**last, **closes[i]}
        known.append(last)

    def simulate(choose):
        value, held, curve, counts = 100.0, {}, [], []  # held: symbol -> number of shares
        target = None
        for i in range(start, len(days)):
            if held:
                value = sum(n * known[i][s] for s, n in held.items())
            if target is not None:
                target = [s for s in target if s in closes[i]]  # a stock that did not trade cannot be bought
                new = {s: 1 / len(target) for s in target}
                old = {s: n * known[i][s] / value for s, n in held.items()}
                traded = sum(abs(new.get(s, 0) - old.get(s, 0)) for s in {*new, *old})
                value *= 1 - traded * COST
                held = {s: w * value / known[i][s] for s, w in new.items()}
                target = None
            if (i - start) % REBALANCE_DAYS == 0 and i + 1 < len(days):
                target = choose(list(features[i].values()))
                counts.append(len(target))
            curve.append(value)
        return curve, counts

    chosen = lambda rows: [m["symbol"] for m in screener.run([{"name": "", **r} for r in rows], rules)["matches"]]
    strategy, counts = simulate(chosen)
    everything, _ = simulate(lambda rows: [r["symbol"] for r in rows])
    return {
        "history": [{"date": days[start + i], "strategy": a, "everything": b} for i, (a, b) in enumerate(zip(strategy, everything))],
        "strategy": {"total": strategy[-1] - 100, "worst_drop": _max_drop(strategy)},
        "everything": {"total": everything[-1] - 100, "worst_drop": _max_drop(everything)},
        "rebalances": len(counts), "empty": counts.count(0), "average_held": sum(counts) / len(counts), "cost_pct": COST * 100,
    }


def status(db):
    one = lambda sql: db.execute(sql).fetchone()[0]
    days = one("SELECT COUNT(*) FROM market_daily")
    checks = [
        ("High and low prices make sense", one("SELECT COUNT(*) FROM prices_daily WHERE high < MAX(open, close, low) OR low > MIN(open, close)")),
        ("No price is zero or negative", one("SELECT COUNT(*) FROM prices_daily WHERE close <= 0")),
        ("No weekend dates", one("SELECT COUNT(*) FROM prices_daily WHERE strftime('%w', trade_date) IN ('0', '6')")),
        ("No missing days after a stock's first day", one(
            """SELECT COALESCE(SUM(expected - have), 0) FROM (SELECT COUNT(*) AS have,
               (SELECT COUNT(*) FROM market_daily m WHERE m.trade_date >= MIN(p.trade_date)) AS expected
               FROM prices_daily p GROUP BY symbol)""")),
        ("No jump larger than PSX's daily limit (a bonus or rights issue can cause one)", one(
            f"""SELECT COUNT(*) FROM (SELECT close, LAG(close) OVER (PARTITION BY symbol ORDER BY trade_date) AS before FROM prices_daily)
                WHERE ABS(close / before - 1) > {DAY_LIMIT} AND ABS(close - before) > 1.05""")),
        ("Every stock has the latest day's price", one(
            "SELECT COUNT(*) FROM companies WHERE symbol NOT IN (SELECT symbol FROM prices_daily WHERE trade_date = (SELECT MAX(trade_date) FROM market_daily))")),
    ]
    return {
        "counts": {"Companies": one("SELECT COUNT(*) FROM companies"), "Trading days": days,
                   "Daily prices": one("SELECT COUNT(*) FROM prices_daily"), "Headlines": one("SELECT COUNT(*) FROM news_items"),
                   "Headlines tagged by AI": sum(1 for n in data.news(db) if n["tagged_by"] == "ai"), "Saved AI summaries": one("SELECT COUNT(DISTINCT symbol) FROM ai_outputs")},
        "checks": [{"name": name, "problems": count} for name, count in checks],
    }
