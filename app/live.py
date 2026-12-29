"""Live PSX market data & Pakistan business news aggregator.

Pulls real PSX stock OHLCV history (Yahoo Finance .KA tickers) and live business
RSS headlines (Business Recorder, Dawn Business, Express Tribune Business).
Keeps all external fetching behind this single module so data providers can be
swapped easily (e.g. for a licensed PSX feed).
"""
import json
import logging
import os
import re
import sqlite3
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import httpx

from . import analysis, data
from .indicators import compute_all

log = logging.getLogger("psx.live")

META_PATH = (Path("/tmp/psx_data") if os.environ.get("VERCEL") else Path(__file__).resolve().parent.parent / "data") / "live_meta.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

# Major real PSX / KSE-100 stocks mapped to sectors matching screener.SECTORS
# (symbol, name, sector, eps_estimate_or_none, dividend_estimate_or_none, search_keywords)
PSX_COMPANIES = [
    # Energy & Power (Oil, Gas, Refineries, E&P, OMCs, IPPs)
    ("OGDC", "Oil & Gas Development Co", "Energy", None, None, ["ogdc", "oil & gas development", "oil and gas development"]),
    ("PPL", "Pakistan Petroleum Ltd", "Energy", None, None, ["ppl", "pakistan petroleum"]),
    ("POL", "Pakistan Oilfields Ltd", "Energy", None, None, ["pol", "pakistan oilfields"]),
    ("PSO", "Pakistan State Oil", "Energy", None, None, ["pso", "pakistan state oil"]),
    ("MARI", "Mari Energies Ltd", "Energy", None, None, ["mari", "mari petroleum", "mari energies"]),
    ("HUBC", "Hub Power Company", "Energy", None, None, ["hubc", "hubco", "hub power"]),
    ("KAPCO", "Kot Addu Power Co", "Energy", None, None, ["kapco", "kot addu"]),
    ("SNGP", "Sui Northern Gas", "Energy", None, None, ["sngp", "sui northern"]),
    ("SSGC", "Sui Southern Gas", "Energy", None, None, ["ssgc", "sui southern"]),
    ("APL", "Attock Petroleum Ltd", "Energy", None, None, ["apl", "attock petroleum"]),
    ("ATRL", "Attock Refinery Ltd", "Energy", None, None, ["atrl", "attock refinery"]),
    ("PRL", "Pakistan Refinery Ltd", "Energy", None, None, ["prl", "pakistan refinery"]),
    ("NRL", "National Refinery Ltd", "Energy", None, None, ["nrl", "national refinery"]),
    ("KEL", "K-Electric Ltd", "Energy", None, None, ["k-electric", "kel", "ke"]),
    ("NCPL", "Nishat Chunian Power", "Energy", None, None, ["ncpl", "nishat chunian power"]),
    ("NPL", "Nishat Power Ltd", "Energy", None, None, ["npl", "nishat power"]),
    ("CNERGY", "Cnergyico PK Ltd", "Energy", None, None, ["cnergy", "cnergyico", "byco"]),
    # Banking & Financial Services
    ("HBL", "Habib Bank Ltd", "Banking", None, None, ["hbl", "habib bank"]),
    ("UBL", "United Bank Ltd", "Banking", None, None, ["ubl", "united bank"]),
    ("MCB", "MCB Bank Ltd", "Banking", None, None, ["mcb", "mcb bank"]),
    ("MEBL", "Meezan Bank Ltd", "Banking", None, None, ["mebl", "meezan bank"]),
    ("NBP", "National Bank of Pakistan", "Banking", None, None, ["nbp", "national bank of pakistan"]),
    ("BAHL", "Bank Al Habib Ltd", "Banking", None, None, ["bahl", "bank al habib"]),
    ("BAFL", "Bank Alfalah Ltd", "Banking", None, None, ["bafl", "bank alfalah"]),
    ("ABL", "Allied Bank Ltd", "Banking", None, None, ["abl", "allied bank"]),
    ("BOP", "Bank of Punjab", "Banking", None, None, ["bop", "bank of punjab"]),
    ("AKBL", "Askari Bank Ltd", "Banking", None, None, ["akbl", "askari bank"]),
    ("FABL", "Faysal Bank Ltd", "Banking", None, None, ["fabl", "faysal bank"]),
    ("HMB", "Habib Metropolitan Bank", "Banking", None, None, ["hmb", "habib metropolitan"]),
    ("SCBPL", "Standard Chartered Pak", "Banking", None, None, ["scbpl", "standard chartered"]),
    ("SNBL", "Soneri Bank Ltd", "Banking", None, None, ["snbl", "soneri bank"]),
    ("JSBL", "JS Bank Ltd", "Banking", None, None, ["jsbl", "js bank"]),
    ("BIPL", "BankIslami Pakistan", "Banking", None, None, ["bipl", "bankislami"]),
    # Cement & Building Materials
    ("LUCK", "Lucky Cement Ltd", "Cement", None, None, ["luck", "lucky cement"]),
    ("DGKC", "D.G. Khan Cement", "Cement", None, None, ["dgkc", "dg khan cement", "d.g. khan"]),
    ("MLCF", "Maple Leaf Cement", "Cement", None, None, ["mlcf", "maple leaf cement"]),
    ("CHCC", "Cherat Cement Co", "Cement", None, None, ["chcc", "cherat cement"]),
    ("PIOC", "Pioneer Cement Ltd", "Cement", None, None, ["pioc", "pioneer cement"]),
    ("FCCL", "Fauji Cement Co", "Cement", None, None, ["fccl", "fauji cement"]),
    ("KOHC", "Kohat Cement Co", "Cement", None, None, ["kohc", "kohat cement"]),
    ("ACPL", "Attock Cement Pak", "Cement", None, None, ["acpl", "attock cement"]),
    ("BWCL", "Bestway Cement Ltd", "Cement", None, None, ["bwcl", "bestway cement"]),
    ("GWLC", "Gharibwal Cement", "Cement", None, None, ["gwlc", "gharibwal cement"]),
    ("THCCL", "Thatta Cement Co", "Cement", None, None, ["thccl", "thatta cement"]),
    ("ISL", "International Steels", "Cement", None, None, ["isl", "international steels"]),
    ("MUGHAL", "Mughal Iron & Steel", "Cement", None, None, ["mughal", "mughal iron"]),
    ("ASTL", "Amreli Steels Ltd", "Cement", None, None, ["astl", "amreli steels"]),
    # Fertilizer & Chemicals
    ("FFC", "Fauji Fertilizer Co", "Fertilizer", None, None, ["ffc", "fauji fertilizer"]),
    ("EFERT", "Engro Fertilizers Ltd", "Fertilizer", None, None, ["efert", "engro fertilizer"]),
    ("ENGRO", "Engro Corporation Ltd", "Fertilizer", None, None, ["engro", "engroh"]),
    ("FATIMA", "Fatima Fertilizer Co", "Fertilizer", None, None, ["fatima", "fatima fertilizer"]),
    ("EPCL", "Engro Polymer & Chem", "Fertilizer", None, None, ["epcl", "engro polymer"]),
    ("LOTCHEM", "Lotte Chemical Pak", "Fertilizer", None, None, ["lotchem", "lotte chemical"]),
    ("DOL", "Descon Oxychem Ltd", "Fertilizer", None, None, ["dol", "descon oxychem"]),
    ("ICI", "Lucky Core Industries", "Fertilizer", None, None, ["lucky core", "ici pakistan"]),
    ("ARPL", "Archroma Pakistan", "Fertilizer", None, None, ["arpl", "archroma"]),
    # Technology & Telecom
    ("SYS", "Systems Limited", "Technology", None, None, ["systems ltd", "systems limited"]),
    ("TRG", "TRG Pakistan Ltd", "Technology", None, None, ["trg pakistan", "trg"]),
    ("NETSOL", "NetSol Technologies", "Technology", None, None, ["netsol"]),
    ("AIRLINK", "Air Link Communication", "Technology", None, None, ["airlink", "air link"]),
    ("AVN", "Avanceon Ltd", "Technology", None, None, ["avn", "avanceon"]),
    ("OCTOPUS", "Octopus Digital", "Technology", None, None, ["octopus digital"]),
    ("PTC", "Pakistan Telecom (PTCL)", "Technology", None, None, ["ptcl", "ptc", "pakistan telecom"]),
    ("WTL", "WorldCall Telecom", "Technology", None, None, ["wtl", "worldcall"]),
    ("TELE", "Telecard Ltd", "Technology", None, None, ["telecard"]),
    # Automobile & Engineering
    ("INDU", "Indus Motor Co", "Automobile", None, None, ["indus motor", "toyota indus"]),
    ("HCAR", "Honda Atlas Cars", "Automobile", None, None, ["honda atlas", "hcar"]),
    ("SAZEW", "Sazgar Engineering", "Automobile", None, None, ["sazgar", "sazew"]),
    ("GHNI", "Ghandhara Industries", "Automobile", None, None, ["ghni", "ghandhara"]),
    ("MTL", "Millat Tractors Ltd", "Automobile", None, None, ["mtl", "millat tractors"]),
    ("AGTL", "Al-Ghazi Tractors", "Automobile", None, None, ["agtl", "al-ghazi"]),
    ("THALL", "Thal Limited", "Automobile", None, None, ["thall", "thal limited"]),
    ("PAEL", "Pak Elektron Ltd", "Automobile", None, None, ["pael", "pak elektron", "pel"]),
    # Pharmaceuticals
    ("SEARL", "The Searle Company", "Pharma", None, None, ["searle", "searl"]),
    ("GLAXO", "GlaxoSmithKline Pak", "Pharma", None, None, ["gsk", "glaxo"]),
    ("AGP", "AGP Limited", "Pharma", None, None, ["agp limited", "agp"]),
    ("FEROZ", "Ferozsons Labs", "Pharma", None, None, ["feroz", "ferozsons"]),
    ("HINOON", "Highnoon Laboratories", "Pharma", None, None, ["hinoon", "highnoon"]),
    ("IBLHL", "IBL HealthCare", "Pharma", None, None, ["iblhl", "ibl healthcare"]),
    # Food, FMCG & Consumer
    ("NESTLE", "Nestle Pakistan Ltd", "Food", None, None, ["nestle pakistan", "nestle"]),
    ("UNITY", "Unity Foods Ltd", "Food", None, None, ["unity foods"]),
    ("FFC", "Fauji Fertilizer Co", "Fertilizer", None, None, ["ffc", "fauji fertilizer"]),
    ("FFL", "Fauji Foods Ltd", "Food", None, None, ["ffl", "fauji foods"]),
    ("FCEPL", "FrieslandCampina Engro", "Food", None, None, ["fcepl", "frieslandcampina", "olpers"]),
    ("COLG", "Colgate-Palmolive Pak", "Food", None, None, ["colg", "colgate"]),
    ("UPFL", "Unilever Pakistan Foods", "Food", None, None, ["upfl", "unilever"]),
    ("NATF", "National Foods Ltd", "Food", None, None, ["natf", "national foods"]),
    ("TOMCL", "The Organic Meat Co", "Food", None, None, ["tomcl", "organic meat"]),
    ("TREET", "Treet Corporation", "Food", None, None, ["treet"]),
    ("PAKT", "Pakistan Tobacco Co", "Food", None, None, ["pakt", "pakistan tobacco"]),
    # Textile & Apparel
    ("ILP", "Interloop Limited", "Textile", None, None, ["interloop", "ilp"]),
    ("NML", "Nishat Mills Ltd", "Textile", None, None, ["nishat mills", "nml"]),
    ("NCL", "Nishat Chunian Ltd", "Textile", None, None, ["ncl", "nishat chunian"]),
    ("GATM", "Gul Ahmed Textile", "Textile", None, None, ["gatm", "gul ahmed"]),
    ("KTML", "Kohinoor Textile Mills", "Textile", None, None, ["ktml", "kohinoor textile"]),
    ("FCL", "Fast Cables Ltd", "Cement", None, None, ["fcl", "fast cables"]),
    ("IMAGE", "Image Pakistan Ltd", "Textile", None, None, ["image pakistan"]),
    # Insurance & Takaful
    ("JLICL", "Jubilee Life Insurance", "Insurance", None, None, ["jubilee life"]),
    ("AICL", "Adamjee Insurance Co", "Insurance", None, None, ["adamjee insurance"]),
    ("JGICL", "Jubilee General Ins", "Insurance", None, None, ["jubilee general"]),
    ("EFUG", "EFU General Insurance", "Insurance", None, None, ["efu general"]),
    ("EFUL", "EFU Life Assurance", "Insurance", None, None, ["efu life"]),
    ("PKGI", "Pakistan Reinsurance", "Insurance", None, None, ["pakri", "pakistan reinsurance"]),
]
# Deduplicate by symbol preserving order
_seen_syms = set()
PSX_COMPANIES = [c for c in PSX_COMPANIES if not (c[0] in _seen_syms or _seen_syms.add(c[0]))]

