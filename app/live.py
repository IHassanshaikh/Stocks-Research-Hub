"""Real PSX prices and Pakistani business news.

Prices come from Yahoo Finance (.KA tickers). They are delayed: in practice each day's
close appears some time after the market shuts, so nothing here is a real-time quote.
Headlines come from public RSS feeds. All outside fetching stays in this module, so the
source can be swapped (for example, for a licensed PSX feed).
"""
import logging
import os
import re
import sqlite3
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, TimeoutError as Timeout, as_completed
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import httpx

from . import analysis, data
from .indicators import compute_all
from .limits import DAY_LIMIT, beyond_limit

log = logging.getLogger("psx.live")

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
SOURCE = "PSX prices from Yahoo Finance (delayed)"
PKT = timezone(timedelta(hours=5))  # Pakistan has no daylight saving time
FETCH_SECONDS = 25  # give up on slow symbols after this long
FULL_SYNC_HOURS = 12  # after this, a refresh fetches the whole history again
HOSTED = bool(os.environ.get("VERCEL"))  # each server instance there starts with an empty temporary disk


class SyncFailed(Exception):
    """No prices could be fetched. The message is safe to show to users."""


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
    ("KEL", "K-Electric Ltd", "Energy", None, None, ["k-electric", "kel"]),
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
    ("ENGROH", "Engro Holdings Ltd", "Fertilizer", None, None, ["engro holdings", "engro corporation", "engro corp"]),
    ("FATIMA", "Fatima Fertilizer Co", "Fertilizer", None, None, ["fatima", "fatima fertilizer"]),
    ("EPCL", "Engro Polymer & Chem", "Fertilizer", None, None, ["epcl", "engro polymer"]),
    ("LOTCHEM", "Noventra (was Lotte Chemical)", "Fertilizer", None, None, ["lotchem", "lotte chemical", "noventra"]),
    ("DOL", "Descon Oxychem Ltd", "Fertilizer", None, None, ["dol", "descon oxychem"]),
    ("LCI", "Lucky Core Industries", "Fertilizer", None, None, ["lucky core", "ici pakistan"]),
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
    ("PAKRI", "Pakistan Reinsurance", "Insurance", None, None, ["pakri", "pakistan reinsurance"]),
    ("PKGI", "Pakistan General Insurance", "Insurance", None, None, ["pkgi", "pakistan general insurance"]),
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
    "Technology": r"\b(it export|software|tech|telecom|digital|fintech|startups?)\b",
    "Automobile": r"\b(auto|car|vehicle|motorcycle|toyota|honda|suzuki|sazgar|indus motor)\b",
    "Pharma": r"\b(pharma\w*|medicines?|healthcare|drap)\b",
    "Food": r"\b(food|sugar|dairy|wheat|flour|rice|beverage|fmcg)\b",
    "Textile": r"\b(textiles?|cotton|apparel|garments?|yarn)\b",
    "Insurance": r"\b(insurance|insurers?|takaful|policyholders?)\b",
}


# ---------- cleaning ----------

SPLIT_RATIOS = (2, 2.5, 3, 4, 5, 10)


def _split_scale(before, after):
    """1/5 when a price fell to a fifth, 5 when it rose fivefold, otherwise 1.

    Trading cannot move a price that far in a day, so such a step is a share split, or the
    source mixing prices from before and after one."""
    if not beyond_limit(before, after):
        return 1
    ratio = after / before
    for k in SPLIT_RATIOS:
        if abs(ratio * k - 1) <= DAY_LIMIT:
            return 1 / k
        if abs(ratio / k - 1) <= DAY_LIMIT:
            return k
    return 1


