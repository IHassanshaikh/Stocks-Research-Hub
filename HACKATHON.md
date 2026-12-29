# Hackathon Plan: PSX Research Hub

**This is the active plan.** Where it differs from the other documents, follow this one. `PLAN.md` is the later, commercial version.

Assumes a 48-hour event and a team of 2 to 4. For 24 hours, build only the "Must have" list.

## Run it

First time only:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

Start the app, then open http://localhost:8000:

```powershell
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

- **Without an AI key**, the app still works: it uses keyword matching and template summaries, and says so on the page.
- **To connect Gemini**, copy `.env.example` to `.env`, paste your key after `GEMINI_API_KEY=`, save, and restart the app. Never commit `.env`; `.gitignore` already excludes it.
- **To use Claude instead**, set `LLM_PROVIDER=claude` and `ANTHROPIC_API_KEY` in `.env`, or sign in with `ant auth login`.
- **Before the demo**, save the AI summaries: `.venv\Scripts\python -m app.warm` for all 60 stocks, or add symbols such as `INDVX PNJFX`. Gemini's free tier allows about 5 a minute and only 20 a day on the main model. For more, first run `$env:LLM_MODEL_SUMMARY="gemini-3.5-flash-lite"` in the same window: the wording is plainer and the page shows which model wrote it. Saved stocks are skipped; rerun it if any line says `NOT SAVED`.
- **Tests:** `.venv\Scripts\python -m pytest -q`
- **Rebuild the data** after changing `app/data.py`: raise `DATA_VERSION` in that file and restart. Accounts, saved items and AI results are in `data/state.db` and are kept. Do not delete that file.

### What is built

| Section | What it does |
|---|---|
| Dashboard | Market index, rising and falling stocks, biggest moves, sectors, headlines, your watchlist |
| All stocks | 60 companies in 10 sectors, with filters and sorting |
| Stock page | Chart, AI summary, guard test box, RSI, headlines, all values, sector peers |
| News | 180 headlines with filters and AI sentiment tags |
| Screener | Plain-language request, 5 ready-made screens, 11 measures plus sector, CSV download, saving |
| Compare | 2 to 4 stocks on one chart and side by side |
| Strategy test | Follows your rules monthly on past prices, after costs, against holding every stock |
| Assistant | Answers questions about the data; every figure is attached by code |
| Watchlist, Saved screens, Alerts, Account | Need a login. Alerts show on the page; no emails are sent |
| Learn, System status | Plain explanations; data counts and checks |

**Limits:** a new local copy starts with simulated data. After **Sync live**, and on the hosted site, prices are real PSX closes from Yahoo Finance, delayed. The page label always says which. P/E and dividend rules cannot be strategy-tested, because only current earnings are stored. There is no password reset, and accounts live only on this computer. On the hosted site they are temporary and can disappear at any time.

## 1. Pitch

> New investors in Pakistan face scattered data and stock tips. PSX Research Hub lets you ask for stocks in plain words, shows exactly why each one matched, and explains it with an AI that cannot make up numbers.

**What makes it different:** the AI never types a number. It writes placeholders, and our code fills them from the database. Any reply containing its own digits is rejected.

## 2. Scope

**Must have**
1. Sample dataset: 60 fictional companies, 2 years of daily prices, basic fundamentals, a few headlines each
2. Indicators: SMA 50 and 200, RSI(14), 30-day volatility, 1-month and 1-year return
3. Screener: 5 rules (price vs SMA, RSI, return, volatility, sector), showing the actual values that matched
4. Stock page: price chart, indicators, headlines, AI summary
5. AI summary: positives, negatives, risks, missing data
6. Number guard: placeholders filled by code, invented numbers rejected
7. Data date, "simulated data" label and disclaimer on every page

**Should have**
- Plain-language screening: "calm stocks above their 200-day average" becomes rules the user can see and edit
- Headline sentiment tags
- "Show the guard" button: sends a reply with an invented number and shows it being blocked

**Added later at the user's request:** login, watchlist, saved screens, alerts, comparison, strategy test, assistant.

**Leave out:** scheduled jobs, live news collection, payments, real PSX stocks (these need permission, see section 3).

## 3. Data

Use made-up sample data, with **fictional company names and symbols**, so nobody mistakes it for real prices.

- PSX requires a licence for commercial use of its data. Its notice does not clearly say whether a hackathon counts.
- To show real data, first get permission from PSX (marketdatarequest@psx.com.pk), or use a dataset the organisers provide with permission.
- Keep data loading in one file, so real data can replace the sample later.

Tell the judges plainly which data they are seeing: simulated, or delayed closing prices. Neither is real-time.

## 4. Stack

| Part | Choice | Why |
|---|---|---|
| Backend | Python, FastAPI | One small app |
| Database | SQLite | No setup, one file |
| Analysis | Plain Python | Short formulas, checked by tests |
| AI | Gemini API (Claude also supported) | Summaries and plain-language screening |
| Frontend | HTML/JS pages served by FastAPI, with their own chart code | No build step, loads without internet |
| Demo | Laptop first, one cloud host as a bonus | Works if the venue internet is poor |

`schema.sql` is for the later PostgreSQL version. The hackathon tables are in `app/data.py`.

## 5. How the number guard works

1. Code builds a list of facts, for example `rsi_14`, `return_1m`, `close`, each with a label, value and date.
2. The AI receives the facts and writes text with placeholders: "Momentum is moderate: {{rsi_14}}."
3. Code rejects the reply if it contains any digit outside a placeholder (except exact measure names such as "50-day average"), an unknown placeholder, or a banned phrase such as "buy now".
4. After one failed retry, the page shows "Summary unavailable" with the reason. The data still shows.
5. Code replaces each placeholder with the label, value and date.

In the assistant, the AI writes sentences without figures and lists the values to show; code attaches them. Points that break the rules are left out, and the page says so.

This replaces the number check in `AI_PROMPTS.md` for the hackathon. It guarantees that numbers come from the database. It does not guarantee that the AI's wording about them is right, so say that if asked.

## 6. Schedule (48 hours)

| Hours | Work | Done when |
|---|---|---|
| 0 to 3 | Repo, sample data, database | Sample companies load |
| 3 to 10 | Indicators, screener, API | A screen returns correct matches |
| 10 to 20 | Stock page, screener page, charts | **Demo works without AI** |
| 20 to 28 | AI summary and number guard | Summaries show; invented numbers are blocked |
| 28 to 34 | Plain-language screening, sentiment, guard button | Each works, or is cut |
| 34 | **Feature freeze** | No new features |
| 34 to 42 | Fix bugs, polish, save AI summaries for the demo stocks | Demo runs 3 times without errors |
| 42 to 48 | Slides, backup video, rehearsal | Pitch fits the time limit |

Take turns to sleep. If you fall behind, cut from the bottom of "Should have".

## 7. Who does what

| Person | Work |
|---|---|
| 1 | Data, indicators, screener, API |
| 2 | AI summary, number guard, plain-language screening |
| 3 | Pages and charts |
| 4 | Testing, slides, video, pitch |

With 2 people: one takes 1 and 2, the other takes 3 and 4.

## 8. Demo (3 minutes)

1. **0:00** The problem: scattered data and tips without reasons
2. **0:25** Type a plain-language request; show the rules it became
3. **0:55** Show the matches and the exact values behind each one
4. **1:20** Open a stock: chart, positives, negatives, risks
5. **1:55** Press "Check text" in the guard box: an invented number is blocked
6. **2:25** What is next: licensed PSX data, SECP review, Urdu support
7. **2:45** Close with the one-line pitch

Have ready: saved AI summaries, a screen recording, and the app running locally.

## 9. Likely judge questions

- **Is this financial advice?** No. It shows rule-based Buy, Hold and Sell labels worked out from past prices, with the reasons and a disclaimer. Before a public launch, a lawyer must confirm the SECP position.
- **Is the data real?** On the hosted site, yes: delayed PSX closing prices from Yahoo Finance. A new local copy starts with simulated data. Commercial use needs a PSX licence, and the design lets us swap in a licensed feed.
- **Why not just ask a chatbot?** A chatbot can make up numbers. Ours cannot put a number on the page that is not in the database.
- **How will it earn money?** Not decided. Prepare an answer before the pitch.

## 10. Check before the event

- [ ] Event length, theme, team size, judging criteria and pitch time
- [ ] Whether code written before the event is allowed
- [ ] Whether AI coding tools and outside APIs are allowed
- [ ] AI key works and has a spending limit; key is kept out of the repo
- [ ] Whether the organisers provide data or credits
