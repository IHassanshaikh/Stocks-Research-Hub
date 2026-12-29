"""Simulated market data and the SQLite database.

Every company, price and headline here is fictional. To use a licensed feed later,
replace `companies()`, `price_rows()` and `headlines()`; nothing else reads raw data.

Two files: app.db holds market data and can be rebuilt at any time. state.db holds
accounts, saved items and AI results, and is never rebuilt.
"""
import json
import math
import os
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from .indicators import compute_all

_BASE_DATA = Path("/tmp/psx_data") if os.environ.get("VERCEL") else Path(__file__).resolve().parent.parent / "data"
DB_PATH = _BASE_DATA / "app.db"
DATA_VERSION = 3  # raise this after changing the data or its tables, to rebuild app.db
AS_OF = date(2026, 12, 24)
HISTORY_DAYS = 520
FUNDAMENTALS_DATE = date(2026, 9, 30)
SOURCE = "Simulated data"
RULES_MODEL = "rules-lexicon"  # marks headline tags made by keywords, not by AI

# symbol, name, sector, start price, yearly drift, yearly volatility, EPS, dividend, days listed
_COMPANIES = [
    ("INDVX", "Indus Vale Cement", "Cement", 82, 0.22, 0.24, 11.4, 4.0, 520),
    ("KHSRX", "Kohsar Cement Works", "Cement", 145, -0.12, 0.32, 9.8, 2.5, 520),
    ("SNGMX", "Sangam Building Materials", "Cement", 38, 0.35, 0.40, 3.1, 0.0, 520),
    ("RVBKX", "Ravi Commercial Bank", "Banking", 118, 0.18, 0.17, 24.6, 12.0, 520),
    ("MHRBX", "Mehran Trust Bank", "Banking", 64, 0.10, 0.19, 13.2, 6.5, 520),
    ("SHNBX", "Shaheen Islamic Bank", "Banking", 47, 0.28, 0.22, 8.9, 3.0, 520),
    ("CHNBX", "Chenab Microfinance", "Banking", 21, -0.25, 0.38, -1.4, 0.0, 520),
    ("THRGX", "Thar Green Energy", "Energy", 95, 0.30, 0.36, 10.2, 3.5, 520),
    ("BLNPX", "Bolan Petroleum", "Energy", 210, 0.05, 0.27, 38.0, 18.0, 520),
    ("KRNPX", "Karoon Power", "Energy", 33, 0.12, 0.18, 6.3, 3.8, 520),
    ("GWDRX", "Gwadar Gas Supply", "Energy", 58, -0.18, 0.34, 4.4, 1.0, 520),
    ("SWNTX", "Swan Technologies", "Technology", 130, 0.45, 0.44, 7.7, 0.0, 520),
    ("DTBZX", "Data Bazaar", "Technology", 76, 0.15, 0.41, 2.9, 0.0, 520),
    ("NVTLX", "Nova Telecom Systems", "Technology", 29, -0.05, 0.30, 1.8, 0.5, 520),
    ("PNJFX", "Panj Fertilizer", "Fertilizer", 165, 0.20, 0.18, 27.5, 15.0, 520),
    ("ZRKHX", "Zarkhez Agri", "Fertilizer", 88, 0.08, 0.21, 12.9, 7.0, 520),
    ("SBZFX", "Sabz Nutrients", "Fertilizer", 52, 0.16, 0.28, 6.0, 2.0, 520),
    ("LTXMX", "Lyall Textile Mills", "Textile", 71, -0.10, 0.26, 8.3, 3.0, 520),
    ("RSHMX", "Resham Fabrics", "Textile", 44, 0.14, 0.23, 5.5, 2.2, 520),
    ("KPSXX", "Kapas Spinning", "Textile", 26, 0.25, 0.42, 2.4, 0.0, 130),
]

