# Task List

> **On hold.** These tasks are for the later commercial version. For the hackathon, follow `HACKATHON.md`.

Owners: DE = data engineer, BE = backend, AI = AI engineer, FE = frontend, PL = project lead. Replace with real names.

Status key: [ ] not started · [~] in progress · [x] done

## Phase 0: Licensing and legal (Weeks 1 to 6, alongside Phases 1 to 3)

- [x] PL: Confirm academic or commercial (commercial, 28 December 2026)
- [ ] PL: Email PSX (marketdatarequest@psx.com.pk) for commercial data terms, fees and allowed uses
- [ ] PL: Ask at least 2 PSX-authorised vendors for quotes (see DATA_SOURCES.md)
- [ ] PL: Ask each source about history length, corporate-action adjustment, storage, display and derived data
- [ ] PL: Engage a Pakistani securities lawyer; send the questions in PLAN.md §10
- [ ] PL: Get the current SECP adviser and research analyst regulations and pass them to the lawyer
- [ ] PL: Decide budget and revenue model; answer open decisions in PLAN.md §14
- [ ] PL + all: Hold the Gate 1 review (PLAN.md §8); record continue, reduce scope, or stop

**Gate 1 (end of week 6):** no real PSX data is loaded, and Phase 4 does not start, until this is passed.

## Phase 1: Setup and research (Weeks 1 to 2)

- [ ] DE: Create a made-up sample dataset: 20 fictional symbols, 2 years, including gaps, bad rows, a split and a new listing
- [ ] BE: Create GitHub repo, branch rules, PR template, issue labels
- [ ] BE: Set up PostgreSQL locally and on staging; run `backend/schema.sql`
- [ ] BE: Choose backend framework versions; create `requirements.txt`
- [ ] FE: Create Next.js app; choose chart library; create layout mock-ups (3 pages)
- [ ] AI: Get API access; set budget limit; test one call with the stock summary prompt
- [ ] PL: Freeze MVP scope (end of week 2). Anything else goes to backlog.

Design fixes before coding:
- [ ] AI: Check numbers inside AI free text, not only the `value` fields
- [ ] BE: Add to schema: index price history, EMA 50/200, 1d/1w/3m returns, per-user AI usage, refresh tokens, password resets
- [ ] BE: Store sentiment per headline and stock, not per headline only
- [ ] BE: Link each cached screen explanation to its screen
- [ ] DE: Confirm PSX closing times, including Fridays, before fixing the 16:00 price job

**Milestone M1:** scope signed off, quotes requested, lawyer engaged.

## Phase 2: Data pipeline (Weeks 3 to 4)

- [ ] DE: Write source adapter interface (`fetch_daily(symbol, start, end)` returns a standard DataFrame)
- [ ] DE: Write adapter for the sample dataset
- [ ] DE: Write validators (OHLC rules, duplicates, future dates, gaps) with tests
- [ ] DE: Log bad rows to `ingest_errors`
- [ ] DE: Write `load_prices_daily` job with retries and `job_runs` logging
- [ ] DE: Load index constituents (KSE-100, KMI-30) weekly
- [ ] DE: Load company info and sector list
- [ ] DE: Write news collector for 2 RSS feeds whose terms allow it; dedupe by URL hash (PSX announcements wait for Gate 1)
- [ ] DE: Link each news item to tickers (exact ticker match plus company name match); store in `news_symbols`
- [ ] BE: Write job scheduler (APScheduler) with the schedule in ARCHITECTURE.md
- [ ] DE: Write data quality report script (run after each load)

**Milestone M2:** pipeline runs on sample data for 3 days in a row without manual steps.

## Phase 3: Analysis engine (Weeks 5 to 6)

- [ ] BE: Implement indicators: SMA/EMA 20, 50, 200; RSI(14); MACD(12,26,9); Bollinger(20,2); 30-day volatility; returns (1d, 1w, 1m, 3m, 1y)
- [ ] BE: Unit tests with hand-calculated values for 3 indicators
- [ ] BE: Write `indicators_daily` job
- [ ] BE: Implement screener: each criterion is a fixed rule with thresholds (see list below)
- [ ] BE: Screener returns matched symbols and the actual values used
- [ ] BE: Unit tests for screener edge cases (missing data, new listings)
- [ ] DE: Sample backtest of one simple rule to test the logic only (do not publish return claims)
- [ ] PL: Review screener criteria list for clarity and neutrality

Screener criteria (MVP list):
- Price above or below SMA(50) or SMA(200)
- RSI(14) above or below a threshold
- Volume today vs 20-day average (ratio above threshold)
- 1-month or 1-year return above or below a threshold
- 30-day volatility below or above a threshold
- P/E below or above a threshold (only where fundamentals exist)
- Dividend yield above a threshold (where available)
- Sector equals (one or more)
- Index membership (KSE-100 or KMI-30)
- News count in last 7 days above a threshold