RSS_FEEDS = [
    ("Business Recorder", "https://www.brecorder.com/feeds/latest-news"),
    ("Dawn Business", "https://www.dawn.com/feeds/business"),
    ("Express Tribune", "https://tribune.com.pk/feed/business"),
]

_SECTOR_KEYWORDS = {
    "Energy": r"\b(oil|gas|petroleum|power|electricity|energy|refinery|circular debt|rlng|opec|brent|pso|ogdc|ppl|hubco)\b",
    "Banking": r"\b(bank|banks|banking|sbp|state bank|policy rate|interest rate|deposit|lending|kibor|remittance)\b",
    "Cement": r"\b(cement|clinker|construction|dispatches|coal price)\b",
    "Fertilizer": r"\b(fertilizer|urea|dap|agri|agriculture|engro|ffc)\b",
    "Technology": r"\b(it export|software|tech|telecom|digital|fintech|startup|ai)\b",
    "Automobile": r"\b(auto|car|vehicle|motorcycle|ev|toyota|honda|suzuki|sazgar|indus motor)\b",
    "Pharma": r"\b(pharma|medicine|drug|healthcare|drap)\b",
    "Food": r"\b(food|sugar|dairy|wheat|flour|rice|beverage|fmcg)\b",
    "Textile": r"\b(textile|cotton|apparel|garment|export|yarn)\b",
    "Insurance": r"\b(insurance|takaful|claim|policyholder)\b",
}