# More fictional companies. Their figures are drawn once from the symbol, so they never change.
_MORE = {
    "Cement": [("MRGCX", "Margalla Cement"), ("PTHCX", "Pothohar Cement"), ("SLTCX", "Salt Range Cement")],
    "Banking": [("KRVBX", "Karavan Bank"), ("DRYBX", "Darya Commercial Bank")],
    "Energy": [("HNGLX", "Hingol Energy"), ("CHGWX", "Chagai Wind Power")],
    "Technology": [("QMRTX", "Qamar Software"), ("RABTX", "Raabta Networks"), ("HNRTX", "Hunar Digital")],
    "Fertilizer": [("KHTFX", "Khet Fertilizers"), ("BRNFX", "Barani Agro"), ("DOBFX", "Doaba Chemicals")],
    "Textile": [("SUTTX", "Soot Textiles"), ("RNGTX", "Rang Weaving"), ("DHGTX", "Dhaaga Mills")],
    "Pharma": [("SHFPX", "Shifa Vale Labs"), ("TBBPX", "Tabeeb Pharma"), ("MRHPX", "Marham Medicines"),
               ("HKMPX", "Hikma Valley Drugs"), ("DWAPX", "Dawa Sciences"), ("NBZPX", "Nabz Healthcare")],
    "Food": [("ANJFX", "Anaaj Foods"), ("DUDHX", "Doodh Dairies"), ("MSLFX", "Masala Kitchen"),
             ("SHKRX", "Shakar Sugar"), ("CHAIX", "Chai Estates"), ("AMRSX", "Aam Ras Beverages")],
    "Automobile": [("RFTAX", "Raftaar Motors"), ("PAHYX", "Pahiya Tyres"), ("SFRAX", "Safar Autos"),
                   ("INJNX", "Injan Engineering"), ("SWRAX", "Sawari Bikes"), ("PRZAX", "Purza Parts")],
    "Insurance": [("AMNIX", "Aman Vale Insurance"), ("HFZIX", "Hifz General Insurance"), ("SAYIX", "Saaya Takaful"),
                  ("BHRIX", "Bharosa Life"), ("PNHIX", "Panah Assurance"), ("ZMNIX", "Zamanat Insurance")],
}


def _more_companies():
    for sector, names in _MORE.items():
        for symbol, name in names:
            rng = random.Random("company " + symbol)
            start = round(rng.uniform(18, 260))
            eps = round(start * rng.uniform(-0.03, 0.17), 1)
            dividend = round(max(eps, 0) * rng.choice([0, 0.2, 0.4, 0.55]), 1)
            yield (symbol, name, sector, start, round(rng.uniform(-0.25, 0.4), 2), round(rng.uniform(0.16, 0.45), 2),
                   eps, dividend, 520)


_COMPANIES += _more_companies()

_HEADLINES = {
    "Cement": ["{n} reports higher dispatches in the northern region", "{n} warns of rising coal costs", "{n} schedules kiln maintenance"],
    "Banking": ["{n} expands its branch network", "{n} sees pressure on lending margins", "{n} launches a digital savings account"],
    "Energy": ["{n} completes a plant upgrade", "{n} flags delays in customer payments", "{n} signs a supply agreement"],
    "Technology": ["{n} wins an export services contract", "{n} faces higher hiring costs", "{n} opens a new development centre"],
    "Fertilizer": ["{n} notes steady seasonal demand", "{n} cites uncertainty over gas supply", "{n} announces a board meeting"],
    "Textile": ["{n} reports new export orders", "{n} says cotton prices are squeezing margins", "{n} adds solar capacity at its mill"],
    "Pharma": ["{n} receives approval for a new medicine", "{n} says imported ingredients cost more", "{n} begins a plant inspection"],
    "Food": ["{n} reports strong festival season demand", "{n} warns of higher packaging costs", "{n} introduces a new product line"],
    "Automobile": ["{n} reports higher monthly deliveries", "{n} pauses production over parts shortages", "{n} opens a new dealership"],
    "Insurance": ["{n} reports growth in new policies", "{n} faces higher flood claims", "{n} appoints a new claims partner"],
}

INDICATORS = list(compute_all([1.0], [1]))

SCHEMA = f"""
CREATE TABLE companies (symbol TEXT PRIMARY KEY, name TEXT NOT NULL, sector TEXT NOT NULL,
  eps REAL, dividend REAL, fundamentals_date TEXT);
CREATE TABLE prices_daily (symbol TEXT REFERENCES companies(symbol), trade_date TEXT,
  open REAL, high REAL, low REAL, close REAL NOT NULL CHECK (close > 0), volume INTEGER CHECK (volume >= 0),
  source TEXT NOT NULL, PRIMARY KEY (symbol, trade_date),
  CHECK (high >= open AND high >= close AND low <= open AND low <= close));
CREATE TABLE indicators_daily (symbol TEXT REFERENCES companies(symbol), trade_date TEXT,
  {", ".join(name + " REAL" for name in INDICATORS)}, PRIMARY KEY (symbol, trade_date));
CREATE TABLE market_daily (trade_date TEXT PRIMARY KEY, level REAL, rising INTEGER, falling INTEGER);
CREATE TABLE news_items (id INTEGER PRIMARY KEY, symbol TEXT REFERENCES companies(symbol), -- empty for sector news
  published_at TEXT NOT NULL, headline TEXT NOT NULL, source TEXT NOT NULL, url TEXT, sector TEXT);
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL); -- where this data came from; see read_meta()
"""

