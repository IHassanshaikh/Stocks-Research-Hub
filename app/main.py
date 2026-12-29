"""API and web page. Run: python -m uvicorn app.main:app"""
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Path as InPath, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AfterValidator, BaseModel, Field

from . import ai, analysis, auth, data, guard, live, llm, market, rules_assistant, screener

SIM_DISCLAIMER = ("Simulated data about fictional companies. For information and education only. "
                  "Not financial advice.")
LIVE_DISCLAIMER = ("Rule-based analysis of delayed PSX prices and public news feeds. "
                   "For information and education only. Not licensed financial advice.")
SAVED_LIMIT = 200  # saved screens, or alerts, for each user


def _disclaimer(info):
    return LIVE_DISCLAIMER if info["mode"] == "live" else SIM_DISCLAIMER


@asynccontextmanager
async def lifespan(_):
    live.start()
    yield


app = FastAPI(title="PSX Research Hub", lifespan=lifespan)
ai_limit = auth.Limiter(15, 60, "That is a lot of AI requests. Wait a minute and try again.")


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    is_api = request.url.path.startswith("/api/")
    # Pages are always checked for a newer version; answers from the API are never stored.
    response.headers["Cache-Control"] = "no-store" if is_api else "no-cache"
    info = getattr(request.state, "info", None)
    if info:  # lets the page show what this very answer was based on
        response.headers["X-Data-Mode"] = info["mode"]
        response.headers["X-Data-As-Of"] = info["as_of"]
        response.headers["X-Data-Synced"] = info["last_synced"] or ""
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'self'; base-uri 'none'; form-action 'self'"
                                                   if not request.url.path.startswith(("/docs", "/redoc")) else "frame-ancestors 'self'")
    return response


@app.exception_handler(RequestValidationError)
def invalid(_, error):
    """Say what is wrong without repeating the input: it can be a password, or not be valid JSON."""
    return JSONResponse({"detail": [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in error.errors()]}, 422)


def get_db(request: Request):
    live.ensure_real_data()
    db = data.connect()
    try:
        request.state.info = live.public_meta(db)
        yield db
    finally:
        db.close()


def get_info(request: Request, _=Depends(get_db)):
    """Where the data behind this answer comes from."""
    return request.state.info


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
    ai_limit.check(auth.client_key(request))


def _readable(text):
    try:
        text.encode()
    except UnicodeEncodeError:
        raise ValueError("Contains characters that cannot be read") from None
    return text


Text = Annotated[str, AfterValidator(_readable)]
RowId = Annotated[int, InPath(ge=1, le=2**63 - 1)]


class ScreenRequest(BaseModel):
    rules: list[screener.Rule] = Field(max_length=12)


class SavedScreen(ScreenRequest):
    name: Text = Field(min_length=1, max_length=60)


class TextRequest(BaseModel):
    text: Text = Field(min_length=1, max_length=300)


class Question(TextRequest):
    earlier: list[Text] = Field(default=[], max_length=4)


class Credentials(BaseModel):
    email: Text = Field(max_length=200)
    password: Text = Field(max_length=200)


class Note(BaseModel):
    note: Text = Field(default="", max_length=500)


class Alert(BaseModel):
    symbol: Text = Field(max_length=20)
    rule: screener.Rule


# ---------- market and research ----------

@app.get("/api/meta")
def meta(info=Depends(get_info)):
    return {**_origin(info), "disclaimer": _disclaimer(info), "sectors": screener.SECTORS,
            "metrics": [{"key": k, "label": v[0], "unit": v[1]} for k, v in screener.METRICS.items()],
            "not_testable": sorted(market.NOT_TESTABLE),
            "presets": [{**p, "rules": [screener.Rule(metric=m, op=o, value=v) for m, o, v in p["rules"]]} for p in screener.PRESETS]}


@app.get("/api/live/status")
def live_status(info=Depends(get_info)):
    return info


@app.post("/api/live/sync")
def live_sync():
    try:
        return live.update("full")
    except live.SyncFailed as error:
        raise HTTPException(502, str(error)) from None


@app.post("/api/live/quotes")
def live_quotes():
    try:
        return live.update("quotes")
    except live.SyncFailed as error:
        raise HTTPException(502, str(error)) from None


def _origin(info):
    return {k: info[k] for k in ("mode", "source", "as_of", "last_synced", "delayed", "days_behind", "stale", "live_error", "storage")}


