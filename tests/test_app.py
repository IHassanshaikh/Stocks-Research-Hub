import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

from app import ai, auth, data, llm
from app.main import ai_limit, app
from app.screener import Rule


@pytest.fixture
def client(fresh_db):
    auth.login_limit.calls.clear()
    ai_limit.calls.clear()
    with TestClient(app) as c:
        yield c


def offline(*_, **__):
    raise ai.Unavailable("No AI key is set")


def good():
    return ai.Summary(overview="Trading above its average ({{gap_sma_200}}).", positives=["Profitable ({{eps}})."], negatives=[], risks=[])


def bad():
    return ai.Summary(overview="Profit rose 45%.", positives=[], negatives=[], risks=[])


def fake(monkeypatch, *answers):
    calls = []
    def call(schema, task, system, content):
        calls.append(content)
        return answers[len(calls) - 1]
    monkeypatch.setattr(llm, "call", call)
    return calls


def test_offline_summary_works_for_every_stock(client, monkeypatch):
    monkeypatch.setattr(llm, "call", offline)
    for symbol, *_ in data.companies():
        ai_limit.calls.clear()
        body = client.get(f"/api/stocks/{symbol}/summary").json()
        assert (body["status"], body["source"]) == ("ok", "rules"), symbol
        assert body["disclaimer"]


def test_good_summary_is_filled_and_saved(client, monkeypatch):
    calls = fake(monkeypatch, good())
    first = client.get("/api/stocks/INDVX/summary").json()
    second = client.get("/api/stocks/INDVX/summary").json()
    assert first == second and len(calls) == 1 and first["source"] == "ai"
    assert first["overview"][1]["fact"]["shown"].endswith("%")


def test_bad_summary_is_retried_then_blocked(client, monkeypatch):
    calls = fake(monkeypatch, bad(), bad())
    body = client.get("/api/stocks/INDVX/summary").json()
    assert body["status"] == "blocked" and len(calls) == 2
    assert "overview" not in body and body["problems"] == ["Invented number: 45%"]


def test_bad_then_good(client, monkeypatch):
    calls = fake(monkeypatch, bad(), good())
    assert client.get("/api/stocks/INDVX/summary").json()["status"] == "ok"
    assert "45%" in calls[1]


def test_parse_offline(client, monkeypatch):
    monkeypatch.setattr(llm, "call", offline)
    body = client.post("/api/screen/parse", json={"text": "calm stocks above their 200-day average"}).json()
    assert body["source"] == "rules"
    assert [(r["metric"], r["op"], r["value"]) for r in body["rules"]] == [("volatility_30d", "below", 25), ("gap_sma_200", "above", 0)]
    result = client.post("/api/screen", json={"rules": body["rules"]}).json()
    assert result["matches"]


def test_offline_words():
    def keys(text): return [(r.metric, r.op, r.value or r.sector) for r in ai.rules_screen(text)]
    assert keys("less volatile banks") == [("volatility_30d", "below", 25), ("sector", "is", "Banking")]
    assert keys("rsi under 40") == [("rsi_14", "below", 40)]
    assert keys("best stock to buy") == []


def test_guard_endpoint_and_errors(client):
    assert client.post("/api/stocks/INDVX/guard", json={"text": "Up 45%"}).json()["allowed"] is False
    assert client.post("/api/stocks/indvx/guard", json={"text": "RSI is {{rsi_14}}"}).json()["allowed"] is True
    assert client.get("/api/stocks/NOPE").status_code == 404
    assert client.post("/api/screen", json={"rules": [{"metric": "rsi_14", "op": "is"}]}).status_code == 422
    assert client.post("/api/screen/parse", json={"text": "x" * 301}).status_code == 422


def test_schemas_convert_for_claude():
    import anthropic
    for schema in (ai.Summary, ai.ParsedScreen):
        assert anthropic.transform_schema(schema)["type"] == "object"
    assert Rule(metric="sector", op="is", sector="Cement").value is None


KEYS = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "LLM_PROVIDER", "LLM_MODEL_SUMMARY", "LLM_MODEL_SCREEN")


@pytest.fixture
def no_keys(monkeypatch):
    for name in KEYS:
        monkeypatch.delenv(name, raising=False)


def test_provider_choice(no_keys, monkeypatch):
    assert llm.provider() == "claude"
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    assert (llm.provider(), llm.model("summary")) == ("gemini", "gemini-3.8-flash")
    monkeypatch.setenv("LLM_PROVIDER", "claude")
    assert llm.provider() == "claude"


def test_no_credentials(no_keys, monkeypatch):
    def no_auth(*_, **__): raise TypeError("Could not resolve authentication method")
    monkeypatch.setattr(llm.anthropic, "Anthropic", no_auth)
    for name in ("claude", "gemini"):
        monkeypatch.setenv("LLM_PROVIDER", name)
        with pytest.raises(llm.Unavailable, match="No AI key"):
            llm.call(ai.Summary, "summary", "s", "c")


