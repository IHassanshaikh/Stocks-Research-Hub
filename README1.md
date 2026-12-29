# PSX AI Research Platform

An AI-assisted research tool for the Pakistan Stock Exchange (PSX). It collects market data and news, computes indicators, lets users run their own screens, and uses an LLM to explain the results with sources and risks.

**This is a research and education tool. It does not give personal buy or sell advice.**

## Folder structure

```
psx-research-platform/
├── README.md              This file
├── docs/
│   ├── PLAN.md            Full project plan (scope, phases, risks, legal)
│   ├── ARCHITECTURE.md    System design and data flow
│   ├── AI_PROMPTS.md      Prompt rules, output schema, validation
│   ├── TASKS.md           Week-by-week task list with owners
│   └── DATA_SOURCES.md    Data libraries and sources, with terms to check
├── backend/
│   ├── schema.sql         PostgreSQL schema (draft)
│   └── README.md          Backend setup notes
└── frontend/
    └── README.md          Frontend setup notes
```

## Quick start (once code exists)

1. For the hackathon, follow `HACKATHON.md` instead of these steps. For the commercial version, read `docs/PLAN.md` first.
2. Create a PostgreSQL database and run `backend/schema.sql`.
3. Set environment variables (see `backend/README.md`), including the LLM API key. Never commit keys.
4. Follow `docs/TASKS.md` for the first sprint.

## Principles

- Every number shown to a user comes from the database, not from the AI.
- Every AI output shows its data sources, timestamps, and risks.
- Users set their own screening criteria. The platform shows matches and reasons.
- No real PSX data is loaded until the data licence is confirmed.
- No public launch until the data agreement and SECP position are settled.

## Status

Planning stage. The hackathon version is next: see `HACKATHON.md`. The commercial plan in `PLAN.md` follows later.