def adjust_splits(rows):
    """Put every bar on the same scale as the newest one. Returns (rows, bars changed).

    Steps that do not match a split ratio, such as a bonus or rights issue, are left as they are."""
    out, scale, changed = [], 1.0, 0
    for i in range(len(rows) - 1, -1, -1):
        symbol, day, o, h, l, c, volume = rows[i]
        if i + 1 < len(rows):
            scale *= _split_scale(c, rows[i + 1][5])
        o, h, l = (x * _split_scale(x, c) for x in (o, h, l))  # a bar can mix both scales too
        if abs(scale - 1) > 1e-9:
            changed += 1
            o, h, l, c, volume = o * scale, h * scale, l * scale, c * scale, int(volume / scale)
        o, h, l, c = (round(x, 2) for x in (o, h, l, c))
        out.append((symbol, day, o, max(o, h, l, c), min(o, h, l, c), c, volume))
    return out[::-1], changed


def drop_closed_days(series):
    """The source repeats the last price on market holidays. A day on which nothing traded is not a trading day."""
    traded = {row[1] for rows in series.values() for row in rows if row[6] > 0}
    return {s: kept for s, rows in series.items() if (kept := [r for r in rows if r[1] in traded])}


# ---------- fetching ----------

def parse_history(symbol, item):
    """Turn one Yahoo chart result into rows of (symbol, date, open, high, low, close, volume)."""
    quote = ((item.get("indicators") or {}).get("quote") or [{}])[0]
    columns = [quote.get(k) or [] for k in ("open", "high", "low", "close", "volume")]
    ok = lambda x: x is not None and x > 0
    rows = {}
    for ts, o, h, l, c, v in zip(item.get("timestamp") or [], *columns):
        day = datetime.fromtimestamp(ts, tz=PKT).date()
        if not ok(c) or day.weekday() >= 5:
            continue
        c = round(float(c), 2)
        if c <= 0:
            continue
        o = round(float(o), 2) if ok(o) else c
        h = round(max(float(h) if ok(h) else c, o, c), 2)
        l = round(min(float(l) if ok(l) else c, o, c), 2)
        rows[day.isoformat()] = (symbol, day.isoformat(), o, h, l, c, max(0, int(v or 0)))
    # The latest price, but only if it is newer than the bars. For PSX this field can be years old.
    meta = item.get("meta") or {}
    price, when = meta.get("regularMarketPrice"), meta.get("regularMarketTime")
    if rows and ok(price) and when:
        day = datetime.fromtimestamp(when, tz=PKT).date()
        if day.isoformat() > max(rows) and day.weekday() < 5:
            p = round(float(price), 2)
            rows[day.isoformat()] = (symbol, day.isoformat(), p, p, p, p, int(meta.get("regularMarketVolume") or 0))
    return [rows[d] for d in sorted(rows)]


def fetch_symbol_history(symbol: str, range_: str = "2y", min_rows: int = 5):
    """Daily prices for one stock: (symbol, rows, None), or (symbol, None, reason)."""
    reason = "No answer"
    for host in ("query1", "query2"):  # the source sometimes says 404 for a stock it has, so ask twice
        try:
            r = httpx.get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{symbol}.KA",
                          params={"range": range_, "interval": "1d"}, timeout=5, headers=HEADERS, follow_redirects=True)
            if r.status_code != 200:
                reason = f"HTTP {r.status_code}"
                continue
            result = (r.json().get("chart") or {}).get("result")
            rows = parse_history(symbol, result[0]) if result else []
            if len(rows) >= min_rows:
                return symbol, rows, None
            reason = "Too few trading days"
        except httpx.HTTPError as error:
            reason = type(error).__name__
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            log.warning("Unreadable prices for %s: %s", symbol, error)
            reason = "Unreadable answer"
    return symbol, None, reason


def _fetch_many(symbols, **options):
    """Fetch side by side, and stop waiting after FETCH_SECONDS."""
    series, failed = {}, {s: "Timed out" for s in symbols}
    pool = ThreadPoolExecutor(max_workers=16)
    futures = [pool.submit(fetch_symbol_history, s, **options) for s in symbols]
    try:
        for future in as_completed(futures, timeout=FETCH_SECONDS):
            symbol, rows, reason = future.result()
            if rows:
                series[symbol] = rows
                del failed[symbol]
            else:
                failed[symbol] = reason
    except Timeout:
        log.warning("Price fetch stopped after %s seconds", FETCH_SECONDS)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return series, [{"symbol": s, "error": why} for s, why in failed.items()]