STATE_SCHEMA = """
CREATE TABLE IF NOT EXISTS state.ai_outputs (symbol TEXT, as_of TEXT, model TEXT, prompt_version TEXT,
  output_json TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (symbol, as_of, model, prompt_version));
CREATE TABLE IF NOT EXISTS state.news_tags (symbol TEXT, headline TEXT, sentiment TEXT NOT NULL, reason TEXT NOT NULL,
  model TEXT NOT NULL, PRIMARY KEY (symbol, headline));
CREATE TABLE IF NOT EXISTS state.users (id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE, password TEXT NOT NULL,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS state.sessions (token_hash TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, expires_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS state.watchlist (user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  symbol TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', PRIMARY KEY (user_id, symbol));
CREATE TABLE IF NOT EXISTS state.saved_screens (id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, name TEXT NOT NULL, rules TEXT NOT NULL,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS state.alerts (id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, symbol TEXT NOT NULL, metric TEXT NOT NULL,
  op TEXT NOT NULL, value REAL NOT NULL);
"""


def companies():
    return _COMPANIES


def trading_days(count):
    days, day = [], AS_OF
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day -= timedelta(days=1)
    return days[::-1]


def price_rows():
    """Yield (symbol, date, open, high, low, close, volume). Same output every run."""
    market_rng = random.Random("market")
    market = [market_rng.gauss(0, 0.006) for _ in range(HISTORY_DAYS)]
    for symbol, _, _, start, drift, vol, _, _, listed in _COMPANIES:
        rng = random.Random(symbol)
        close = float(start)
        for i, day in list(enumerate(trading_days(HISTORY_DAYS)))[-listed:]:
            move = drift / 252 + market[i] * vol / 0.28 + rng.gauss(0, vol / math.sqrt(252) * 0.9)
            open_ = round(close * (1 + rng.gauss(0, 0.003)), 2)
            close = round(close * (1 + max(-0.075, min(0.075, move))), 2)
            high = round(max(open_, close) * (1 + abs(rng.gauss(0, 0.005))), 2)
            low = round(min(open_, close) * (1 - abs(rng.gauss(0, 0.005))), 2)
            volume = int(rng.lognormvariate(13, 0.5) * (1 + 12 * abs(move)))
            yield symbol, day.isoformat(), open_, high, low, close, volume


def headlines():
    for i, (symbol, name, sector, *_) in enumerate(_COMPANIES):
        for j, text in enumerate(_HEADLINES[sector]):
            day = AS_OF - timedelta(days=3 + i % 5 + j * 9)
            yield symbol, day.isoformat(), text.format(n=name), "Simulated newswire"