def fetch_symbol_history(symbol: str, range_: str = "2y", min_rows: int = 5):
    """Fetch OHLCV daily series from Yahoo Finance (.KA ticker)."""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}.KA?range={range_}&interval=1d"
    try:
        r = httpx.get(url, timeout=12, headers=HEADERS, follow_redirects=True)
        if r.status_code != 200:
            return symbol, None, f"HTTP {r.status_code}"
        payload = r.json()
        res = (payload.get("chart") or {}).get("result")
        if not res:
            return symbol, None, "Empty result"
        item = res[0]
        timestamps = item.get("timestamp") or []
        quote = ((item.get("indicators") or {}).get("quote") or [{}])[0]
        opens = quote.get("open") or []
        highs = quote.get("high") or []
        lows = quote.get("low") or []
        closes = quote.get("close") or []
        volumes = quote.get("volume") or []

        rows_by_date = {}
        for ts, o, h, l, c, v in zip(timestamps, opens, highs, lows, closes, volumes):
            if c is None or c <= 0:
                continue
            dt = datetime.fromtimestamp(ts, tz=timezone.utc)
            if dt.weekday() >= 5:
                continue
            day = dt.date().isoformat()
            c = round(float(c), 2)
            o = round(float(o), 2) if (o is not None and o > 0) else c
            h = round(max(float(h) if (h is not None and h > 0) else c, o, c), 2)
            l = round(min(float(l) if (l is not None and l > 0) else c, o, c), 2)
            vol = max(0, int(v)) if v is not None else 0
            rows_by_date[day] = (symbol, day, o, h, l, c, vol)

        # Incorporate latest regularMarketPrice into the latest bar if valid
        meta = item.get("meta") or {}
        live_price = meta.get("regularMarketPrice")
        live_ts = meta.get("regularMarketTime")
        if live_price and live_price > 0 and live_ts:
            dt = datetime.fromtimestamp(live_ts, tz=timezone.utc)
            if dt.weekday() < 5:
                day = dt.date().isoformat()
                lp = round(float(live_price), 2)
                if day in rows_by_date:
                    sym, d, o, h, l, _, vol = rows_by_date[day]
                    rows_by_date[day] = (sym, d, o, max(h, lp), min(l, lp), lp, vol)
                else:
                    rows_by_date[day] = (symbol, day, lp, lp, lp, lp, int(meta.get("regularMarketVolume") or 0))

        rows = [rows_by_date[d] for d in sorted(rows_by_date)]
        if len(rows) < min_rows:
            return symbol, None, "Too few trading days"
        return symbol, rows, None
    except Exception as e:
        return symbol, None, str(e)[:120]