**Milestone M3 (part 1):** screener returns correct results on test data.

## Phase 4: AI integration (Weeks 7 to 8, after Gate 1)

- [ ] DE: Write adapter for the licensed feed; load the history the licence allows
- [ ] DE: Add PSX announcements if licensed; re-run all data tests on real data
- [ ] DE: Run the daily pipeline for 10 trading days without manual steps
- [ ] AI: Build LLM client with provider switch in config
- [ ] AI: Implement context builder for stock summary (data only from DB)
- [ ] AI: Implement stock summary prompt v1 and output schema
- [ ] AI: Implement headline sentiment prompt v1 with batching
- [ ] AI: Implement screen explanation prompt v1
- [ ] AI: Build validator (JSON, schema, numbers, dates, URLs, phrases, length)
- [ ] AI: Create 20 fixed test contexts with expected pass or fail outcomes
- [ ] AI: Implement caching in `ai_outputs` and daily per-user limit
- [ ] AI: Run 10 sample stocks; team reviews outputs manually; record issues
- [ ] AI: Fix prompts; bump prompt_version; repeat tests

**Milestone M3 (part 2):** AI summaries pass validation on 90% of sample stocks, and failures show a clear message.

## Phase 5: Backend API (Weeks 9 to 10)

- [ ] BE: Auth: register, login, logout, refresh token, password reset (email)
- [ ] BE: Endpoints: `GET /stocks`, `GET /stocks/{symbol}`, `GET /stocks/{symbol}/prices`, `GET /stocks/{symbol}/indicators`
- [ ] BE: Endpoints: `GET /stocks/{symbol}/news`, `GET /stocks/{symbol}/ai-summary`
- [ ] BE: Endpoints: `POST /screens/run`, `GET/POST/DELETE /screens` (saved screens)
- [ ] BE: Endpoints: `GET/POST/DELETE /watchlists`
- [ ] BE: Endpoints: `GET /admin/jobs` (admin role only)
- [ ] BE: Rate limits on login and AI endpoints
- [ ] BE: Response includes `data_timestamp` and disclaimer on every market-data response
- [ ] BE: API tests with pytest (happy path and error cases)
- [ ] BE: Generate API docs; check they match the code

## Phase 6: Frontend (Weeks 11 to 13)

- [ ] FE: Layout, navigation, login and signup pages
- [ ] FE: Market overview: KSE-100 chart, top gainers and losers, sector summary
- [ ] FE: Stock detail page: price chart with SMA overlays, indicator panel, fundamentals, news list, AI summary card
- [ ] FE: AI summary card shows sources, timestamp, and disclaimer; handles "unavailable" state
- [ ] FE: Screener page: pick criteria from the list, set thresholds, run, see results with reasons
- [ ] FE: Saved screens and watchlist pages
- [ ] FE: Admin page: job status and error log
- [ ] FE: Responsive layout (phone and desktop)
- [ ] FE: Accessibility check (keyboard, contrast, labels)
- [ ] FE: Footer disclaimer on every page

## Phase 7: Testing and launch prep (Weeks 14 to 15)

- [ ] PL + all: End-to-end test script: sign up, run screen, open stock, read AI summary, save screen
- [ ] BE: Load test: 50 concurrent users on stock list and screener
- [ ] AI: Cost test: count tokens for 100 summaries; estimate monthly cost
- [ ] BE: Security review: auth flows, SQL injection checks, secrets scan, dependency audit
- [ ] PL: Final legal text: terms of use, privacy notice, disclaimer wording, approved by the lawyer
- [ ] DE: Data freshness alert: email if daily job fails or data is older than 2 trading days
- [ ] BE: Production hosting, monitoring, error alerts; test restoring a backup
- [ ] BE: Account deletion endpoint
- [ ] PL: Set up support contact and incident steps
- [ ] PL: Write user guide (1 to 2 pages)

## Phase 8: Private beta (Week 16)

- [ ] PL: Confirm the data licence and legal opinion allow a private beta
- [ ] BE: Deploy to staging; invite a small test group
- [ ] All: Collect feedback; fix blocking issues
- [ ] All: Clean repo: README, setup guide, remove secrets, tag release candidate

## Phase 9: Public launch (Week 17 onward)

- [ ] PL: Hold the Gate 2 review (PLAN.md §8). Do not launch until every item is passed
- [ ] BE: Deploy to production; tag release v1.0
- [ ] All: Monitor errors, data freshness, AI cost and user feedback

## Ongoing

- [ ] Weekly: 30-minute team review; update this list
- [ ] Weekly: review 10 AI outputs by hand
- [ ] Weekly: check data job logs and fix failures