def _parse_rss_date(raw):
    """The date of a headline in Pakistan, or None. A missing date is never replaced with today's."""
    try:
        when = parsedate_to_datetime(raw or "")
    except (ValueError, TypeError, IndexError):
        return None
    when = when.astimezone(PKT) if when.tzinfo else when
    return when.date().isoformat() if when.date() <= datetime.now(PKT).date() + timedelta(days=1) else None


# These tickers are also ordinary words or names, so they count only in capitals.
_WORD_TICKERS = {"luck", "fatima", "mughal", "feroz", "image", "treet", "unity"}


def match_news(title, companies):
    """(symbol, sector) for a headline. General sector news gets a sector and no symbol,
    so it is never counted as news about one company."""
    low = title.lower()
    for symbol, info in companies.items():
        for word in info["keywords"]:
            capitals = " " not in word and (len(word) <= 4 or word in _WORD_TICKERS)
            if re.search(r"\b" + re.escape(word.upper() if capitals else word) + r"\b", title if capitals else low):
                return symbol, info["sector"]
    for sector, pattern in _SECTOR_KEYWORDS.items():
        if re.search(pattern, low):
            return None, sector
    return None, None


def fetch_live_news(companies, max_per_feed: int = 35):
    """Rows of (symbol or None, date, headline, feed, link, sector), and a list of feeds that failed."""
    items, errors, seen = [], [], set()
    for source, url in RSS_FEEDS:
        try:
            r = httpx.get(url, timeout=8, headers=HEADERS, follow_redirects=True)
            if r.status_code != 200:
                errors.append(f"{source}: HTTP {r.status_code}")
                continue
            nodes = ET.fromstring(r.content).findall(".//item")
        except (httpx.HTTPError, ET.ParseError, ValueError) as error:
            errors.append(f"{source}: {type(error).__name__}")
            continue
        count = 0
        for node in nodes:
            title = " ".join((node.findtext("title") or "").split())
            link = (node.findtext("link") or "").strip()
            published = _parse_rss_date(node.findtext("pubDate"))
            if count >= max_per_feed or not title or not published or title.lower() in seen:
                continue
            symbol, sector = match_news(title, companies)
            if not sector:
                continue
            seen.add(title.lower())
            link = link if link.startswith(("https://", "http://")) and len(link) <= 500 else None
            items.append((symbol, published, title[:280], source, link, sector))
            count += 1
    return items, errors


# ---------- status ----------

def days_behind(as_of, now=None):
    """Finished weekdays since `as_of`. Public holidays count too, so one or two is normal."""
    now = (now or datetime.now(PKT)).astimezone(PKT)
    last_done = now.date() if now.hour >= 18 else now.date() - timedelta(days=1)
    day, count = date.fromisoformat(as_of), 0
    while day < last_done and count < 99:
        day += timedelta(days=1)
        count += day.weekday() < 5
    return count


def public_meta(db):
    """Where the data comes from and how old it is, for the API and the page."""
    meta = data.read_meta(db)
    real = meta["mode"] == "live"
    behind = days_behind(meta["as_of"]) if real else 0
    return {**meta, "delayed": real, "days_behind": behind, "stale": behind >= 4,
            "live_error": None if real else _last_error, "storage": "temporary" if HOSTED else "local"}


def read_meta():
    db = data.connect()
    try:
        return public_meta(db)
    finally:
        db.close()


# ---------- storing ----------

_busy = threading.Lock()  # one sync at a time
_last_try = {"full": 0.0, "quotes": 0.0}
_last_error = None


def _store_stock(db, symbol, rows):
    """Replace every bar and indicator of one stock."""
    db.execute("DELETE FROM prices_daily WHERE symbol = ?", (symbol,))
    db.execute("DELETE FROM indicators_daily WHERE symbol = ?", (symbol,))
    db.executemany("INSERT INTO prices_daily VALUES (?,?,?,?,?,?,?,?)", [(*r, SOURCE) for r in rows])
    columns = compute_all([r[5] for r in rows], [r[6] for r in rows])
    marks = ",".join("?" * (len(data.INDICATORS) + 2))
    db.executemany(f"INSERT INTO indicators_daily VALUES ({marks})",
                   [(symbol, r[1], *values) for r, values in zip(rows, zip(*columns.values()))])


