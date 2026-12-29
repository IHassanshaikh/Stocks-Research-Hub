# Project Plan: AI-Powered PSX Research Platform

> **On hold.** The hackathon version comes first: see `HACKATHON.md`. This is the plan for a commercial launch afterwards; its dates will move.

Version 1.1 · Updated 28 December 2026 · Proposed start: Monday 4 January 2027

**Changed in 1.1:** this is now a commercial launch. Added Phase 0 (PSX licence and legal opinion) with two approval gates, sample data until licensed, new data sources, and launch operations. Removed the academic deliverables.

## 1. Goal

Build a web platform where:
- Market data and news for PSX-listed stocks are collected automatically.
- Indicators and fundamentals are computed from that data.
- Users define their own screening criteria.
- An LLM explains the matches in plain language, using only the stored data.
- Every output shows its sources, timestamp, risks, and a disclaimer.

The user makes the final decision. The platform does not tell users what to buy.

## 2. Success criteria

- Daily prices for all PSX-listed stocks are loaded after market close, with fewer than 1% of rows failing validation.
- At least 10 years of daily history is stored for stocks with that much data.
- News is collected every 1 to 2 hours, and each headline is linked to the right ticker(s).
- Screens return the same results when run twice on the same data (deterministic).
- Every AI number is checked against the database before display. Mismatches are blocked.
- The full flow works end to end: login, screen, results, stock page with AI summary.
- Both approval gates in section 8 are passed before public launch.

## 3. Scope

### In scope (MVP)
- Price ingestion (daily OHLCV)
- Basic fundamentals: sector, EPS, P/E, dividend history where available
- Indices: KSE-100, KMI-30 constituents
- Indicators: SMA/EMA (20, 50, 200), RSI(14), MACD, Bollinger Bands, 30-day volatility, returns
- News and PSX announcement collection, linked to tickers
- LLM sentiment tag per headline (positive, negative, neutral) with a one-line reason
- Screener: user picks criteria from a fixed list, with thresholds
- Stock detail page: chart, indicators, fundamentals, news, AI summary
- Accounts (email login), watchlists, saved screens
- Admin page for data job status and error logs

### Out of scope (MVP)
- Brokerage integration or order placement
- Intraday and tick-level real-time data (licensing and cost)
- Personalised "buy this" recommendations
- Mobile apps (responsive web only)
- Payments and subscriptions
- Portfolio tracking with real holdings

## 4. Architecture (summary)

```
Sources → Ingestion jobs → PostgreSQL → Analysis engine → LLM layer → FastAPI → React/Next.js
```

Details are in `ARCHITECTURE.md`.

## 5. Tech stack

| Layer | Choice | Why |
|---|---|---|
| Price data | PSX licence or a PSX-authorised vendor (to be chosen in Phase 0); made-up sample data until then | Commercial use of PSX data needs a licence |
| News | PSX announcements (covered by the same licence), business RSS feeds | RSS terms checked per feed |
| Backend | Python 3.11+, FastAPI | Fits data and AI work |
| Analysis | pandas, numpy, pandas-ta | Standard tools |
| Database | PostgreSQL 15+ | Reliable, good for time series |
| Jobs | APScheduler (MVP), Celery + Redis later | Simple to start |
| LLM | Claude API (any provider behind one interface) | Summaries, sentiment |
| Frontend | Next.js (React), TradingView Lightweight Charts, Recharts | Good charts and dashboards |
| Auth | Supabase Auth or JWT with bcrypt | Quick and secure |
| Hosting | Render or Railway (backend, DB), Vercel (frontend) | Simple deploys |
| Code | Git, GitHub, pull requests, CI with pytest | Team workflow |

## 6. Data plan

**No real PSX data is loaded until Gate 1 is passed.** PSX's notice covers live and delayed data, announcements, and commercial use inside our own business. Until then, all development uses made-up sample data. See `DATA_SOURCES.md`.

"Licensed feed" below means the source chosen in Phase 0.

| Data | Source | Frequency | Stored in |
|---|---|---|---|
| Daily OHLCV | Licensed feed | After close, weekdays | `prices_daily` |
| Intraday snapshot | Licensed feed | Not in the MVP unless decided otherwise (section 14) | `quotes_snapshot` |
| Company info, sector | Licensed feed | Weekly | `companies` |
| Fundamentals | Licensed feed / published results | Weekly, and after results | `fundamentals` |
| Dividends | Licensed feed | Weekly | `dividends` |
| Index constituents and index levels | Licensed feed | Weekly | `index_members` |
| News and announcements | PSX announcements (licensed), RSS | Every 1 to 2 hours | `news_items`, `news_symbols` |

