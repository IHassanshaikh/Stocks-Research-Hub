"""API and web page. Run: python -m uvicorn app.main:app"""
import json
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import ai, analysis, auth, data, guard, live, llm, market, screener

SIM_DISCLAIMER = ("Simulated data about fictional companies. For information and education only. "
                  "Not financial advice.")
LIVE_DISCLAIMER = ("Algorithmic analysis on live market data & public news feeds. "
                   "For information and education only. Not licensed financial advice.")


def _disclaimer():
    return LIVE_DISCLAIMER if live.read_meta().get("mode") == "live" else SIM_DISCLAIMER


@asynccontextmanager
async def lifespan(_):
    data.prepare()
    yield


app = FastAPI(title="PSX Research Hub", lifespan=lifespan)
ai_limit = auth.Limiter(15, 60, "That is a lot of AI requests. Wait a minute and try again.")


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-cache"  # always check for a newer page after an update
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'self'"
                                                   if not request.url.path.startswith(("/docs", "/redoc")) else "frame-ancestors 'self'")
    return response


def get_db():
    db = data.connect()
    try:
        yield db
    finally:
        db.close()


def get_stock(symbol: str, db=Depends(get_db)):
    row = data.latest(db, symbol.upper())
    if row is None:
        raise HTTPException(404, "That stock was not found.")
    return row


def get_user(request: Request, db=Depends(get_db)):
    user = auth.find_user(db, request)
    if user is None:
        raise HTTPException(401, "Log in to use this.")
    return user


def limit_ai(request: Request):
    ai_limit.check(request.client.host if request.client else "")


class ScreenRequest(BaseModel):
    rules: list[screener.Rule] = Field(max_length=12)


class SavedScreen(ScreenRequest):
    name: str = Field(min_length=1, max_length=60)


class TextRequest(BaseModel):
    text: str = Field(min_length=1, max_length=300)


class Question(TextRequest):
    earlier: list[str] = Field(default=[], max_length=4)