def _parse_rss_date(raw: str | None) -> str:
    if not raw:
        return datetime.now(timezone.utc).date().isoformat()
    try:
        return parsedate_to_datetime(raw).date().isoformat()
    except Exception:
        return datetime.now(timezone.utc).date().isoformat()


def _match_symbol(title: str, available_symbols: dict[str, tuple]) -> str | None:
    low = title.lower()
    for sym, info in available_symbols.items():
        for kw in info["keywords"]:
            if re.search(r"\b" + re.escape(kw) + r"\b", low):
                return sym
    for sector, pat in _SECTOR_KEYWORDS.items():
        if re.search(pat, low):
            for sym, info in available_symbols.items():
                if info["sector"] == sector:
                    return sym
    return None


def fetch_live_news(available_symbols: dict[str, tuple], max_per_feed: int = 35):
    """Fetch live headlines from Pakistani business RSS feeds."""
    items = []
    errors = []
    seen = set()
    for source, url in RSS_FEEDS:
        try:
            r = httpx.get(url, timeout=10, headers=HEADERS, follow_redirects=True)
            if r.status_code != 200:
                errors.append(f"{source}: HTTP {r.status_code}")
                continue
            root = ET.fromstring(r.content)
            count = 0
            for node in root.findall(".//item"):
                if count >= max_per_feed:
                    break
                title = (node.findtext("title") or "").strip()
                link = (node.findtext("link") or "").strip()
                pub = _parse_rss_date(node.findtext("pubDate"))
                if not title or title.lower() in seen:
                    continue
                seen.add(title.lower())
                sym = _match_symbol(title, available_symbols)
                # Keep PSX/market/business relevant news, mapping general items to first stock if unmatched
                if not sym:
                    continue
                items.append((sym, pub, title[:280], source, link[:500]))
                count += 1
        except Exception as e:
            errors.append(f"{source}: {str(e)[:80]}")
    return items, errors


