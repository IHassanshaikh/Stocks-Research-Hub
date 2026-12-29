<div align="center">

<img src="app/static/logo.jpg" alt="Stocks Research Hub Logo" width="84" style="border-radius:18px" />

# Stocks Research Hub

**Pakistan Stock Exchange Research on Delayed Closing Prices, Algorithmic Signal Engine & Hallucination-Proof AI Assistant**

[![MIT License](https://img.shields.io/badge/License-MIT-0b6b4f.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110%2B-009688.svg?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Vercel Ready](https://img.shields.io/badge/Deploy-Vercel-000000.svg?logo=vercel&logoColor=white)](https://vercel.com/)
[![ECWoC](https://img.shields.io/badge/Hackathon-ECWoC-257de0.svg)](https://ecwoc.devpost.com/)

*Built for **Elite Coders Winter of Code (ECWoC)** — transparent quantitative analysis, live Pakistani business news, and an AI research assistant that **cannot invent numbers**.*

<br />

<img src="docs/thumbnail.jpg" alt="Stocks Research Hub Banner" width="100%" />

</div>

---

## ✨ Key Features

| Module | What It Does |
|---|---|
| **Real PSX Market Data (delayed)** | Tracks about **100 major PSX companies** across 10 sectors with 2-year OHLCV history, market breadth and sector momentum. Prices are **delayed closing prices** from Yahoo Finance, not real-time quotes; the page shows the date of the newest close and checks for new prices every 60 seconds (`Auto: ON/OFF`). Splits are adjusted, and unexplained jumps are flagged. The index is an equal-weight average of the tracked stocks, not the KSE-100. |
| **Algorithmic Buy / Sell / Hold Engine** | Scores every stock from **-100 to +100** across **Trend**, **Momentum**, **Valuation/Mean Reversion**, **Volume/Risk**, and **News Sentiment** — outputting **Strong Buy / Buy / Hold / Sell / Strong Sell** verdicts, confidence %, Stop-Loss, Target 1 & 2, Risk/Reward ratio, and full bullet-by-bullet reasoning. |
| **Full Technical & ROI Analytics** | Computes **SMA 20/50/200**, **EMA 12/26**, **MACD & histogram**, **RSI (14)**, **Bollinger Bands (%B)**, **ATR (14)**, **30-day annualized volatility**, **volume ratio**, **20/60-day Support & Resistance**, **1D/1W/1M/3M/6M/1Y ROI**, **CAGR**, **Max Drawdown**, and **Sharpe Ratio**. |
| **Live Pakistani Business News** | Aggregates live RSS headlines from **Business Recorder**, **Dawn Business**, and **Express Tribune Business** with clickable source links and instant rule-based or AI sentiment tagging. |
| **Hallucination-Proof AI Assistant** | Supports **Gemini** and **Claude**. The AI writes placeholders (e.g. `{{rsi_14}}`) — a strict **number guard** rejects any invented digits, number words, or unverified claims, and injects exact values directly from SQLite. Includes a **local algorithmic fallback** when no API key is configured. |
| **Screener & Strategy Backtester** | Build custom multi-rule screens or describe what you want in plain English, export CSV, compare 2–4 stocks side-by-side, and **backtest rules monthly** on historical prices with transaction costs. |
| **User Accounts** | Sign up/log in to save **Watchlists** (with notes), **Saved Screens**, and **Price/Indicator Alerts**. |

---

## 📸 Screenshots

### Market Dashboard
> Live market index, breadth, Top Buy & Top Sell algorithmic signals, sector 1-month returns, and latest live headlines.

![PSX Research Hub Dashboard](docs/screenshots/dashboard.png)

### Algorithmic Buy / Sell / Hold Signals
> Filterable, sortable signal board with KPI summary cards, composite score bars (`-100` to `+100`), confidence %, ROI, Target/Stop levels, and primary reasoning.

![PSX Research Hub Signals](docs/screenshots/signals.png)

### Stock Deep-Dive & Reasoning Breakdown
> Complete algorithmic verdict, Stop-Loss / Target 1 / Target 2 / Risk-Reward ratio, ROI grid, technical charts, AI summary, and live number-guard tester.

![PSX Research Hub Stock Detail](docs/screenshots/stock-detail.png)

### Live Pakistani Business News
> Clickable live headlines from Business Recorder, Dawn Business, and Express Tribune with instant or AI sentiment tagging.

![PSX Research Hub Live News](docs/screenshots/news.png)

---

## 🧠 How the Algorithmic Signal Engine Works

Every stock is evaluated deterministically by [`app/analysis.py`](app/analysis.py) on a **-100 to +100** composite score:

1. **Trend (±35 pts):** Price vs SMA 20 / 50 / 200 and Golden Cross (`SMA 50 > SMA 200`) / Death Cross structure.
2. **Momentum (±30 pts):** MACD histogram & fresh crossovers + Wilder's RSI (14) zone (oversold `<30`, healthy bullish `45–65`, overbought `>72`).
3. **Mean Reversion & Valuation (±15 pts):** Bollinger Band `%B` position + P/E & Dividend Yield when available.
4. **Volume & Risk-Adjusted ROI (±10 pts):** Volume surge confirmation (`>1.4×` 20-day avg), Sharpe ratio, and high-volatility caution penalty.
5. **News Sentiment (±10 pts):** Net sentiment of headlines that name the company. General sector news is shown but does not change any company's score.

Confidence % shows how far these five parts agree. It is not the probability of being right.

| Score Range | Verdict |
|---|---|
| `+45` to `+100` | **Strong Buy** |
| `+18` to `+44` | **Buy** |
| `-17` to `+17` | **Hold** |
| `-44` to `-18` | **Sell** |
| `-100` to `-45` | **Strong Sell** |

---

## 🛡️ How the Number Guard Works

AI models can hallucinate financial numbers. Our guard ([`app/guard.py`](app/guard.py)) prevents that:
1. Code extracts verified database facts (`close`, `rsi_14`, `gap_sma_200`, `return_1m`, etc.).
2. The AI must reference facts exclusively via placeholders like `{{rsi_14}}`.
3. Code **rejects** any response containing raw digits, number words (`twenty`, `percent`, `doubled`), unknown placeholders, or banned advice phrases.
4. Approved text has placeholders replaced with live database values and dates.
5. The guard proves where each number came from. It cannot prove that the words around a number are a fair reading of it.
6. You can try to break it yourself on any stock page in the **Guard Tester** box!

---

## 🏗️ Architecture & Project Structure

```text
Psx Research Hub/
├── api/
│   └── index.py              # Vercel serverless FastAPI entrypoint
├── app/
│   ├── main.py               # FastAPI routes, middleware, CSP & API endpoints
│   ├── live.py               # Live PSX (.KA) fetcher, RSS aggregator & fast quote refresher
│   ├── analysis.py           # Technical indicators, ROI, risk/reward & Buy/Sell/Hold engine
│   ├── indicators.py         # Pure Python SMA, RSI, volatility, return & volume math
│   ├── data.py               # SQLite schema & queries (app.db + state.db)
│   ├── guard.py              # Strict number & advice guard for AI outputs
│   ├── ai.py                 # Stock summary, plain-language screener, assistant & news tagger
│   ├── llm.py                # Unified Gemini / Claude structured output client
│   ├── screener.py           # Neutral multi-rule stock screener
│   ├── market.py             # Market overview, backtester & data integrity checks
│   ├── rules_assistant.py    # Assistant answers from fixed rules, without AI
│   ├── limits.py             # PSX daily price limit, used to spot splits and bad prices
│   ├── auth.py               # Salted password hashing, sessions & rate limiter
│   └── static/               # Zero-build vanilla HTML / CSS / ES-module JS frontend
│       ├── index.html
│       ├── style.css
│       ├── app.js            # Router, navigation & 60s auto-live polling
│       ├── core.js           # Shared UI helpers, charts, tables & signal badges
│       ├── market.js         # Dashboard, Signals, All Stocks, Stock Detail, Live News
│       ├── research.js       # Screener, Compare, Strategy Test, Assistant
│       └── mine.js           # Account, Watchlist, Saved Screens, Alerts
├── docs/screenshots/         # README screenshots
├── tests/                    # pytest unit, integration & regression tests (no network needed)
├── .env.example              # Optional AI API key template
├── vercel.json               # Vercel deployment configuration
├── requirements.txt
└── LICENSE                   # MIT License
```

---

## 🚀 Running Locally

### 1. Clone the repository
```bash
git clone https://github.com/IHassanshaikh/Stocks-Research-Hub.git
cd Stocks-Research-Hub
```

### 2. Create a virtual environment & install dependencies
**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 3. (Optional) Enable AI Summaries & Assistant
Copy `.env.example` to `.env` and add a **Gemini** or **Claude** API key:
```env
GEMINI_API_KEY=your_key_here
# OR for Claude:
# LLM_PROVIDER=claude
# ANTHROPIC_API_KEY=your_key_here
```
> *No API key? Everything still works — summaries, screener parsing, news sentiment tagging, and the assistant automatically fall back to the local algorithmic engine.*

### 4. Start the server
Make sure you run from inside the project folder so Python finds `app`:

**Windows (PowerShell):**
```powershell
cd "d:\Psx Research Hub"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

**macOS / Linux:**
```bash
uvicorn app.main:app --reload
```

Open **http://127.0.0.1:8000** in your browser and click **Sync live** in the top bar to fetch real (delayed) PSX prices & news. The app then checks for new prices every 60 seconds (`Auto: ON`).

### 5. Run the test suite
```bash
pytest -q
```

---

## ☁️ Deploying on Vercel

This repository includes [`vercel.json`](vercel.json) and [`api/index.py`](api/index.py) configured for Vercel's Python runtime (`@vercel/python`).

1. Push this repository to GitHub.
2. Go to [vercel.com/new](https://vercel.com/new) and import your GitHub repo.
3. Under **Environment Variables**, optionally add:
   - `GEMINI_API_KEY` (or `ANTHROPIC_API_KEY` + `LLM_PROVIDER=claude`)
4. Click **Deploy**.

> **Note on serverless storage:** When `VERCEL` is detected, SQLite writes automatically route to `/tmp/psx_data`. Every server instance has its own temporary disk, so each one loads real prices by itself when it starts, and again after 12 hours. If the price source is down, the page says so and shows simulated data until it recovers.
>
> **Accounts do not last on Vercel.** Accounts, watchlists, saved screens and alerts are kept on that temporary disk: they can disappear at any time, and a visitor may be logged out when another instance answers. The site tells users this. Permanent accounts need a hosted database such as PostgreSQL. Rate limits are also counted per instance.

---

## 🔌 Key API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/overview` | Market index, breadth, gainers/losers, sectors & latest news |
| `GET` | `/api/signals` | Ranked Buy / Sell / Hold signals for all tracked stocks |
| `GET` | `/api/stocks` | Full stock directory with indicators & sparkline history |
| `GET` | `/api/stocks/{symbol}` | Stock details, price history, news & sector peers |
| `GET` | `/api/stocks/{symbol}/analysis` | Deep-dive algorithmic breakdown, ROI, levels & reasoning |
| `GET` | `/api/stocks/{symbol}/summary` | Guarded AI (or template) stock summary |
| `POST` | `/api/stocks/{symbol}/guard` | Test arbitrary text against the number & advice guard |
| `POST` | `/api/live/sync` | Fetch full 2-year OHLCV history + live RSS news |
| `POST` | `/api/live/quotes` | Fetch the last five days only and update what changed (repeat calls within a minute are skipped) |
| `GET` | `/api/news` | All synced headlines with sentiment & source URLs |
| `POST` | `/api/news/tag-rules` | Instant rule-based sentiment tagging (no AI key needed) |
| `POST` | `/api/screen` / `/api/screen/parse` | Rule-based & plain-English stock screening |
| `POST` | `/api/backtest` | Historical monthly-rebalanced strategy backtest |
| `POST` | `/api/assistant` | Guarded AI assistant with local algorithmic fallback |

---

## ⚠️ Disclaimer

This is an **open-source, educational project** submitted to **Elite Coders Winter of Code (ECWoC)**.
- Live market prices are pulled from publicly accessible delayed Yahoo Finance `.KA` endpoints; news headlines link directly to Business Recorder, Dawn Business, and Express Tribune RSS feeds.
- Algorithmic **Buy / Sell / Hold** signals, targets, and stop-losses are generated solely by transparent mathematical rules for **educational and research purposes only**. They do **not** constitute licensed financial or investment advice.
- Commercial redistribution of PSX market data requires a direct licence from the Pakistan Stock Exchange or an authorised vendor. See [`DATA_SOURCES.md`](DATA_SOURCES.md) for details.

---

## 📄 License

Distributed under the [MIT License](LICENSE).
