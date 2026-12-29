# Backend setup (draft)

## Requirements

- Python 3.11 or newer
- PostgreSQL 15 or newer
- An LLM API key (set in environment, never in code)

## Setup

```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt  # to be created in Phase 1
createdb psx_research
psql psx_research -f schema.sql
```

## Environment variables

Create `backend/.env` (add to `.gitignore`):

```
DATABASE_URL=postgresql://user:password@localhost:5432/psx_research
JWT_SECRET=change-me
LLM_PROVIDER=anthropic
LLM_API_KEY=your-key-here
LLM_MODEL_SUMMARY=claude-sonnet-5-6
LLM_MODEL_SENTIMENT=claude-haiku-5-5
AI_DAILY_LIMIT_PER_USER=20
TIMEZONE=Asia/Karachi
```

Check model names against the provider's current list before use.

## Planned folder layout

```
backend/
├── api/            FastAPI routes and schemas
├── ingest/
│   ├── sources/    One adapter per data source
│   ├── jobs/       Scheduled jobs
│   └── validate.py
├── analysis/
│   ├── indicators.py
│   └── screener.py
├── ai/
│   ├── client.py
│   ├── prompts/    Versioned prompt templates
│   └── validate_output.py
├── tests/
├── schema.sql
└── .env.example
```

## First run checklist

- [ ] Database created and schema loaded
- [ ] Adapter test: load 10 symbols for 1 year from the sample dataset
- [ ] Validator test: bad rows are rejected and logged
- [ ] Job runs once manually and writes to `job_runs`