class Credentials(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


class Note(BaseModel):
    note: str = Field(default="", max_length=500)


class Alert(BaseModel):
    symbol: str
    rule: screener.Rule


# ---------- market and research ----------

@app.get("/api/meta")
def meta():
    lm = live.read_meta()
    return {"as_of": lm.get("as_of") or data.AS_OF.isoformat(), "source": lm.get("source") or data.SOURCE,
            "mode": lm.get("mode", "simulated"), "last_synced": lm.get("last_synced"),
            "disclaimer": _disclaimer(), "sectors": screener.SECTORS,
            "metrics": [{"key": k, "label": v[0], "unit": v[1]} for k, v in screener.METRICS.items()],
            "not_testable": sorted(market.NOT_TESTABLE),
            "presets": [{**p, "rules": [screener.Rule(metric=m, op=o, value=v) for m, o, v in p["rules"]]} for p in screener.PRESETS]}


@app.get("/api/live/status")
def live_status():
    return live.read_meta()


@app.post("/api/live/sync")
def live_sync():
    try:
        return live.sync_live_data()
    except Exception as exc:
        raise HTTPException(502, str(exc))


@app.post("/api/live/quotes")
def live_quotes():
    try:
        return live.refresh_live_quotes()
    except Exception as exc:
        raise HTTPException(502, str(exc))


def _all_signals(db):
    rows = data.latest(db)
    all_news = data.news(db)
    news_by_sym = {}
    for n in all_news:
        news_by_sym.setdefault(n["symbol"], []).append(n)
    results = []
    for row in rows:
        hist = data.history(db, row["symbol"])
        results.append(analysis.analyze_stock(row, hist, news_by_sym.get(row["symbol"], [])))
    results.sort(key=lambda x: -x["score"])
    counts = {"Strong Buy": 0, "Buy": 0, "Hold": 0, "Sell": 0, "Strong Sell": 0}
    for r in results:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    lm = live.read_meta()
    return {"as_of": lm.get("as_of") or (rows[0]["trade_date"] if rows else data.AS_OF.isoformat()),
            "mode": lm.get("mode", "simulated"), "source": lm.get("source", data.SOURCE),
            "summary": counts, "total": len(results), "signals": results, "disclaimer": _disclaimer()}


@app.get("/api/signals")
def signals(db=Depends(get_db)):
    return _all_signals(db)


@app.get("/api/stocks/{symbol}/analysis")
def stock_analysis(row=Depends(get_stock), db=Depends(get_db)):
    hist = data.history(db, row["symbol"])
    n_items = data.news(db, row["symbol"])
    return {**analysis.analyze_stock(row, hist, n_items), "disclaimer": _disclaimer()}


@app.get("/api/overview")
def overview(db=Depends(get_db)):
    lm = live.read_meta()
    return {**market.overview(db), "mode": lm.get("mode", "simulated"), "source": lm.get("source", data.SOURCE),
            "news": data.news(db)[:8]}


@app.get("/api/stocks")
def stocks(db=Depends(get_db)):
    closes = data.recent_closes(db)
    return [{**row, "recent": closes[row["symbol"]]} for row in data.latest(db)]


@app.get("/api/stocks/{symbol}")
def stock(row=Depends(get_stock), db=Depends(get_db)):
    facts, missing = guard.build_facts(row)
    lm = live.read_meta()
    peers = [r for r in data.latest(db) if r["sector"] == row["sector"] and r["symbol"] != row["symbol"]]
    return {"symbol": row["symbol"], "name": row["name"], "sector": row["sector"], "as_of": row["trade_date"],
            "facts": facts, "missing": list(missing.values()), "history": data.history(db, row["symbol"]),
            "news": data.news(db, row["symbol"]), "peers": peers,
            "source": lm.get("source", data.SOURCE), "disclaimer": _disclaimer()}


@app.get("/api/stocks/{symbol}/summary", dependencies=[Depends(limit_ai)])
def summary(row=Depends(get_stock), db=Depends(get_db)):
    return {**ai.stock_summary(db, row, data.news(db, row["symbol"])), "disclaimer": _disclaimer()}


@app.post("/api/stocks/{symbol}/guard")
def try_guard(request: TextRequest, row=Depends(get_stock)):
    """Run the real guard on any text, so people can try to get a number past it."""
    facts, _ = guard.build_facts(row)
    problems = guard.check(request.text, facts)
    return {"allowed": not problems, "problems": problems, "parts": [] if problems else guard.fill(request.text, facts)}


@app.get("/api/compare")
def compare(symbols: str = Query(max_length=60), db=Depends(get_db)):
    wanted = list(dict.fromkeys(s for s in symbols.upper().split(",") if s))
    if not 2 <= len(wanted) <= 4:
        raise HTTPException(400, "Choose between two and four stocks.")
    return {"stocks": [{**get_stock(s, db), "history": [{"date": h["date"], "close": h["close"]} for h in data.history(db, s)]} for s in wanted]}


@app.post("/api/screen")
def screen(request: ScreenRequest, db=Depends(get_db)):
    return {**screener.run(data.latest(db), request.rules), "as_of": live.read_meta().get("as_of") or data.AS_OF.isoformat(), "disclaimer": _disclaimer()}


@app.post("/api/screen/parse", dependencies=[Depends(limit_ai)])
def parse(request: TextRequest):
    return ai.parse_screen(request.text)


@app.post("/api/backtest")
def backtest(request: ScreenRequest, db=Depends(get_db)):
    if not request.rules:
        raise HTTPException(400, "Add at least one rule to test.")
    if any(r.metric in market.NOT_TESTABLE for r in request.rules):
        raise HTTPException(400, "P/E and dividend yield can't be tested, because only today's earnings and dividends are stored. Remove those rules.")
    return {**market.backtest(db, request.rules), "disclaimer": _disclaimer()}


@app.get("/api/news")
def news(db=Depends(get_db)):
    return data.news(db)


@app.post("/api/news/tag", dependencies=[Depends(limit_ai)])
def tag(db=Depends(get_db)):
    return ai.tag_news(db, data.news(db))


@app.post("/api/news/tag-rules")
def tag_rules(db=Depends(get_db)):
    items = data.news(db)
    todo = [n for n in items if not n["sentiment"]]
    with db:
        for n in todo:
            sent, reason = analysis.classify_headline(n["headline"])
            db.execute("INSERT OR REPLACE INTO news_tags VALUES (?,?,?,?,?)",
                       (n["symbol"], n["headline"], sent, reason, "rules-lexicon"))
    return {"tagged": len(todo), "left": 0}


@app.post("/api/assistant", dependencies=[Depends(limit_ai)])
def assistant(request: Question, db=Depends(get_db)):
    res = ai.assistant(data.latest(db), request.text, [q[:300] for q in request.earlier])
    if res.get("status") == "unavailable":
        # Smart local algorithmic fallback so Assistant always works without an AI key!
        return _algo_assistant(db, request.text)
    return res


def _algo_assistant(db, question: str):
    q = question.lower()
    sig_data = _all_signals(db)["signals"]
    by_sym = {s["symbol"]: s for s in sig_data}
    lines = []
    stocks_out = []

    if any(k in q for k in ("buy", "best", "top", "pick", "strongest", "recommend", "invest")):
        buys = [s for s in sig_data if s["verdict"] in ("Strong Buy", "Buy")][:5] or sig_data[:5]
        lines.append("Top algorithmic signals right now (based on trend, momentum, ROI, risk & news):")
        for s in buys:
            lines.append(f"• {s['name']} ({s['symbol']}) — {s['verdict']} (Score {s['score']:+.0f}, {s['confidence']}% conf): {s['top_reason']}")
            stocks_out.append({"symbol": s["symbol"], "name": s["name"]})
    elif any(k in q for k in ("sell", "avoid", "weak", "worst", "fall", "drop", "risk")):
        sells = sorted(sig_data, key=lambda x: x["score"])[:5]
        lines.append("Weakest algorithmic signals / caution candidates right now:")
        for s in sells:
            lines.append(f"• {s['name']} ({s['symbol']}) — {s['verdict']} (Score {s['score']:+.0f}, {s['confidence']}% conf): {s['top_reason']}")
            stocks_out.append({"symbol": s["symbol"], "name": s["name"]})
    else:
        matched = [s for s in sig_data if s["symbol"].lower() in q or s["name"].lower().split()[0] in q][:4]
        if matched:
            for s in matched:
                lines.append(
                    f"• {s['name']} ({s['symbol']}): {s['verdict']} (Score {s['score']:+.0f}/100, Trend: {s['trend']}). "
                    f"Close Rs {s['close']:,.2f}, Target Rs {s['levels']['target_1']:,.2f}, Stop Rs {s['levels']['stop_loss']:,.2f}. "
                    f"{s['top_reason']}"
                )
                stocks_out.append({"symbol": s["symbol"], "name": s["name"]})
        else:
            lines.append(f"Scanned {len(sig_data)} stocks. Top 3 by composite algorithmic score:")
            for s in sig_data[:3]:
                lines.append(f"• {s['name']} ({s['symbol']}) — {s['verdict']} (Score {s['score']:+.0f}): {s['top_reason']}")
                stocks_out.append({"symbol": s["symbol"], "name": s["name"]})
            lines.append("Tip: Ask 'which stocks to buy?', 'which stocks to sell?', or name a stock symbol like OGDC or LUCK.")

    return {
        "status": "ok",
        "model": "Algorithmic Engine (local)",
        "left_out": 0,
        "paragraphs": [[{"text": line}] for line in lines],
        "stocks": stocks_out[:6],
    }


@app.get("/api/status")
def status(db=Depends(get_db)):
    lm = live.read_meta()
    return {**market.status(db), "as_of": lm.get("as_of") or data.AS_OF.isoformat(),
            "source": lm.get("source") or data.SOURCE, "mode": lm.get("mode", "simulated"),
            "last_synced": lm.get("last_synced"),
            "ai": {"provider": llm.NAMES[llm.provider()], "summary_model": llm.model("summary"), "fast_model": llm.model("screen")}}


# ---------- accounts ----------

@app.post("/api/signup")
def signup(body: Credentials, request: Request, response: Response, db=Depends(get_db)):
    auth.login_limit.check(request.client.host)
    auth.start_session(db, auth.sign_up(db, body.email, body.password), response, request.url.scheme == "https")
    return {"email": body.email.strip().lower()}


@app.post("/api/login")
def login(body: Credentials, request: Request, response: Response, db=Depends(get_db)):
    auth.login_limit.check(request.client.host)
    auth.start_session(db, auth.log_in(db, body.email, body.password), response, request.url.scheme == "https")
    return {"email": body.email.strip().lower()}


@app.post("/api/logout")
def logout(request: Request, response: Response, db=Depends(get_db)):
    auth.end_session(db, request, response)
    return {}


@app.get("/api/me")
def me(request: Request, db=Depends(get_db)):
    user = auth.find_user(db, request)
    return {"email": user["email"] if user else None}


@app.delete("/api/me")
def delete_me(response: Response, user=Depends(get_user), db=Depends(get_db)):
    with db:  # saved items and sessions are removed with the account
        db.execute("DELETE FROM users WHERE id = ?", (user["id"],))
    response.delete_cookie(auth.COOKIE)
    return {}


# ---------- saved by each user ----------

@app.get("/api/watchlist")
def watchlist(user=Depends(get_user), db=Depends(get_db)):
    notes = dict(db.execute("SELECT symbol, note FROM watchlist WHERE user_id = ?", (user["id"],)).fetchall())
    closes = data.recent_closes(db)
    return [{**r, "note": notes[r["symbol"]], "recent": closes[r["symbol"]]} for r in data.latest(db) if r["symbol"] in notes]


@app.put("/api/watchlist/{symbol}")
def watch(body: Note, row=Depends(get_stock), user=Depends(get_user), db=Depends(get_db)):
    with db:
        db.execute("INSERT INTO watchlist VALUES (?,?,?) ON CONFLICT DO UPDATE SET note = excluded.note", (user["id"], row["symbol"], body.note))
    return {}


@app.delete("/api/watchlist/{symbol}")
def unwatch(symbol: str, user=Depends(get_user), db=Depends(get_db)):
    with db:
        db.execute("DELETE FROM watchlist WHERE user_id = ? AND symbol = ?", (user["id"], symbol.upper()))
    return {}


@app.get("/api/screens")
def saved_screens(user=Depends(get_user), db=Depends(get_db)):
    rows, out = data.latest(db), []
    for s in db.execute("SELECT id, name, rules FROM saved_screens WHERE user_id = ? ORDER BY id DESC", (user["id"],)):
        rules = [screener.Rule(**r) for r in json.loads(s["rules"])]
        out.append({"id": s["id"], "name": s["name"], "rules": rules, "matches": len(screener.run(rows, rules)["matches"])})
    return out


@app.post("/api/screens")
def save_screen(body: SavedScreen, user=Depends(get_user), db=Depends(get_db)):
    if not body.rules:
        raise HTTPException(400, "Add at least one rule before saving.")
    with db:
        new = db.execute("INSERT INTO saved_screens (user_id, name, rules) VALUES (?,?,?)",
                         (user["id"], body.name.strip() or "My screen", json.dumps([r.model_dump() for r in body.rules]))).lastrowid
    return {"id": new}


@app.delete("/api/screens/{screen_id}")
def delete_screen(screen_id: int, user=Depends(get_user), db=Depends(get_db)):
    with db:
        db.execute("DELETE FROM saved_screens WHERE id = ? AND user_id = ?", (screen_id, user["id"]))
    return {}


@app.get("/api/alerts")
def alerts(user=Depends(get_user), db=Depends(get_db)):
    rows, out = {r["symbol"]: r for r in data.latest(db)}, []
    for a in db.execute("SELECT id, symbol, metric, op, value FROM alerts WHERE user_id = ? ORDER BY id DESC", (user["id"],)):
        row = rows.get(a["symbol"])
        actual = row[a["metric"]] if row else None
        met = None if actual is None else actual > a["value"] if a["op"] == "above" else actual < a["value"]
        out.append({**dict(a), "name": row["name"] if row else a["symbol"], "actual": actual, "met": met})
    return out


@app.post("/api/alerts")
def add_alert(body: Alert, user=Depends(get_user), db=Depends(get_db)):
    if body.rule.metric == "sector":
        raise HTTPException(400, "Choose a number to watch.")
    row = get_stock(body.symbol, db)
    with db:
        db.execute("INSERT INTO alerts (user_id, symbol, metric, op, value) VALUES (?,?,?,?,?)",
                   (user["id"], row["symbol"], body.rule.metric, body.rule.op, body.rule.value))
    return {}


@app.delete("/api/alerts/{alert_id}")
def delete_alert(alert_id: int, user=Depends(get_user), db=Depends(get_db)):
    with db:
        db.execute("DELETE FROM alerts WHERE id = ? AND user_id = ?", (alert_id, user["id"]))
    return {}


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True))