def read_meta():
    if META_PATH.exists():
        try:
            return json.loads(META_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "mode": "simulated",
        "source": data.SOURCE,
        "last_synced": None,
        "as_of": data.AS_OF.isoformat(),
        "stocks_fetched": 0,
        "stocks_failed": [],
        "news_fetched": 0,
        "news_errors": [],
    }


def _write_meta(meta: dict):
    META_PATH.parent.mkdir(parents=True, exist_ok=True)
    META_PATH.write_text(json.dumps(meta, indent=2), encoding="utf-8")


def sync_live_data(db_path=None):
    """Fetch real PSX prices + live news and atomically rebuild app.db."""
    target = Path(db_path) if db_path else data.DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)

    series = {}
    failed = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(fetch_symbol_history, c[0]): c for c in PSX_COMPANIES}
        for fut in as_completed(futures):
            sym, rows, err = fut.result()
            if rows:
                series[sym] = rows
            else:
                failed.append({"symbol": sym, "error": err})

    if not series:
        raise RuntimeError("Could not reach any live PSX stock feeds. Check internet connection.")

    company_map = {
        c[0]: {"name": c[1], "sector": c[2], "eps": c[3], "dividend": c[4], "keywords": c[5]}
        for c in PSX_COMPANIES
        if c[0] in series
    }

    news_rows, news_errors = fetch_live_news(company_map)

    tmp = target.with_suffix(".live.tmp")
    tmp.unlink(missing_ok=True)
    db = sqlite3.connect(tmp)
    db.executescript(data.SCHEMA)
    # Ensure url column exists on news_items for live clickable links
    cols = {r[1] for r in db.execute("PRAGMA table_info(news_items)")}
    if "url" not in cols:
        db.execute("ALTER TABLE news_items ADD COLUMN url TEXT")

    latest_date = max(rows[-1][1] for rows in series.values())
    source_label = "PSX Live (Yahoo Finance .KA)"

    db.executemany(
        "INSERT INTO companies VALUES (?,?,?,?,?,?)",
        [(sym, info["name"], info["sector"], info["eps"], info["dividend"], latest_date) for sym, info in company_map.items()],
    )

    for sym, rows in series.items():
        db.executemany("INSERT INTO prices_daily VALUES (?,?,?,?,?,?,?,?)", [(*r, source_label) for r in rows])
        columns = compute_all([r[5] for r in rows], [r[6] for r in rows])
        marks = ",".join("?" * (len(data.INDICATORS) + 2))
        db.executemany(
            f"INSERT INTO indicators_daily VALUES ({marks})",
            [(sym, r[1], *values) for r, values in zip(rows, zip(*columns.values()))],
        )

    db.executemany(
        "INSERT INTO news_items (symbol, published_at, headline, source, url) VALUES (?,?,?,?,?)",
        news_rows,
    )

    level, market_rows = 1000.0, []
    for day, move, rising, falling in db.execute(
        """SELECT trade_date, AVG(return_1d), SUM(return_1d > 0), SUM(return_1d < 0)
           FROM indicators_daily GROUP BY trade_date ORDER BY trade_date"""
    ).fetchall():
        level *= 1 + (move or 0) / 100
        market_rows.append((day, level, rising or 0, falling or 0))
    db.executemany("INSERT INTO market_daily VALUES (?,?,?,?)", market_rows)
    db.execute(f"PRAGMA user_version = {data.DATA_VERSION}")
    db.commit()
    db.close()
    os.replace(tmp, target)

    # Also auto-tag fetched news with rule-based sentiment in state.db
    try:
        sdb = data.connect()
        with sdb:
            for sym, _, headline, _, _ in news_rows:
                sent, reason = analysis.classify_headline(headline)
                sdb.execute(
                    "INSERT OR IGNORE INTO news_tags (symbol, headline, sentiment, reason, model) VALUES (?,?,?,?,?)",
                    (sym, headline, sent, reason, "rules-lexicon"),
                )
        sdb.close()
    except Exception as e:
        log.warning("Could not pre-tag live news: %s", e)

    meta = {
        "mode": "live",
        "source": source_label,
        "last_synced": datetime.now(timezone.utc).isoformat(),
        "as_of": latest_date,
        "stocks_fetched": len(series),
        "stocks_failed": failed,
        "news_fetched": len(news_rows),
        "news_errors": news_errors,
    }
    _write_meta(meta)
    return meta


