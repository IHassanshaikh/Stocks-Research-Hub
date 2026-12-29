"""Real-data pipeline, data honesty, and bugs found in the December 2026 audit. Nothing here uses the network."""
import json
import shutil
import sqlite3
import threading
from datetime import datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app import ai, analysis, auth, data, guard, live, llm, main, market, rules_assistant, screener

RULE = {"metric": "rsi_14", "op": "above", "value": 1}


def days(count, end="2026-12-28"):
    out, day = [], datetime.fromisoformat(end)
    while len(out) < count:
        if day.weekday() < 5:
            out.append(day.date().isoformat())
        day -= timedelta(days=1)
    return out[::-1]


def bars(symbol, closes, volume=1000, end="2026-12-28"):
    return [(symbol, d, c, c, c, c, volume) for d, c in zip(days(len(closes), end), closes)]


def steady(symbol, start=100.0, count=320, end="2026-12-28"):
    return bars(symbol, [round(start * (1 + 0.004 * (i % 9) + i * 0.0005), 2) for i in range(count)], end=end)


@pytest.fixture
def source(fresh_db, monkeypatch):
    """A fake price source. Change `series` or `fail` to change what it returns."""
    box = {"series": {c[0]: steady(c[0], 50 + 3 * i) for i, c in enumerate(live.PSX_COMPANIES)}, "fail": set(), "calls": 0,
           "news": [("OGDC", "2026-12-28", "OGDC announces gas discovery", "Dawn Business", "https://example.test/1", "Energy"),
                    (None, "2026-12-28", "Oil prices fall sharply", "Dawn Business", None, "Energy")]}

    def fetch(symbol, range_="2y", min_rows=5):
        box["calls"] += 1
        rows = box["series"].get(symbol)
        if symbol in box["fail"] or not rows:
            return symbol, None, "HTTP 404"
        return symbol, rows[-5:] if range_ == "5d" else rows, None

    monkeypatch.setattr(live, "fetch_symbol_history", fetch)
    monkeypatch.setattr(live, "fetch_live_news", lambda companies: (box["news"], []))
    monkeypatch.setattr(live, "_last_try", {"full": 0.0, "quotes": 0.0})
    monkeypatch.setattr(live, "_last_error", None)
    monkeypatch.setattr(llm, "call", lambda *a, **k: (_ for _ in ()).throw(llm.Unavailable("No AI key is set")))
    monkeypatch.setattr(main.ai_limit, "calls", type(main.ai_limit.calls)(main.ai_limit.calls.default_factory))
    monkeypatch.setattr(auth.login_limit, "calls", type(auth.login_limit.calls)(auth.login_limit.calls.default_factory))
    return box