Data quality rules:
- High ≥ max(Open, Close), Low ≤ min(Open, Close), Low ≤ High.
- Volume ≥ 0. Close > 0.
- No future dates. No duplicate (symbol, date) rows.
- Missing trading days are logged. Gaps over 5 days are flagged.
- Corporate actions (splits, bonuses, rights) must be checked. Unadjusted series are marked.
- Every failed fetch is logged with the source, time, and error.

## 7. AI layer

Principle: the AI explains; it does not calculate or invent.

Pipeline:
1. Analysis code computes indicators and screen results and writes them to the database.
2. A context builder selects only the data needed for one stock or one screen.
3. The LLM returns JSON in a fixed schema (see `AI_PROMPTS.md`).
4. The validator checks every number in the output against the database. If a number is not found, the output is rejected and retried once, then marked as failed.
5. The disclaimer and data timestamps are added by code, not by the model.

Cost control: cache outputs per stock per day; use a smaller model for headline sentiment and a larger one for stock summaries; cap calls per user per day.

## 8. Development phases

Assumes 3 to 4 people working part-time (about 10 to 15 hours a week each). Adjust for your team. Phase 0 runs alongside Phases 1 to 3, which use sample data. How long PSX and the lawyer take is outside our control, so the weeks after Gate 1 move if it is late.

| Phase | Weeks | Output |
|---|---|---|
| 0. Licensing and legal | 1 to 6 | PSX data terms and quote, written SECP opinion, budget and revenue model |
| 1. Setup and research | 1 to 2 | Repo, database, made-up sample dataset, final scope |
| 2. Data pipeline | 3 to 4 | Pipeline, news collector and job logs working on sample data |
| 3. Analysis engine | 5 to 6 | Indicators, screener, unit tests, sample backtest (for checking logic only) |
| 4. AI integration | 7 to 8 (after Gate 1) | Licensed feed connected, history loaded, prompts, sentiment tagging, numeric validator, reviewed sample outputs |
| 5. Backend API | 9 to 10 | REST endpoints, auth, saved screens, rate limits, caching |
| 6. Frontend | 11 to 13 | Dashboard, stock page, screener, news feed, watchlist |
| 7. Testing and launch prep | 14 to 15 | E2E tests, security review, legal text, load test for AI calls |
| 8. Private beta | 16 | Staging deploy, small invited group if the licence and legal opinion allow it |
| 9. Public launch and feedback | 17+ (after Gate 2) | Production deploy, monitoring, support, next version |

**Gate 1 (end of week 6): continue or stop**
- PSX, or an authorised vendor, has confirmed in writing the data we may store, analyse and display, and the price.
- The lawyer has given a written opinion on the questions in section 10.
- The cost of data, licences, AI and hosting fits the budget.

If any item is open, pause before Phase 4. If the cost or licensing does not work, stop, or cut scope (for example, screener and charts without AI summaries).

**Gate 2 (before public launch)**
- The data agreement is signed and covers public display.
- Every SECP licence or registration the lawyer says is needed is in place.
- Terms of use, privacy notice and disclaimers are approved by the lawyer.
- Security review is complete, and backups and monitoring are tested.

Milestones:
- M1 (end of week 2): Scope signed off, PSX and vendor quotes requested, lawyer engaged
- M2 (end of week 4): Data pipeline running on sample data
- Gate 1 (end of week 6): Data licence, legal opinion and budget confirmed
- M3 (end of week 8): Screener and AI summaries working on sample stocks
- M4 (end of week 13): Full MVP usable
- M5 (end of week 16): Private beta ready
- Gate 2 (week 17 or later): Approved for public launch

## 9. Testing plan

- **Unit tests:** indicator formulas checked against known values (for example, a hand-calculated SMA and RSI).
- **Data tests:** validation rules above, run after every load.
- **Integration tests:** ingestion to database to API.
- **AI tests:** a fixed set of 20 stocks with expected fields; check JSON schema, number validation, forbidden phrases ("buy now", "guaranteed", "sure profit").
- **UI tests:** key flows (sign up, run screen, open stock page) with Playwright.
- **Manual review:** a team member reads 10 random AI outputs each week.