def _all_signals(db, info):
    # The dashboard, the signals page and the assistant all need this, and it reads every price,
    # so the result is kept until the prices or the headline tags change.
    global _signals_cache
    tags = tuple(db.execute("SELECT COUNT(*), SUM(model = ?) FROM news_tags", (data.RULES_MODEL,)).fetchone())
    key = (str(data.DB_PATH), info["mode"], info["last_synced"], Path(data.DB_PATH).stat().st_mtime_ns, tags)
    if _signals_cache[0] != key:
        _signals_cache = (key, _work_out_signals(db))
    counts, results = _signals_cache[1]
    return {**_origin(info), "summary": counts, "total": len(results), "signals": results, "disclaimer": _disclaimer(info)}


_signals_cache = (None, None)


def _work_out_signals(db):
    rows = data.latest(db)
    all_news = data.news(db)
    news_by_sym = {}
    for n in all_news:
        if n["symbol"]:
            news_by_sym.setdefault(n["symbol"], []).append(n)
    results = []
    for row in rows:
        hist = data.history(db, row["symbol"])
        results.append(analysis.analyze_stock(row, hist, news_by_sym.get(row["symbol"], [])))
    results.sort(key=lambda x: -x["score"])
    counts = {"Strong Buy": 0, "Buy": 0, "Hold": 0, "Sell": 0, "Strong Sell": 0}
    for r in results:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    return counts, results


@app.get("/api/signals")
def signals(db=Depends(get_db), info=Depends(get_info)):
    return _all_signals(db, info)


@app.get("/api/stocks/{symbol}/analysis")
def stock_analysis(row=Depends(get_stock), db=Depends(get_db), info=Depends(get_info)):
    hist = data.history(db, row["symbol"])
    n_items = data.news(db, row["symbol"])
    return {**analysis.analyze_stock(row, hist, n_items), "disclaimer": _disclaimer(info)}


@app.get("/api/overview")
def overview(db=Depends(get_db), info=Depends(get_info)):
    return {**_origin(info), **market.overview(db), "news": data.news(db)[:8]}


@app.get("/api/stocks")
def stocks(db=Depends(get_db)):
    closes = data.recent_closes(db)
    return [{**row, "recent": closes.get(row["symbol"], [])} for row in data.latest(db)]


@app.get("/api/stocks/{symbol}")
def stock(row=Depends(get_stock), db=Depends(get_db), info=Depends(get_info)):
    facts, missing = guard.build_facts(row)
    peers = [r for r in data.latest(db) if r["sector"] == row["sector"] and r["symbol"] != row["symbol"]]
    return {"symbol": row["symbol"], "name": row["name"], "sector": row["sector"], "as_of": row["trade_date"],
            "facts": facts, "missing": list(missing.values()), "history": data.history(db, row["symbol"]),
            "news": data.news(db, row["symbol"]), "peers": peers,
            "mode": info["mode"], "source": info["source"], "disclaimer": _disclaimer(info)}


@app.get("/api/stocks/{symbol}/summary", dependencies=[Depends(limit_ai)])
def summary(row=Depends(get_stock), db=Depends(get_db), info=Depends(get_info)):
    return {**ai.stock_summary(db, row, data.news(db, row["symbol"])), "disclaimer": _disclaimer(info)}


@app.post("/api/stocks/{symbol}/guard")
def try_guard(request: TextRequest, row=Depends(get_stock)):
    """Run the real guard on any text, so people can try to get a number past it."""
    facts, _ = guard.build_facts(row)
    problems = guard.check(request.text, facts)
    return {"allowed": not problems, "problems": problems, "parts": [] if problems else guard.fill(request.text, facts)}


@app.get("/api/compare")
def compare(symbols: str = Query(max_length=60), db=Depends(get_db)):
    wanted = list(dict.fromkeys(s.strip() for s in symbols.upper().split(",") if s.strip()))
    if not 2 <= len(wanted) <= 4:
        raise HTTPException(400, "Choose between two and four stocks.")
    return {"stocks": [{**get_stock(s, db), "history": [{"date": h["date"], "close": h["close"]} for h in data.history(db, s)]} for s in wanted]}


@app.post("/api/screen")
def screen(request: ScreenRequest, db=Depends(get_db), info=Depends(get_info)):
    return {**screener.run(data.latest(db), request.rules), **_origin(info), "disclaimer": _disclaimer(info)}


