-- PSX AI Research Platform: draft PostgreSQL schema v0.1
-- Run on a fresh database. Review before production use.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- ---------- Reference data ----------

CREATE TABLE companies (
    symbol          TEXT PRIMARY KEY,               -- e.g. 'OGDC'
    name            TEXT NOT NULL,
    sector          TEXT,
    listed_on       DATE,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE indices (
    code            TEXT PRIMARY KEY,               -- 'KSE100', 'KMI30'
    name            TEXT NOT NULL
);

CREATE TABLE index_members (
    index_code      TEXT REFERENCES indices(code),
    symbol          TEXT REFERENCES companies(symbol),
    as_of_date      DATE NOT NULL,
    PRIMARY KEY (index_code, symbol, as_of_date)
);

-- ---------- Market data ----------

CREATE TABLE prices_daily (
    symbol          TEXT REFERENCES companies(symbol),
    trade_date      DATE NOT NULL,
    open            NUMERIC(12,4),
    high            NUMERIC(12,4),
    low             NUMERIC(12,4),
    close           NUMERIC(12,4) NOT NULL CHECK (close > 0),
    volume          BIGINT CHECK (volume >= 0),
    adjusted        BOOLEAN NOT NULL DEFAULT FALSE, -- TRUE if corporate actions applied
    source          TEXT NOT NULL,
    fetched_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (symbol, trade_date),
    CHECK (high IS NULL OR low IS NULL OR high >= low),
    CHECK (high IS NULL OR open IS NULL OR high >= open),
    CHECK (high IS NULL OR close IS NULL OR high >= close),
    CHECK (low IS NULL OR open IS NULL OR low <= open),
    CHECK (low IS NULL OR close IS NULL OR low <= close)
);
CREATE INDEX idx_prices_date ON prices_daily (trade_date);

CREATE TABLE quotes_snapshot (
    symbol          TEXT REFERENCES companies(symbol),
    captured_at     TIMESTAMPTZ NOT NULL,
    last_price      NUMERIC(12,4),
    change_pct      NUMERIC(8,4),
    volume          BIGINT,
    source          TEXT NOT NULL,
    PRIMARY KEY (symbol, captured_at)
);

CREATE TABLE dividends (
    symbol          TEXT REFERENCES companies(symbol),
    ex_date         DATE NOT NULL,
    amount          NUMERIC(12,4) NOT NULL,
    kind            TEXT,                           -- cash, bonus, right
    source          TEXT NOT NULL,
    PRIMARY KEY (symbol, ex_date, kind)
);

CREATE TABLE fundamentals (
    symbol          TEXT REFERENCES companies(symbol),
    period_end      DATE NOT NULL,
    period_type     TEXT NOT NULL,                  -- annual, quarterly
    metric          TEXT NOT NULL,                  -- eps, pe, dividend_yield, book_value...
    value           NUMERIC(18,6) NOT NULL,
    published_at    DATE,
    source          TEXT NOT NULL,
    PRIMARY KEY (symbol, period_end, period_type, metric)
);

-- ---------- Analysis outputs ----------

CREATE TABLE indicators_daily (
    symbol          TEXT REFERENCES companies(symbol),
    trade_date      DATE NOT NULL,
    sma_20          NUMERIC(12,4),
    sma_50          NUMERIC(12,4),
    sma_200         NUMERIC(12,4),
    ema_20          NUMERIC(12,4),
    rsi_14          NUMERIC(8,4),
    macd            NUMERIC(12,6),
    macd_signal     NUMERIC(12,6),
    bb_upper        NUMERIC(12,4),
    bb_lower        NUMERIC(12,4),
    volatility_30d  NUMERIC(10,6),
    return_1m       NUMERIC(10,6),
    return_1y       NUMERIC(10,6),
    volume_ratio_20 NUMERIC(10,4),
    computed_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (symbol, trade_date)
);

-- ---------- News ----------

CREATE TABLE news_items (
    id              BIGSERIAL PRIMARY KEY,
    source          TEXT NOT NULL,
    url             TEXT NOT NULL,
    url_hash        TEXT NOT NULL UNIQUE,           -- sha256 of normalized URL
    published_at    TIMESTAMPTZ,
    headline        TEXT NOT NULL,
    fetched_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_news_published ON news_items (published_at DESC);

CREATE TABLE news_symbols (
    news_id         BIGINT REFERENCES news_items(id) ON DELETE CASCADE,
    symbol          TEXT REFERENCES companies(symbol),
    match_type      TEXT NOT NULL,                  -- ticker, name, manual
    PRIMARY KEY (news_id, symbol)
);

CREATE TABLE news_sentiment (
    news_id         BIGINT PRIMARY KEY REFERENCES news_items(id) ON DELETE CASCADE,
    sentiment       TEXT NOT NULL CHECK (sentiment IN ('positive','negative','neutral')),
    reason          TEXT,
    model           TEXT NOT NULL,
    prompt_version  TEXT NOT NULL,
    tagged_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------- AI outputs ----------

CREATE TABLE ai_outputs (
    id              BIGSERIAL PRIMARY KEY,
    kind            TEXT NOT NULL CHECK (kind IN ('stock_summary','screen_explain')),
    symbol          TEXT REFERENCES companies(symbol),
    as_of_date      DATE NOT NULL,
    prompt_version  TEXT NOT NULL,
    model           TEXT NOT NULL,
    input_hash      TEXT NOT NULL,
    output_json     JSONB,
    status          TEXT NOT NULL CHECK (status IN ('ok','failed')),
    failure_reason  TEXT,
    input_tokens    INTEGER,
    output_tokens   INTEGER,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (kind, symbol, as_of_date, prompt_version)
);

-- ---------- Operations ----------

CREATE TABLE job_runs (
    id              BIGSERIAL PRIMARY KEY,
    job_name        TEXT NOT NULL,
    started_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at     TIMESTAMPTZ,
    status          TEXT NOT NULL CHECK (status IN ('running','ok','failed')),
    rows_written    INTEGER,
    message         TEXT
);
CREATE INDEX idx_job_runs_name ON job_runs (job_name, started_at DESC);

CREATE TABLE ingest_errors (
    id              BIGSERIAL PRIMARY KEY,
    job_run_id      BIGINT REFERENCES job_runs(id),
    source          TEXT NOT NULL,
    symbol          TEXT,
    record_date     DATE,
    error_type      TEXT NOT NULL,
    details         JSONB,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------- Users ----------

CREATE TABLE users (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email           TEXT NOT NULL UNIQUE,
    password_hash   TEXT NOT NULL,
    role            TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user','admin')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at      TIMESTAMPTZ
);

CREATE TABLE saved_screens (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID REFERENCES users(id) ON DELETE CASCADE,
    name            TEXT NOT NULL,
    criteria        JSONB NOT NULL,                 -- list of {rule, params}
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE watchlists (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID REFERENCES users(id) ON DELETE CASCADE,
    name            TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE watchlist_items (
    watchlist_id    UUID REFERENCES watchlists(id) ON DELETE CASCADE,
    symbol          TEXT REFERENCES companies(symbol),
    added_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (watchlist_id, symbol)
);

-- Note: never store payment card or government ID numbers in this database.