## 10. Legal and compliance

This section records what we found on 28 December 2026. It does not replace legal advice.

- **PSX data licence (launch blocker):** PSX prohibits commercial use of its market data, live or delayed, and its announcements without a licence or prior approval. Contact: marketdatarequest@psx.com.pk. Fees are not published. Source: https://www.psx.com.pk/psx/product-and-services/data-services-vending
- **SECP securities adviser licence (possible launch blocker):** The Securities and Futures Advisers (Licensing and Operations) Regulations, 2017 cover issuing analyses or reports that help recipients decide on specific securities, not only direct advice. The exception for public publications does not apply if securities analysis is their main purpose. A disclaimer may not be enough. The version we read (amended 2018) sets a Rs. 1 million minimum net worth for a company and a Rs. 20,000 application fee; confirm the current figures.
- **SECP research analyst registration (to confirm):** Press reports say registration became mandatory in January 2026. We could not read the regulation text, so we do not know whether AI summaries are covered.
- **Questions for the lawyer:**
  1. Do AI stock summaries, or screener results, make us a securities adviser?
  2. Must the company or staff register under the 2026 research analyst rules?
  3. Would launching with only the screener and charts reduce the licensing needed?
  4. What company structure and data protection steps do we need?
- **Positioning:** Research and education tool. Screens are user-defined. No personal recommendations.
- **Disclaimers:** Shown on every stock page, screen result, and AI output: "For information and education only. Not financial advice. Past performance does not predict future results. Data may be delayed or incomplete."
- **Data terms:** Display, store and cache only what the signed data agreement allows. Check whether calculated indicators count as derived data.
- **Privacy:** Pakistan's personal data rules apply to user accounts. Collect only email and password hash. Allow account deletion.
- **Security:** Keys in environment variables only. HTTPS only. Rate limits on login and AI endpoints.
- **Attribution:** Show the data source and timestamp on every page that uses market data.

## 11. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| PSX licence is refused, slow or too expensive | No launch | Ask PSX and authorised vendors in week 1; Gate 1 before heavy spending |
| SECP licence or registration is required | Launch delayed, extra cost | Legal opinion in Phase 0; reduced-scope launch as fallback |
| Data feed fails or changes | No new data | Daily job alerts, stored history where allowed, adapter so the source can be swapped |
| Sample data hides real-data problems | Late bugs | Re-run all data tests when the licensed feed is connected |
| No clear revenue | Costs not covered | Decide the revenue model in Phase 0 |
| AI invents numbers | Misleading output | Numeric validator blocks unsupported numbers |
| AI gives advice-like text | Legal and trust risk | Prompt rules, phrase filter, disclaimers, human review |
| Users over-trust AI | Financial loss | Show risks, data age, and uncertainty on every result |
| AI cost too high | Budget overrun | Caching, daily caps, smaller models for simple tasks |
| Scope creep | Late delivery | Freeze MVP scope at end of week 2; backlog for extras |
| Team availability | Delays | Each task has one owner and a backup |
| Corporate actions distort prices | Wrong indicators | Flag unadjusted series; test on known split cases |

## 12. Team roles

| Role | Responsibilities |
|---|---|
| Project lead | Scope, schedule, PSX licensing, legal coordination, budget, support |
| Data engineer | Ingestion, database, scheduled jobs, data tests |
| Backend developer | API, analysis engine, auth |
| AI engineer | Prompts, LLM integration, validator, AI tests |
| Frontend developer | UI, charts, responsive design |

One person can cover two roles in a small team.

## 13. Deliverables

- Production web platform with monitoring, tested backups and error alerts
- Signed data agreement and written legal opinion
- Source code with README and setup guide
- Database schema and migration scripts
- API documentation (FastAPI generates this automatically)
- Test reports and data quality report
- Terms of use, privacy notice and approved disclaimers
- User guide, support contact and incident steps

## 14. Decisions

Decided:
- Commercial launch (28 December 2026)

Open (answer before week 1):
1. Team size and weekly hours available?
2. Target launch date?
3. Monthly budget for data, AI and hosting, and the one-off legal budget?
4. How will the platform earn money? Payments are out of the MVP scope, so a paid launch needs a scope change.
5. Preferred LLM provider?
6. Daily data only, or intraday too?

Until these are answered, the plan assumes: 4 people part-time, daily data only, Claude API, private beta in week 16, and public launch only after Gate 2.