def _store_market(db):
    """Equal-weight index and breadth, worked out from the stocks."""
    level, rows = 1000.0, []
    for day, move, rising, falling in db.execute(
            """SELECT trade_date, AVG(return_1d), SUM(return_1d > 0), SUM(return_1d < 0)
               FROM indicators_daily GROUP BY trade_date ORDER BY trade_date""").fetchall():
        level *= 1 + (move or 0) / 100
        rows.append((day, level, rising or 0, falling or 0))
    db.execute("DELETE FROM market_daily")
    db.executemany("INSERT INTO market_daily VALUES (?,?,?,?)", rows)


def _stored_rows(symbols=None):
    """Bars already saved from an earlier real sync."""
    out = {}
    if Path(data.DB_PATH).exists():
        db = data.connect()
        try:
            if data.read_meta(db)["mode"] == "live":
                for r in db.execute("SELECT symbol, trade_date, open, high, low, close, volume FROM prices_daily ORDER BY symbol, trade_date"):
                    if symbols is None or r["symbol"] in symbols:
                        out.setdefault(r["symbol"], []).append(tuple(r))
        except sqlite3.OperationalError:  # a file from an older version
            pass
        finally:
            db.close()
    return out


def _swap(tmp, target):
    """Put the finished database in place. Windows refuses to replace a file that a request is reading,
    so then the contents are copied in, which SQLite does as one transaction."""
    try:
        os.replace(tmp, target)
    except PermissionError:
        source, dest = sqlite3.connect(tmp), sqlite3.connect(target, timeout=10)
        source.backup(dest)
        source.close()
        dest.close()
        tmp.unlink(missing_ok=True)


def sync_live_data():
    """Fetch two years of prices and the latest news, and rebuild app.db from them."""
    target = Path(data.DB_PATH)
    target.parent.mkdir(parents=True, exist_ok=True)
    series, failed = _fetch_many([c[0] for c in PSX_COMPANIES])
    if len(series) < len(PSX_COMPANIES) / 2:  # too few to describe the market
        raise SyncFailed("The price source is not answering properly. Try again in a few minutes.")
    kept = _stored_rows({f["symbol"] for f in failed})  # a stock that fails this time keeps its older prices
    series = drop_closed_days({**kept, **series})
    adjusted = {}
    for symbol, rows in series.items():
        series[symbol], changed = adjust_splits(rows)
        if changed:
            adjusted[symbol] = changed
    companies = {c[0]: {"name": c[1], "sector": c[2], "eps": c[3], "dividend": c[4], "keywords": c[5]}
                 for c in PSX_COMPANIES if c[0] in series}
    news, news_errors = fetch_live_news(companies)
    as_of = max(rows[-1][1] for rows in series.values())
    meta = {"mode": "live", "source": SOURCE, "last_synced": datetime.now(timezone.utc).isoformat(),
            "last_full_sync": time.time(), "as_of": as_of, "stocks_fetched": len(series) - len(kept),
            "stocks_failed": failed, "news_fetched": len(news), "news_errors": news_errors,
            "news_sources": sorted({n[3] for n in news}), "split_adjusted": adjusted}

    tmp = target.with_suffix(".live.tmp")
    tmp.unlink(missing_ok=True)
    db = sqlite3.connect(tmp)
    try:
        db.executescript(data.SCHEMA)
        db.executemany("INSERT INTO companies VALUES (?,?,?,?,?,?)",
                       [(s, i["name"], i["sector"], i["eps"], i["dividend"], as_of) for s, i in companies.items()])
        for symbol, rows in series.items():
            _store_stock(db, symbol, rows)
        db.executemany("INSERT INTO news_items (symbol, published_at, headline, source, url, sector) VALUES (?,?,?,?,?,?)", news)
        _store_market(db)
        data.write_meta(db, meta)
        db.execute(f"PRAGMA user_version = {data.DATA_VERSION}")
        db.commit()
    finally:
        db.close()
    _swap(tmp, target)

    db = data.connect()
    try:
        tag_by_rules(db)
    finally:
        db.close()
    return meta