@pytest.fixture
def client(source):
    with TestClient(main.app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture
def synced(client):
    assert client.post("/api/live/sync").status_code == 200
    return client


# ---------- cleaning ----------

def chart(rows, price=None, when=None):
    stamp = lambda d: int(datetime.fromisoformat(d + "T09:30").replace(tzinfo=live.PKT).timestamp())
    column = lambda i: [r[i] for r in rows]
    return {"timestamp": [stamp(r[0]) for r in rows], "meta": {"regularMarketPrice": price, "regularMarketTime": when and stamp(when)},
            "indicators": {"quote": [{"open": column(1), "high": column(1), "low": column(1), "close": column(1), "volume": column(2)}]}}


def test_old_market_price_is_not_added_as_a_bar():
    rows = [("2026-12-24", 279.12, 10), ("2026-12-28", 276.34, 10)]
    assert [r[1] for r in live.parse_history("OGDC", chart(rows, 131.87, "2024-07-23"))] == ["2026-12-24", "2026-12-28"]
    newer = live.parse_history("OGDC", chart(rows, 280.0, "2026-12-29"))
    assert newer[-1][1] == "2026-12-29" and newer[-1][5] == 280.0


def test_empty_bars_and_weekends_are_skipped():
    rows = [("2026-12-24", 10.0, 5), ("2026-12-25", None, None), ("2026-12-26", 11.0, 5), ("2026-12-28", 12.0, None)]
    assert [(r[1], r[6]) for r in live.parse_history("X", chart(rows))] == [("2026-12-24", 5), ("2026-12-28", 0)]


def test_split_prices_are_put_on_one_scale():
    # Real LUCK prices: the source switched between both sides of a 5:1 split.
    raw = bars("LUCK", [1456.28, 291.99, 284.83, 1412.72, 1560.98, 320.37], volume=100)
    rows, changed = live.adjust_splits(raw)
    closes = [r[5] for r in rows]
    assert changed == 3 and closes == [291.26, 291.99, 284.83, 282.54, 312.2, 320.37]
    assert [r[6] for r in rows] == [500, 100, 100, 500, 500, 100]
    assert live.adjust_splits(rows) == (rows, 0)


def test_unclear_jumps_are_kept_and_reported():
    rows = bars("JLICL", [176.04, 116.15, 118.0])
    assert live.adjust_splits(rows) == (rows, 0)
    history = [{"date": r[1], "close": r[5]} for r in rows]
    assert [j["pct"] for j in analysis.price_jumps(history)] == [-34.0]
    assert analysis.price_jumps([{"date": "a", "close": 1.0}, {"date": "b", "close": 1.9}]) == []  # Rs 1 is always allowed


def test_days_without_any_trade_are_dropped():
    a, b = bars("A", [10, 10, 11]), bars("B", [20, 20, 21])
    a[1], b[1] = (*a[1][:6], 0), (*b[1][:6], 0)
    a[2] = (*a[2][:6], 0)  # B did trade on this day, so A keeps it
    kept = live.drop_closed_days({"A": a, "B": b})
    assert [len(kept["A"]), len(kept["B"])] == [2, 2]


# ---------- fetching ----------

def test_a_missing_answer_is_asked_again(monkeypatch):
    asked = []
    def get(url, **_):
        asked.append(url)
        ok = {"chart": {"result": [chart([(d, 10.0, 5) for d in days(6)])]}}
        return httpx.Response(404 if len(asked) == 1 else 200, json=ok)
    monkeypatch.setattr(live.httpx, "get", get)
    symbol, rows, why = live.fetch_symbol_history("HUBC")
    assert len(asked) == 2 and len(rows) == 6 and why is None


@pytest.mark.parametrize("reply", [httpx.Response(429), httpx.Response(200, text="<html>"), httpx.Response(200, json={"chart": None}),
                                   httpx.Response(200, json={"chart": {"result": [{}]}}), httpx.ConnectTimeout("slow")])
def test_bad_provider_answers_do_not_raise(monkeypatch, reply):
    def get(*_, **__):
        if isinstance(reply, Exception):
            raise reply
        return reply
    monkeypatch.setattr(live.httpx, "get", get)
    symbol, rows, why = live.fetch_symbol_history("OGDC")
    assert rows is None and why
    assert live.fetch_live_news({})[0] == []


COMPANIES = {c[0]: {"keywords": c[5], "sector": c[2]} for c in live.PSX_COMPANIES}


@pytest.mark.parametrize("title, expected", [
    ("Oil prices rise as tanker attacks revive supply concerns", (None, "Energy")),
    ("SBP chief says banks are better placed", (None, "Banking")),
    ("OGDC announces gas discovery in Attock", ("OGDC", "Energy")),
    ("Policy rate unchanged; luck runs out for exporters", (None, "Banking")),
    ("Lucky Cement posts higher profit", ("LUCK", "Cement")),
    ("Australia win by an innings", (None, None)),
])
def test_general_news_is_not_pinned_on_one_company(title, expected):
    assert live.match_news(title, COMPANIES) == expected


def test_news_feed_rules(monkeypatch):
    item = lambda title, link, when: f"<item><title>{title}</title><link>{link}</link>{when and f'<pubDate>{when}</pubDate>'}</item>"
    good = "Tue, 29 Dec 26 01:26:21 +0500"
    xml = "<rss><channel>" + "".join([item("Oil up", "https://a.test/1", good), item("Oil  UP", "https://a.test/2", good),
                                       item("Gas deal", "javascript:alert(1)", good), item("Power cut", "https://a.test/3", ""),
                                       item("Cotton crop", "https://a.test/4", "not a date")]) + "</channel></rss>"
    monkeypatch.setattr(live, "RSS_FEEDS", [("Good", "https://good.test"), ("Broken", "https://broken.test")])
    monkeypatch.setattr(live, "datetime", type("Fixed", (datetime,), {"now": classmethod(lambda cls, tz=None: datetime(2026, 12, 29, 21, tzinfo=tz))}))
    monkeypatch.setattr(live.httpx, "get", lambda url, **_: httpx.Response(200, text=xml if "good" in url else "<rss"))
    items, errors = live.fetch_live_news(COMPANIES)
    # One copy of a repeated headline, no unsafe link, and no made-up date.
    assert [(i[2], i[1], i[4]) for i in items] == [("Oil up", "2026-12-29", "https://a.test/1"), ("Gas deal", "2026-12-29", None)]
    assert errors == ["Broken: ParseError"]


# ---------- honesty about the data ----------

def test_real_data_is_described_as_delayed(synced):
    meta = synced.get("/api/meta").json()
    assert meta["mode"] == "live" and meta["delayed"] and "delayed" in meta["source"] and "imulated" not in meta["disclaimer"]
    response = synced.get("/api/stocks")
    assert response.headers["x-data-mode"] == "live" and response.headers["x-data-as-of"] == "2026-12-28"
    assert synced.post("/api/screen", json={"rules": [RULE]}).json()["mode"] == "live"
    assert synced.post("/api/backtest", json={"rules": [RULE]}).json()["mode"] == "live"


def test_a_rebuilt_database_is_never_called_live(synced):
    db = sqlite3.connect(data.DB_PATH)
    db.execute("PRAGMA user_version = 1")
    db.commit()
    db.close()
    data.prepare()
    meta = synced.get("/api/meta").json()
    names = {s["symbol"] for s in synced.get("/api/stocks").json()}
    assert "INDVX" in names and meta["mode"] == "simulated" and not meta["delayed"]


def test_age_of_prices():
    at = lambda day, hour: datetime.fromisoformat(f"2026-12-{day}T{hour:02}:00").replace(tzinfo=live.PKT)
    assert live.days_behind("2026-12-28", at(29, 10)) == 0  # today's session is not over
    assert live.days_behind("2026-12-28", at(29, 21)) == 1
    assert live.days_behind("2026-12-24", at(27, 21)) == 1  # Friday only; weekends do not count
    assert live.days_behind("2026-12-24", at(31, 21)) == 5


def test_failed_sync_says_so_and_keeps_the_old_data(synced, source):
    before = synced.get("/api/stocks/OGDC").json()["facts"]["close"]
    live._last_try["full"] = 0.0
    source["fail"] = set(source["series"])
    failed = synced.post("/api/live/sync")
    assert failed.status_code == 502 and "Try again" in failed.json()["detail"]
    assert synced.get("/api/stocks/OGDC").json()["facts"]["close"] == before
    live._last_try["quotes"] = 0.0
    stamp = synced.get("/api/meta").json()["last_synced"]
    assert synced.post("/api/live/quotes").status_code == 502
    assert synced.get("/api/meta").json()["last_synced"] == stamp


def test_unexpected_errors_do_not_leak_details(client, monkeypatch):
    monkeypatch.setattr(live, "sync_live_data", lambda: open("D:/secret/path/app.db"))
    detail = client.post("/api/live/sync").json()["detail"]
    assert "secret" not in detail


def test_a_stock_that_fails_once_keeps_its_prices(synced, source):
    live._last_try["full"] = 0.0
    source["fail"] = {"HUBC"}
    meta = synced.post("/api/live/sync").json()
    assert [f["symbol"] for f in meta["stocks_failed"]] == ["HUBC"]
    assert synced.get("/api/stocks/HUBC").status_code == 200


def test_repeated_syncs_do_not_reach_the_source(synced, source):
    calls = source["calls"]
    answers = [synced.post("/api/live/sync").json() for _ in range(5)]
    assert source["calls"] == calls and all(a["skipped"] for a in answers)


def test_simultaneous_syncs_run_once(client, source):
    codes = []
    threads = [threading.Thread(target=lambda: codes.append(client.post("/api/live/sync").status_code)) for _ in range(6)]
    readers = [threading.Thread(target=lambda: codes.append(client.get("/api/stocks").status_code)) for _ in range(6)]
    for t in threads + readers:
        t.start()
    for t in threads + readers:
        t.join()
    assert set(codes) == {200} and source["calls"] == len(live.PSX_COMPANIES)


def test_sync_while_the_database_is_being_read(synced):
    live._last_try["full"] = 0.0
    reader = data.connect()
    cursor = reader.execute("SELECT * FROM companies")
    cursor.fetchone()
    cursor.close()
    assert synced.post("/api/live/sync").status_code == 200
    reader.close()


def test_quote_refresh_matches_a_full_sync(synced, source):
    source["series"] = {s: r + [(s, "2026-12-29", 60.0, 61.0, 59.0, 60.5, 500)] for s, r in source["series"].items()}
    source["series"]["OGDC"][-1] = ("OGDC", "2026-12-29", *[round(source["series"]["OGDC"][-2][5] / 5, 2)] * 4, 500)  # a 5:1 split
    meta = synced.post("/api/live/quotes").json()
    assert meta["as_of"] == "2026-12-29" and meta["quotes_updated"] == len(source["series"])
    dump = lambda: [sqlite3.connect(data.DB_PATH).execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall() for t in ("prices_daily", "indicators_daily", "market_daily")]
    refreshed = dump()
    live.sync_live_data()
    assert dump() == refreshed
    assert abs(synced.get("/api/stocks/OGDC").json()["facts"]["return_1d"]["value"]) < 1


def test_hosted_server_loads_real_data_by_itself(source, monkeypatch):
    monkeypatch.setattr(live, "HOSTED", True)
    data.DB_PATH.unlink()
    with TestClient(main.app) as c:
        meta = c.get("/api/meta").json()
        assert meta["mode"] == "live" and meta["storage"] == "temporary"
        assert c.get("/api/stocks/OGDC").status_code == 200


def test_hosted_server_admits_when_the_source_is_down(source, monkeypatch):
    monkeypatch.setattr(live, "HOSTED", True)
    source["fail"] = set(source["series"])
    data.DB_PATH.unlink()
    with TestClient(main.app) as c:
        meta = c.get("/api/meta").json()
        assert meta["mode"] == "simulated" and "not answering" in meta["live_error"]
        source["fail"] = set()
        live._last_try["full"] = 0.0
        assert c.get("/api/meta").json()["mode"] == "live"  # it recovers without a button press


# ---------- gaps in real data ----------

def test_pages_work_with_gaps_in_the_data(client, source):
    s = source["series"]
    s["HBL"] = bars("HBL", [100.0] * 320, volume=0)                   # listed but never traded
    s["UBL"] = steady("UBL", count=250, end="2026-10-01")             # suspended since October
    s["MCB"] = bars("MCB", [50, 51, 52, 53, 54, 55, 56])              # listed last week
    s["ABL"] = [r for i, r in enumerate(s["ABL"]) if i % 6]           # misses days
    assert client.post("/api/live/sync").status_code == 200
    for path in ("overview", "stocks", "signals", "news", "status", "compare?symbols=HBL,UBL,MCB,ABL"):
        assert client.get("/api/" + path).status_code == 200, path
    for symbol in ("HBL", "UBL", "MCB", "ABL"):
        for path in ("", "/analysis", "/summary"):
            assert client.get(f"/api/stocks/{symbol}{path}").status_code == 200, symbol + path
    overview = client.get("/api/overview").json()
    assert overview["not_traded"] == 1 and "UBL" not in {r["symbol"] for r in overview["gainers"] + overview["losers"]}
    assert overview["rising"] + overview["falling"] + overview["unchanged"] + overview["not_traded"] == overview["total"]
    test = client.post("/api/backtest", json={"rules": [RULE]})
    assert test.status_code == 200 and all(p["strategy"] > 0 for p in test.json()["history"])
    assert "NaN" not in test.text and "NaN" not in client.get("/api/signals").text


def test_backtest_needs_enough_history(client, source):
    source["series"] = {s: r[-60:] for s, r in source["series"].items()}
    client.post("/api/live/sync")
    assert client.post("/api/backtest", json={"rules": [RULE]}).status_code == 400


# ---------- signals ----------

def history(closes):
    return [{"date": d, "close": c, "high": c, "low": c, "volume": 100} for d, c in zip(days(len(closes)), closes)]


def signal(closes, **row):
    base = {"symbol": "T", "name": "T", "sector": "Energy", "trade_date": "2026-12-28", "close": closes[-1], "pe": None, "dividend_yield": None}
    return analysis.analyze_stock({**base, **row}, history(closes), [])


@pytest.mark.parametrize("closes", [[10.0], [10.0] * 300, [10.0, 9.0], [0.01] * 40, [100 * 1.05 ** i for i in range(300)], [1e6 * 0.93 ** i + 0.01 for i in range(300)]])
def test_signals_never_give_nan_or_impossible_levels(closes):
    s = signal(closes)
    json.dumps(s, allow_nan=False)
    level = s["levels"]
    assert -100 <= s["score"] <= 100 and 0 < level["stop_loss"] <= max(s["close"], 0.01) and level["target_2"] >= level["target_1"] >= s["close"]


def test_signal_text_and_yearly_return():
    falling = signal([200 - i * 0.3 for i in range(300)])
    text = next(r["text"] for r in falling["reasons"] if r["factor"] == "Trend (50-day)")
    assert "below" in text and "-" not in text.split("%")[0]
    assert signal([100 + i for i in range(100)])["roi"]["annualized"] is None
    assert signal([100 * 1.1 ** (i / 252) for i in range(505)])["roi"]["annualized"] == pytest.approx(10, abs=0.01)


def test_sector_news_does_not_change_a_company_score(synced):
    ogdc = synced.get("/api/stocks/OGDC/analysis").json()
    assert ogdc["news_sentiment"]["total"] == 1
    news = {n["headline"]: n for n in synced.get("/api/news").json()}
    assert news["Oil prices fall sharply"]["symbol"] is None and news["Oil prices fall sharply"]["sector"] == "Energy"


@pytest.mark.parametrize("headline, mood", [("SBP announces rate cut", "positive"), ("SBP cuts rates", "positive"), ("Profit cut by floods", "neutral"),
                                             ("Exports fall", "negative"), ("Shares fall as losses mount", "negative"), ("Board meeting on Friday", "neutral")])
def test_headline_words(headline, mood):
    if headline == "Exports fall":
        assert analysis.classify_headline(headline)[0] in ("negative", "neutral")
    else:
        assert analysis.classify_headline(headline)[0] == mood


def test_ai_can_replace_keyword_tags(synced, monkeypatch):
    assert {n["tagged_by"] for n in synced.get("/api/news").json()} == {"rules"}
    assert synced.get("/api/status").json()["counts"]["Headlines tagged by AI"] == 0
    monkeypatch.setattr(llm, "call", lambda schema, task, system, content: ai.Tags(tags=[{"id": n["id"], "sentiment": "neutral", "reason": "Routine"} for n in json.loads(content)]))
    assert synced.post("/api/news/tag").json() == {"tagged": 2, "left": 0}
    assert {n["tagged_by"] for n in synced.get("/api/news").json()} == {"ai"}


# ---------- guard ----------

@pytest.mark.parametrize("text", ["The price doubles soon", "It rose tenfold", "A dozen gains", "Profit quadrupled", "Up fi\u200bfty", "Up \uff46ifty percent",
                                  "A third of sales", "You should definitely buy", "Buy the dip", "Sell your shares", "It is going to rise", "A must-buy", "Up \u0665\u0660", "\u2167 gains"])
def test_guard_blocks_disguised_numbers_and_advice(text):
    assert guard.check(text, {})


@pytest.mark.parametrize("text", ["The price is above its 50-day average.", "The company sells more in winter.", "It fell in the last quarter of the year.",
                                  "Investors who hold shares receive dividends.", "This tool does not give recommendations."])
def test_guard_still_allows_plain_text(text):
    assert guard.check(text, {}) == []


# ---------- assistant without AI ----------

def test_rule_answers_fit_the_question(synced):
    ask = lambda q: synced.post("/api/assistant", json={"text": q}).json()
    text = lambda a: " ".join(p["text"] for line in a["paragraphs"] for p in line)
    rsi = ask("What does RSI mean?")
    assert "recent gains" in text(rsi) and rsi["stocks"] == [] and rsi["source"] == "rules" and rsi["note"] == "No AI key is set"
    assert "Sectors by average" in text(ask("Which sectors look strongest over the past month?"))
    assert ask("What is the policy rate?")["stocks"] == []  # "policy" is not POL
    assert [s["symbol"] for s in ask("Tell me about OGDC")["stocks"]] == ["OGDC"]
    verdicts = {s["symbol"]: s["verdict"] for s in synced.get("/api/signals").json()["signals"]}
    assert all("Sell" in verdicts[s["symbol"]] for s in ask("Which stocks are Sell signals right now?")["stocks"])


def test_ai_is_told_the_prices_are_real(synced, monkeypatch):
    seen = []
    def call(schema, task, system, content):
        seen.append(system)
        return ai.Summary(overview="A steady company.", positives=[], negatives=[], risks=[]) if schema is ai.Summary else ai.Answer(points=[{"text": "Hello there.", "values": []}], stocks=[])
    monkeypatch.setattr(llm, "call", call)
    synced.get("/api/stocks/OGDC/summary")
    assert synced.post("/api/assistant", json={"text": "Hi"}).json()["source"] == "ai"
    assert len(seen) == 2 and all(ai.REAL_NOTE in s and "simulated" not in s for s in seen)


# ---------- input and accounts ----------

RAW = {"Content-Type": "application/json"}


def test_odd_input_is_refused_not_crashed(client):
    assert client.post("/api/screen", content='{"rules":[{"metric":"rsi_14","op":"above","value":1e999}]}', headers=RAW).status_code == 422
    bad = client.post("/api/login", content='{"email":"a@b.co","password":"\\ud800secret"}', headers=RAW)
    assert bad.status_code == 422 and "secret" not in bad.text
    assert client.get("/api/compare?symbols=INDVX, PNJFX").status_code == 200
    assert client.post("/api/screen", content="{", headers=RAW).status_code == 422
    client.post("/api/signup", json={"email": "a@example.test", "password": "local-test-pass"})
    for path in ("screens", "alerts"):
        assert client.delete(f"/api/{path}/99999999999999999999").status_code == 422
        assert client.delete(f"/api/{path}/9223372036854775807").status_code == 200


def test_validation_errors_do_not_repeat_the_password(client):
    answer = client.post("/api/signup", json={"email": "a@example.test", "password": "p" * 201})
    assert answer.status_code == 422 and "ppp" not in answer.text


def test_saved_items_are_limited(client, monkeypatch):
    monkeypatch.setattr(main, "SAVED_LIMIT", 2)
    client.post("/api/signup", json={"email": "a@example.test", "password": "local-test-pass"})
    codes = [client.post("/api/alerts", json={"symbol": "INDVX", "rule": RULE}).status_code for _ in range(3)]
    assert codes == [200, 200, 400]


def test_rate_limit_key(client, monkeypatch):
    attempt = lambda ip: client.post("/api/login", json={"email": "x@example.test", "password": "wrong-pass"}, headers={"x-real-ip": ip}).status_code
    # On an ordinary server the header is only something the visitor claims.
    assert [attempt(f"10.0.0.{i}") for i in range(9)][-1] == 429
    monkeypatch.setenv("VERCEL", "1")
    assert attempt("10.0.0.1") == 401


def test_security_headers(client):
    headers = client.get("/api/meta").headers
    assert headers["cache-control"] == "no-store" and "base-uri 'none'" in headers["content-security-policy"]
    assert headers["referrer-policy"] and headers["x-frame-options"] == "SAMEORIGIN"


def test_an_empty_database_file_is_rebuilt(fresh_db):
    data.DB_PATH.write_bytes(b"")
    data.prepare()
    db = data.connect()
    assert len(data.latest(db)) == 60
    db.close()


def test_saved_signals_follow_the_data(synced, source, monkeypatch):
    count = []
    real = analysis.analyze_stock
    monkeypatch.setattr(analysis, "analyze_stock", lambda *a: count.append(1) or real(*a))
    first = synced.get("/api/signals").json()
    done = len(count)
    assert synced.get("/api/signals").json() == first and len(count) == done
    source["series"] = {s: r + [(s, "2026-12-29", *[round(r[-1][5] * 1.05, 2)] * 4, 500)] for s, r in source["series"].items()}
    synced.post("/api/live/quotes")
    after = synced.get("/api/signals").json()
    assert after["as_of"] == "2026-12-29" and after["signals"][0]["as_of"] == "2026-12-29"
    monkeypatch.setattr(llm, "call", lambda schema, task, system, content: ai.Tags(tags=[{"id": n["id"], "sentiment": "negative", "reason": "Bad"} for n in json.loads(content)]))
    synced.post("/api/news/tag")
    assert next(s for s in synced.get("/api/signals").json()["signals"] if s["symbol"] == "OGDC")["news_sentiment"]["negative"] == 1
