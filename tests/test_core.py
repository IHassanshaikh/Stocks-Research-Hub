import pytest
from pydantic import ValidationError

from app import data, guard, indicators, market, screener
from app.screener import Rule, run


@pytest.fixture(scope="session")
def db(tmp_path_factory):
    old, data.DB_PATH = data.DB_PATH, tmp_path_factory.mktemp("db") / "t.db"
    data.prepare()
    conn = data.connect()
    yield conn
    conn.close()
    data.DB_PATH = old


def test_sma_by_hand():
    assert indicators.sma([1, 2, 3, 4], 3) == [None, None, 2, 3]


def test_rsi_by_hand():
    # period 2: changes +1,-1 -> 50; then +2 -> gain (0.5+2)/2=1.25, loss 0.25 -> 83.33
    out = indicators.rsi([10, 11, 10, 12], 2)
    assert out[:2] == [None, None]
    assert out[2] == pytest.approx(50)
    assert out[3] == pytest.approx(83.3333, abs=1e-3)


def test_rsi_extremes():
    assert indicators.rsi(list(range(1, 30)))[-1] == 100
    assert indicators.rsi([5] * 30)[-1] == 50


def test_return_and_volatility():
    assert indicators.pct_return([100, 110], 1) == [None, pytest.approx(10)]
    assert indicators.volatility([100] * 40)[-1] == 0


def test_dataset(db):
    rows = data.latest(db)
    assert len(rows) == 60 and len({r["name"] for r in rows}) == 60 and all(r["trade_date"] == "2026-12-24" for r in rows)
    new = data.latest(db, "KPSXX")
    assert new["sma_50"] is not None and new["sma_200"] is None and new["return_1y"] is None


def test_dataset_is_repeatable():
    assert list(data.price_rows()) == list(data.price_rows())


def test_screen_matches_and_missing(db):
    rows = data.latest(db)
    result = run(rows, [Rule(metric="gap_sma_200", op="above", value=0)])
    expected = {r["symbol"] for r in rows if r["sma_200"] and r["close"] > r["sma_200"]}
    assert {m["symbol"] for m in result["matches"]} == expected
    assert 0 < len(expected) < 60
    assert [m["symbol"] for m in result["missing"]] == ["KPSXX"]


def test_sectors_are_or(db):
    rules = [Rule(metric="sector", op="is", sector=s) for s in ("Cement", "Banking")]
    assert len(run(data.latest(db), rules)["matches"]) == 12


@pytest.mark.parametrize("bad", [
    {"metric": "rsi_14", "op": "is", "value": 3}, {"metric": "rsi_14", "op": "above"},
    {"metric": "sector", "op": "is"}, {"metric": "sector", "op": "is", "sector": "Gold"},
    {"metric": "close", "op": "above", "value": 1}])
def test_bad_rules_rejected(bad):
    with pytest.raises(ValidationError):
        Rule(**bad)


def test_guard_accepts_and_fills(db):
    facts, missing = guard.build_facts(data.latest(db, "INDVX"))
    text = "Momentum is moderate: {{rsi_14}}."
    assert guard.check(text, facts) == [] and missing == {}
    parts = guard.fill(text, facts)
    assert parts[1]["fact"]["value"] == data.latest(db, "INDVX")["rsi_14"]
    assert parts[2] == {"text": "."}


@pytest.mark.parametrize("text", [
    "Profit rose 45% last year.", "Profit rose forty percent.", "Profit rose ٤٥.", "Up by ½.", "Profit doubled.",
    "See {{made_up}}.", "See {{rsi_14}.", "You should buy.", "The stock will rise.", "Returns are guaranteed.",
    "{{rsi_14}} and 12"])
def test_guard_rejects(db, text):
    facts, _ = guard.build_facts(data.latest(db, "INDVX"))
    assert guard.check(text, facts)


def test_missing_facts(db):
    _, missing = guard.build_facts(data.latest(db, "KPSXX"))
    assert {"sma_200", "gap_sma_200", "return_1y"} <= set(missing)
    facts, missing = guard.build_facts(data.latest(db, "CHNBX"))
    assert "pe" in missing and facts["eps"]["value"] < 0


def test_volume_ratio_ignores_today():
    assert indicators.ratio_to_average([10, 10, 30], 2) == [None, None, 3]


def test_presets_find_something(db):
    for preset in screener.PRESETS:
        rules = [Rule(metric=m, op=o, value=v) for m, o, v in preset["rules"]]
        assert 0 < len(run(data.latest(db), rules)["matches"]) < 40, preset["name"]


def test_overview_and_checks(db):
    view = market.overview(db)
    assert view["rising"] + view["falling"] <= 60 and len(view["sectors"]) == 10
    assert view["history"][0]["level"] == 1000
    assert all(c["problems"] == 0 for c in market.status(db)["checks"])


def test_backtest(db):
    # A rule every stock passes must behave exactly like holding everything.
    same = market.backtest(db, [Rule(metric="rsi_14", op="above", value=-1)])
    assert same["strategy"] == same["everything"] and same["empty"] == 0
    # A rule nothing passes stays in cash.
    none = market.backtest(db, [Rule(metric="rsi_14", op="above", value=101)])
    assert none["strategy"] == {"total": 0, "worst_drop": 0} and none["average_held"] == 0


def test_backtest_does_not_look_ahead(db):
    rules = [Rule(metric="return_1m", op="above", value=0)]
    before = market.backtest(db, rules)["history"]
    db.execute("UPDATE prices_daily SET high = high * 3, close = close * 2 WHERE trade_date = (SELECT MAX(trade_date) FROM market_daily)")
    after = market.backtest(db, rules)["history"]
    db.rollback()
    assert before[:-1] == after[:-1] and before[-1] != after[-1]


def test_guard_allows_measure_names_only():
    for text in ("It is above its 50-day moving average.", "Its three-month return is strong.", "RSI (14) is high.", "Low 30-day volatility."):
        assert guard.check(text, {}) == [], text
    for text in ("A 3-day streak.", "Up for 3 months.", "RSI is 14.", "It rose 50 in a day.", "The 1-year return is 12%.", "A 40-day average.", "A 200-day winning run."):
        assert guard.check(text, {}), text