def tag_by_rules(db):
    """Tag every untagged headline by keywords. Returns how many were tagged."""
    todo = [n for n in data.news(db) if not n["sentiment"]]
    with db:
        db.executemany("INSERT OR IGNORE INTO news_tags VALUES (?,?,?,?,?)",
                       [(n["symbol"] or "", n["headline"], *analysis.classify_headline(n["headline"]), data.RULES_MODEL) for n in todo])
    return len(todo)


def refresh_live_quotes():
    """Fetch the last few days only, and update the stocks whose bars changed."""
    db = data.connect()
    try:
        meta = data.read_meta(db)
    finally:
        db.close()
    if meta["mode"] != "live" or time.time() - meta.get("last_full_sync", 0) > FULL_SYNC_HOURS * 3600:
        return sync_live_data()
    stored = _stored_rows()
    fresh, failed = _fetch_many(list(stored), range_="5d", min_rows=1)
    if len(fresh) < len(stored) / 2:
        raise SyncFailed("The price source is not answering properly. The prices shown are from the last successful update.")
    known_days = {r[1] for rows in stored.values() for r in rows}
    traded = known_days | {r[1] for rows in fresh.values() for r in rows if r[6] > 0}
    changed = {}
    for symbol, new in fresh.items():
        bars = {r[1]: r for r in stored[symbol]} | {r[1]: r for r in new if r[1] in traded}
        rows, _ = adjust_splits([bars[d] for d in sorted(bars)])
        if rows != stored[symbol]:
            changed[symbol] = rows
    db = data.connect()
    try:
        with db:
            for symbol, rows in changed.items():
                _store_stock(db, symbol, rows)
            if changed:
                _store_market(db)
            meta |= {"as_of": db.execute("SELECT MAX(trade_date) FROM prices_daily").fetchone()[0],
                     "last_synced": datetime.now(timezone.utc).isoformat(),
                     "quotes_updated": len(changed), "quotes_failed": failed}
            data.write_meta(db, meta)
    finally:
        db.close()
    return meta


# ---------- entry points used by the API ----------

def _pause(kind):
    """Anyone can press the button, so repeated presses must not hammer the source."""
    if kind == "full":
        return 60
    now = datetime.now(PKT)
    return 55 if now.weekday() < 5 and 9 <= now.hour < 20 else 900  # prices hardly change when the market is shut


def update(kind):
    """Run a "full" sync or a "quotes" refresh, unless one ran just now or is still running."""
    global _last_error
    recent = lambda: time.monotonic() - _last_try[kind] < _pause(kind) if _last_try[kind] else False
    if recent():
        return {**read_meta(), "skipped": True}
    with _busy:  # a second caller waits, then sees the finished result
        if recent():
            return {**read_meta(), "skipped": True}
        _last_try[kind] = time.monotonic()
        try:
            sync_live_data() if kind == "full" else refresh_live_quotes()
            _last_error = None
        except SyncFailed as error:
            _last_error = str(error)
            raise
        except Exception:
            log.exception("Live update failed")
            _last_error = "The live update failed. Try again in a few minutes."
            raise SyncFailed(_last_error) from None
    return {**read_meta(), "skipped": False}


def start():
    """Prepare both database files when the app starts."""
    if HOSTED and not Path(data.DB_PATH).exists():
        data.prepare_state()
        try:
            update("full")
        except SyncFailed as error:
            log.warning("Real prices not loaded at start: %s", error)
    data.prepare()


def ensure_real_data():
    """On the hosted site every new server instance starts empty, so it loads real prices by itself.
    Without this, one request could show real companies and the next one simulated companies."""
    if not HOSTED:
        return
    meta = read_meta()
    if meta["mode"] != "live" or time.time() - meta.get("last_full_sync", 0) > FULL_SYNC_HOURS * 3600:
        try:
            update("full")
        except SyncFailed as error:
            log.warning("Real prices not loaded: %s", error)