def build(path=DB_PATH):
    """Build in a temporary file, then swap it in, so a crash never leaves half a database."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    db = sqlite3.connect(tmp)
    db.executescript(SCHEMA)
    db.executemany("INSERT INTO companies VALUES (?,?,?,?,?,?)",
                   [(c[0], c[1], c[2], c[6], c[7], FUNDAMENTALS_DATE.isoformat()) for c in companies()])
    series = {}
    for row in price_rows():
        series.setdefault(row[0], []).append(row)
    for symbol, rows in series.items():
        db.executemany("INSERT INTO prices_daily VALUES (?,?,?,?,?,?,?,?)", [(*r, SOURCE) for r in rows])
        columns = compute_all([r[5] for r in rows], [r[6] for r in rows])
        marks = ",".join("?" * (len(INDICATORS) + 2))
        db.executemany(f"INSERT INTO indicators_daily VALUES ({marks})",
                       [(symbol, r[1], *values) for r, values in zip(rows, zip(*columns.values()))])
    db.executemany("INSERT INTO news_items (symbol, published_at, headline, source) VALUES (?,?,?,?)", headlines())
    level, market = 1000.0, []
    for day, move, rising, falling in db.execute(
            """SELECT trade_date, AVG(return_1d), SUM(return_1d > 0), SUM(return_1d < 0)
               FROM indicators_daily GROUP BY trade_date ORDER BY trade_date""").fetchall():
        level *= 1 + (move or 0) / 100
        market.append((day, level, rising or 0, falling or 0))
    db.executemany("INSERT INTO market_daily VALUES (?,?,?,?)", market)
    db.execute(f"PRAGMA user_version = {DATA_VERSION}")
    db.commit()
    db.close()
    os.replace(tmp, path)


def simulated_meta():
    return {"mode": "simulated", "source": SOURCE, "last_synced": None, "as_of": AS_OF.isoformat(),
            "stocks_fetched": 0, "stocks_failed": [], "news_fetched": 0, "news_errors": []}


def read_meta(db):
    """What the prices in this database are. Kept in the same file as the prices,
    so simulated prices can never be labelled as real ones."""
    row = db.execute("SELECT value FROM meta WHERE key = 'live'").fetchone()
    return json.loads(row[0]) if row else simulated_meta()


def write_meta(db, meta):
    db.execute("INSERT OR REPLACE INTO meta VALUES ('live', ?)", (json.dumps(meta),))


def state_path():
    return Path(DB_PATH).with_name("state.db")


def connect():
    """Market data, with state.db attached so its tables can be used directly."""
    # Each request has its own connection, but the web framework may move it between threads.
    db = sqlite3.connect(DB_PATH, timeout=10, check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.execute("ATTACH DATABASE ? AS state", (str(state_path()),))
    db.execute("PRAGMA foreign_keys = ON")
    return db


def prepare_state():
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    db = connect()
    db.executescript(STATE_SCHEMA)
    db.close()


def prepare():
    """Create or update both files. Call once at startup, before connect()."""
    old_outputs = []
    version = None
    if Path(DB_PATH).exists():
        old = sqlite3.connect(DB_PATH)
        version = old.execute("PRAGMA user_version").fetchone()[0]
        if version == 0 and old.execute("SELECT 1 FROM sqlite_master WHERE name = 'ai_outputs'").fetchone():
            # the first release kept AI results in app.db
            old_outputs = old.execute("SELECT * FROM ai_outputs").fetchall()
        old.close()
    if version != DATA_VERSION:
        build(DB_PATH)
    prepare_state()
    db = connect()
    db.executemany("INSERT OR IGNORE INTO state.ai_outputs VALUES (?,?,?,?,?,?)", old_outputs)
    db.commit()
    db.close()


LATEST_SQL = f"""
SELECT c.symbol, c.name, c.sector, c.eps, c.dividend, c.fundamentals_date, p.trade_date, p.close, p.volume,
       {", ".join("i." + name for name in INDICATORS)}
FROM companies c
JOIN prices_daily p ON p.symbol = c.symbol
 AND p.trade_date = (SELECT MAX(trade_date) FROM prices_daily WHERE symbol = c.symbol)
JOIN indicators_daily i ON i.symbol = p.symbol AND i.trade_date = p.trade_date
"""


def _with_ratios(row):
    row = dict(row)
    eps, dividend = row["eps"], row["dividend"]
    row["pe"] = row["close"] / eps if eps and eps > 0 else None  # no P/E for a loss
    row["dividend_yield"] = dividend / row["close"] * 100 if dividend is not None else None
    return row


def latest(db, symbol=None):
    if symbol:
        row = db.execute(LATEST_SQL + " WHERE c.symbol = ?", (symbol,)).fetchone()
        return _with_ratios(row) if row else None
    return [_with_ratios(r) for r in db.execute(LATEST_SQL + " ORDER BY c.symbol")]


def news(db, symbol=None):
    """Newest first. `tagged_by` says whether the AI or the keyword rules set `sentiment`.
    `symbol` is empty for news about a whole sector."""
    where = "WHERE n.symbol = ?" if symbol else ""
    return [dict(r) for r in db.execute(
        f"""SELECT n.symbol, c.name, COALESCE(c.sector, n.sector) AS sector, n.published_at, n.headline, n.source, n.url,
                   t.sentiment, t.reason, CASE WHEN t.model = '{RULES_MODEL}' THEN 'rules' WHEN t.model IS NOT NULL THEN 'ai' END AS tagged_by
            FROM news_items n LEFT JOIN companies c ON c.symbol = n.symbol
            LEFT JOIN news_tags t ON t.symbol = COALESCE(n.symbol, '') AND t.headline = n.headline
            {where} ORDER BY n.published_at DESC, n.symbol""", (symbol,) if symbol else ())]


def history(db, symbol):
    return [dict(r) for r in db.execute(
        """SELECT p.trade_date AS date, p.open, p.high, p.low, p.close, p.volume, i.sma_50, i.sma_200, i.rsi_14 FROM prices_daily p
           JOIN indicators_daily i USING (symbol, trade_date) WHERE symbol = ? ORDER BY trade_date""", (symbol,))]


def recent_closes(db, days=30):
    out = {}
    for symbol, close in db.execute(
            """SELECT symbol, close FROM prices_daily WHERE trade_date IN
               (SELECT trade_date FROM market_daily ORDER BY trade_date DESC LIMIT ?) ORDER BY trade_date""", (days,)):
        out.setdefault(symbol, []).append(close)
    return out
