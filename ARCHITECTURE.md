# Architecture

## Diagram

```
                    ┌──────────────────────────┐
                    │  External sources        │
                    │  - Licensed PSX feed     │
                    │  - PSX announcements     │
                    │  - Business news RSS     │
                    └─────────────┬────────────┘
                                  │ scheduled pulls
                    ┌─────────────▼────────────┐
                    │  Ingestion jobs          │
                    │  adapters per source     │
                    │  validation + logging    │
                    └─────────────┬────────────┘
                                  │
                    ┌─────────────▼────────────┐
                    │  PostgreSQL              │
                    │  prices, news, funda-    │
                    │  mentals, users, screens │
                    └──────┬───────────┬───────┘
                           │           │
              ┌────────────▼──┐   ┌────▼──────────────┐
              │ Analysis      │   │ LLM layer         │
              │ indicators,   │   │ context builder,  │
              │ screener      │   │ prompts, validator│
              └────────────┬──┘   └────┬──────────────┘
                           │           │
                    ┌──────▼───────────▼───────┐
                    │  FastAPI (REST)          │
                    │  auth, rate limits       │
                    └─────────────┬────────────┘
                                  │ JSON
                    ┌─────────────▼────────────┐
                    │  Web frontend            │
                    │  Next.js + charts        │
                    └──────────────────────────┘
```

## Components

| Component | Folder | Responsibility |
|---|---|---|
| Source adapters | `backend/ingest/sources/` | One file per source; same output shape |
| Ingestion jobs | `backend/ingest/jobs/` | Daily prices, news, fundamentals; retries and logs |
| Validators | `backend/ingest/validate.py` | OHLC rules, duplicates, gaps |
| Indicators | `backend/analysis/indicators.py` | Pure functions; easy to test |
| Screener | `backend/analysis/screener.py` | Applies user criteria to the latest data |
| LLM client | `backend/ai/client.py` | One interface; swap provider in config |
| Prompts | `backend/ai/prompts/` | Versioned prompt templates |
| Output validator | `backend/ai/validate_output.py` | Checks numbers and forbidden phrases |
| API | `backend/api/` | Routes, schemas, auth |
| Frontend | `frontend/` | Pages and components |

## Data flow: daily price update

1. Scheduler starts the job at 16:00 PKT on trading days (after market close; confirm exact time).
2. Adapter fetches OHLCV for all symbols.
3. Validator checks each row. Bad rows go to `ingest_errors`.
4. Good rows are upserted into `prices_daily`.
5. Analysis job recomputes indicators for updated symbols and writes to `indicators_daily`.
6. Screener results are refreshed for saved screens.
7. Job log is written to `job_runs`.

## Data flow: AI stock summary

1. User opens a stock page.
2. API checks `ai_outputs` for today's summary for this stock. If found, return it.
3. If not found, context builder loads: latest prices, last 30 days of indicators, fundamentals, last 10 news items.
4. Prompt is built from the template and the context JSON.
5. LLM call. Response must match the JSON schema.
6. Validator checks every number against the context. Forbidden phrases are blocked.
7. Valid output is stored in `ai_outputs` with `model`, `prompt_version`, `created_at`.
8. Response returned with disclaimer and data timestamps added by code.

## Security

- Secrets in environment variables. Never in code or the repo.
- Passwords hashed with bcrypt or argon2.
- JWT access tokens, short-lived, with refresh tokens.
- Rate limits: login (5 per minute per IP), AI endpoints (per-user daily cap).
- Input validation on all query parameters (symbols must exist in `companies`).
- CORS limited to the frontend domain.
- Logs never contain passwords or API keys.

## Environments

| Env | Purpose | Data |
|---|---|---|
| Local | Development | Made-up sample data (2 years, 20 fictional symbols) |
| Staging | Testing, private beta | Sample data until Gate 1, then licensed history |
| Production | Public, after Gate 2 | Licensed history, monitored |

## Scheduled jobs

| Job | Schedule (PKT) | Notes |
|---|---|---|
| `load_prices_daily` | Mon to Fri, 16:00 | Retries 3 times, 10 min apart |
| `load_news` | Every 2 hours, 08:00 to 22:00 | Deduplicate by URL hash |
| `load_fundamentals` | Sunday, 02:00 | Also run when results are announced |
| `compute_indicators` | After `load_prices_daily` | Recomputes changed symbols |
| `tag_news_sentiment` | After `load_news` | Uses small model, batch of 20 |
| `refresh_screens` | After indicators | Saved screens only |