class FakeGemini(BaseHTTPRequestHandler):
    """Stands in for Google's server, so the real library's requests can be checked."""
    reply, seen = (200, {}), []

    def log_message(self, *_): pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        FakeGemini.seen.append((self.path, body))
        code, payload = FakeGemini.reply
        out = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


@pytest.fixture
def gemini(no_keys, monkeypatch):
    server = HTTPServer(("127.0.0.1", 0), FakeGemini)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    FakeGemini.seen = []
    yield FakeGemini
    server.shutdown()
    server.server_close()


def answer(text, reason="STOP"):
    return 200, {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}, "finishReason": reason}]}


def test_gemini_request_and_answer(gemini):
    gemini.reply = answer(good().model_dump_json())
    assert llm.call(ai.Summary, "summary", "rules here", "facts here") == good()
    path, body = gemini.seen[0]
    assert path.endswith("models/gemini-3.8-flash:generateContent")
    assert body["generationConfig"]["responseJsonSchema"]["required"] == ["overview", "positives", "negatives", "risks"]
    assert "rules here" in json.dumps(body["systemInstruction"]) and "facts here" in json.dumps(body["contents"])


@pytest.mark.parametrize("reply,message", [
    (answer('{"overview": "cut'), "incomplete"),
    (answer("{}", "SAFETY"), "did not finish"),
    ((200, {"promptFeedback": {"blockReason": "SAFETY"}}), "did not finish"),
    ((400, {"error": {"code": 400, "message": "API key not valid.", "status": "INVALID_ARGUMENT"}}), "rejected the key"),
    ((404, {"error": {"code": 404, "message": "no model", "status": "NOT_FOUND"}}), "error .404"),
])
def test_gemini_failures(gemini, reply, message):
    gemini.reply = reply
    with pytest.raises(llm.Unavailable, match=message):
        llm.call(ai.Summary, "summary", "s", "c")


def test_gemini_busy_is_retried(gemini, monkeypatch):
    waits = []
    def wait(seconds):
        waits.append(seconds)
        if len(waits) == 2:
            gemini.reply = answer(good().model_dump_json())
    monkeypatch.setattr(llm.time, "sleep", wait)
    gemini.reply = 503, {"error": {"code": 503, "message": "busy", "status": "UNAVAILABLE"}}
    assert llm.call(ai.Summary, "summary", "s", "c") == good() and waits == [1, 3]
    gemini.reply = 503, {"error": {"code": 503, "message": "busy", "status": "UNAVAILABLE"}}
    with pytest.raises(llm.Unavailable, match="503"):
        llm.call(ai.Summary, "summary", "s", "c")
    assert len(gemini.seen) == 6


def test_gemini_unreachable(gemini, monkeypatch):
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", "http://127.0.0.1:9")
    with pytest.raises(llm.Unavailable, match="could not be reached"):
        llm.call(ai.Summary, "summary", "s", "c")


def join(client, email="a@example.com"):
    client.cookies.clear()
    return client.post("/api/signup", json={"email": email, "password": "test-pass-1"})


def test_accounts(client):
    assert client.get("/api/watchlist").status_code == 401
    assert join(client).status_code == 200
    assert client.get("/api/me").json() == {"email": "a@example.com"}
    assert join(client).status_code == 409
    login = lambda p: client.post("/api/login", json={"email": "A@example.com", "password": p})
    assert login("wrong-pass").status_code == 401 and login("test-pass-1").status_code == 200
    client.post("/api/logout")
    assert client.get("/api/me").json() == {"email": None}
    assert [login("wrong-pass").status_code for _ in range(8)][-1] == 429


def test_saved_items_are_private_and_deleted_with_account(client):
    join(client)
    rule = {"metric": "rsi_14", "op": "above", "value": 1}
    assert client.put("/api/watchlist/indvx", json={"note": "check"}).status_code == 200
    assert client.put("/api/watchlist/NOPE", json={}).status_code == 404
    screen_id = client.post("/api/screens", json={"name": "All", "rules": [rule]}).json()["id"]
    client.post("/api/alerts", json={"symbol": "INDVX", "rule": rule})
    assert client.get("/api/watchlist").json()[0]["note"] == "check"
    assert client.get("/api/screens").json()[0]["matches"] == 60
    alert = client.get("/api/alerts").json()[0]
    assert alert["met"] is True
    mine = client.cookies.get(auth.COOKIE)
    join(client, "b@example.com")
    for path in ("watchlist", "screens", "alerts"):
        assert client.get("/api/" + path).json() == []
    client.delete(f"/api/screens/{screen_id}"); client.delete(f"/api/alerts/{alert['id']}")
    client.cookies.clear(); client.cookies.set(auth.COOKIE, mine)
    assert len(client.get("/api/screens").json()) == len(client.get("/api/alerts").json()) == 1
    client.delete("/api/me")
    db = data.connect()
    counts = [db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("users", "watchlist", "saved_screens", "alerts")]
    db.close()
    assert counts == [1, 0, 0, 0]