def _fetch_latest_quote(symbol: str):
    """Lightweight intraday quote fetch (range=5d) for fast real-time updates."""
    return fetch_symbol_history(symbol, range_="5d", min_rows=1)


def refresh_live_quotes():
    """Fast real-time refresh: updates latest bars & indicators in place without wiping history."""
    meta = read_meta()
    if meta.get("mode") != "live":
        return sync_live_data()

    db = data.connect()
    symbols = [r[0] for r in db.execute("SELECT symbol FROM companies ORDER BY symbol")]
    db.close()

    updates = {}
    with ThreadPoolExecutor(max_workers=12) as pool:
        futures = {pool.submit(_fetch_latest_quote, sym): sym for sym in symbols}
        for fut in as_completed(futures):
            sym, rows, _ = fut.result()
            if rows:
                updates[sym] = rows

    if not updates:
        return meta

    db = data.connect()
    source_label = meta.get("source", "PSX Live (Yahoo Finance .KA)")
    latest_date = meta.get("as_of")
    with db:
        for sym, rows in updates.items():
            for r in rows:
                db.execute(
                    """INSERT INTO prices_daily (symbol, trade_date, open, high, low, close, volume, source)
                       VALUES (?,?,?,?,?,?,?,?)
                       ON CONFLICT(symbol, trade_date) DO UPDATE SET
                         high=MAX(high, excluded.high),
                         low=MIN(low, excluded.low),
                         close=excluded.close,
                         volume=MAX(volume, excluded.volume),
                         source=excluded.source""",
                    (*r, source_label),
                )
            hist = db.execute(
                "SELECT trade_date, close, volume FROM prices_daily WHERE symbol=? ORDER BY trade_date",
                (sym,),
            ).fetchall()
            if hist:
                cols = compute_all([h[1] for h in hist], [h[2] for h in hist])
                marks = ",".join("?" * (len(data.INDICATORS) + 2))
                # Update only the most recent 5 rows for speed
                for idx in range(max(0, len(hist) - 5), len(hist)):
                    vals = [cols[name][idx] for name in data.INDICATORS]
                    db.execute(
                        f"INSERT OR REPLACE INTO indicators_daily VALUES ({marks})",
                        (sym, hist[idx][0], *vals),
                    )
                if hist[-1][0] > (latest_date or ""):
                    latest_date = hist[-1][0]

        # Recompute market_daily for updated dates
        days = db.execute(
            """SELECT trade_date, AVG(return_1d), SUM(return_1d > 0), SUM(return_1d < 0)
               FROM indicators_daily GROUP BY trade_date ORDER BY trade_date"""
        ).fetchall()
        level, mrows = 1000.0, []
        for day, move, rising, falling in days:
            level *= 1 + (move or 0) / 100
            mrows.append((day, level, rising or 0, falling or 0))
        db.executemany("INSERT OR REPLACE INTO market_daily VALUES (?,?,?,?)", mrows)
    db.close()

    meta["last_synced"] = datetime.now(timezone.utc).isoformat()
    meta["as_of"] = latest_date
    meta["quotes_updated"] = len(updates)
    _write_meta(meta)
    return meta