@app.post("/api/screen/parse", dependencies=[Depends(limit_ai)])
def parse(request: TextRequest):
    return ai.parse_screen(request.text)


@app.post("/api/backtest")
def backtest(request: ScreenRequest, db=Depends(get_db), info=Depends(get_info)):
    if not request.rules:
        raise HTTPException(400, "Add at least one rule to test.")
    if any(r.metric in market.NOT_TESTABLE for r in request.rules):
        raise HTTPException(400, "P/E and dividend yield can't be tested, because only today's earnings and dividends are stored. Remove those rules.")
    return {**market.backtest(db, request.rules), "mode": info["mode"], "disclaimer": _disclaimer(info)}


@app.get("/api/news")
def news(db=Depends(get_db)):
    return data.news(db)


@app.post("/api/news/tag", dependencies=[Depends(limit_ai)])
def tag(db=Depends(get_db)):
    return ai.tag_news(db, data.news(db))


@app.post("/api/news/tag-rules")
def tag_rules(db=Depends(get_db)):
    return {"tagged": live.tag_by_rules(db), "left": 0}


@app.post("/api/assistant", dependencies=[Depends(limit_ai)])
def assistant(request: Question, db=Depends(get_db), info=Depends(get_info)):
    note = None
    if not rules_assistant.about_signals(request.text):
        result = ai.assistant(data.latest(db), request.text, [q[:300] for q in request.earlier], real=info["mode"] == "live")
        if result["status"] != "unavailable":
            return result
        note = result["note"]  # the page says that rules answered, and why
    signals = _all_signals(db, info)["signals"]
    return {**rules_assistant.answer(signals, market.overview(db)["sectors"], request.text), "note": note}


@app.get("/api/status")
def status(db=Depends(get_db), info=Depends(get_info)):
    return {**market.status(db), **_origin(info),
            "not_updated": [f["symbol"] for f in info["stocks_failed"]], "news_errors": info["news_errors"],
            "split_adjusted": sorted(info.get("split_adjusted", {})),
            "ai": {"provider": llm.NAMES[llm.provider()], "summary_model": llm.model("summary"), "fast_model": llm.model("screen")}}


# ---------- accounts ----------

@app.post("/api/signup")
def signup(body: Credentials, request: Request, response: Response, db=Depends(get_db)):
    auth.login_limit.check(auth.client_key(request))
    auth.start_session(db, auth.sign_up(db, body.email, body.password), response, auth.is_https(request))
    return {"email": body.email.strip().lower()}


@app.post("/api/login")
def login(body: Credentials, request: Request, response: Response, db=Depends(get_db)):
    auth.login_limit.check(auth.client_key(request))
    auth.start_session(db, auth.log_in(db, body.email, body.password), response, auth.is_https(request))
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
    return [{**r, "note": notes[r["symbol"]], "recent": closes.get(r["symbol"], [])} for r in data.latest(db) if r["symbol"] in notes]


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


def _room(db, table, user):
    if db.execute(f"SELECT COUNT(*) FROM {table} WHERE user_id = ?", (user["id"],)).fetchone()[0] >= SAVED_LIMIT:
        raise HTTPException(400, f"You have {SAVED_LIMIT} saved already. Delete one first.")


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
    _room(db, "saved_screens", user)
    with db:
        new = db.execute("INSERT INTO saved_screens (user_id, name, rules) VALUES (?,?,?)",
                         (user["id"], body.name.strip() or "My screen", json.dumps([r.model_dump() for r in body.rules]))).lastrowid
    return {"id": new}


@app.delete("/api/screens/{screen_id}")
def delete_screen(screen_id: RowId, user=Depends(get_user), db=Depends(get_db)):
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
    _room(db, "alerts", user)
    with db:
        db.execute("INSERT INTO alerts (user_id, symbol, metric, op, value) VALUES (?,?,?,?,?)",
                   (user["id"], row["symbol"], body.rule.metric, body.rule.op, body.rule.value))
    return {}


@app.delete("/api/alerts/{alert_id}")
def delete_alert(alert_id: RowId, user=Depends(get_user), db=Depends(get_db)):
    with db:
        db.execute("DELETE FROM alerts WHERE id = ? AND user_id = ?", (alert_id, user["id"]))
    return {}


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True))