def test_research_endpoints(client):
    assert len(client.get("/api/stocks").json()) == 60
    assert len(client.get("/api/compare?symbols=INDVX,PNJFX").json()["stocks"]) == 2
    assert client.get("/api/compare?symbols=INDVX").status_code == 400
    assert client.get("/api/compare?symbols=INDVX,NOPE").status_code == 404
    assert client.post("/api/backtest", json={"rules": [{"metric": "pe", "op": "below", "value": 9}]}).status_code == 400
    for path in ("overview", "news", "status", "meta"):
        assert client.get("/api/" + path).status_code == 200


def said(text, *values, stocks=()):
    return ai.Answer(points=[{"text": text, "values": list(values)}], stocks=list(stocks))


def test_assistant(client, monkeypatch):
    ask = lambda text="Hi": client.post("/api/assistant", json={"text": text}).json()
    fake(monkeypatch, said("Indus Vale Cement is above its 50-day average.", "INDVX.gap_sma_50", "INDVX.made_up", stocks=["INDVX", "NOPE"]))
    body = ask()
    facts = [p["fact"] for p in body["paragraphs"][0] if "fact" in p]
    assert [f["symbol"] for f in facts] == ["INDVX"] and [s["symbol"] for s in body["stocks"]] == ["INDVX"]
    fake(monkeypatch, said("Pharma rose.", "Pharma.return_1m"))
    pharma = [s for s in client.get("/api/overview").json()["sectors"] if s["sector"] == "Pharma"][0]
    assert ask()["paragraphs"][0][1]["fact"]["value"] == pytest.approx(pharma["return_1m"])
    monkeypatch.setattr(llm, "call", offline)
    fallback = ask("Which stocks to buy?")
    assert fallback["status"] == "ok" and "Algorithmic" in fallback["model"]


@pytest.mark.parametrize("text", ["It rose 45%.", "It rose 50 percent over 50 days.", "See INDVX.rsi_14.", "You should buy it.", "It has risen thirty percent."])
def test_assistant_blocks(client, monkeypatch, text):
    fake(monkeypatch, said(text), said(text))
    assert client.post("/api/assistant", json={"text": "Hi"}).json()["status"] == "blocked"
    mixed = ai.Answer(points=[{"text": text, "values": []}, {"text": "Prices move a lot.", "values": []}], stocks=[])
    fake(monkeypatch, mixed, mixed)
    body = client.post("/api/assistant", json={"text": "Hi"}).json()
    assert body["left_out"] == 1 and text not in json.dumps(body)


def test_news_tags(client, monkeypatch):
    calls = []
    def call(schema, task, system, content):
        calls.append(content)
        return ai.Tags(tags=[{"id": n["id"], "sentiment": "neutral", "reason": "Up 40%, buy now"} for n in json.loads(content)] + [{"id": 999, "sentiment": "positive", "reason": "x"}])
    monkeypatch.setattr(llm, "call", call)
    assert client.post("/api/news/tag").json() == {"tagged": 180, "left": 0} and len(calls) == 3
    assert client.get("/api/news").json()[0]["sentiment"] == "neutral"
    assert client.get("/api/news").json()[0]["reason"] == ""  # numbers and advice are not shown


def test_old_ai_results_survive_upgrade(tmp_path, monkeypatch):
    import sqlite3
    monkeypatch.setattr(data, "DB_PATH", tmp_path / "old.db")
    old = sqlite3.connect(data.DB_PATH)
    old.execute("CREATE TABLE ai_outputs (symbol, as_of, model, prompt_version, output_json, created_at)")
    old.execute("INSERT INTO ai_outputs VALUES ('INDVX','d','m','p','{}','t')")
    old.commit(); old.close()
    data.prepare(); data.prepare()
    db = data.connect()
    assert db.execute("SELECT COUNT(*) FROM ai_outputs").fetchone()[0] == 1
    db.close()


def test_many_requests_at_once(client):
    """A page loads several things together, so requests must not share or trip over connections."""
    from concurrent.futures import ThreadPoolExecutor
    paths = ["/api/stocks", "/api/overview", "/api/me", "/api/news", "/api/stocks/INDVX", "/api/status"] * 6
    with ThreadPoolExecutor(12) as pool:
        assert {r.status_code for r in pool.map(client.get, paths)} == {200}


def test_summary_saved_by_another_model(client, monkeypatch):
    monkeypatch.setenv("LLM_MODEL_SUMMARY", "light-model")
    fake(monkeypatch, good())
    client.get("/api/stocks/INDVX/summary")
    monkeypatch.setenv("LLM_MODEL_SUMMARY", "main-model")
    monkeypatch.setattr(llm, "call", offline)
    body = client.get("/api/stocks/INDVX/summary").json()
    assert (body["source"], body["model"]) == ("ai", "light-model")
