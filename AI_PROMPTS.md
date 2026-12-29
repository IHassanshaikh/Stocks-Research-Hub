# AI Prompts, Output Schema, and Validation

Version 0.1 · Prompts are versioned. Each stored AI output records its `prompt_version`.

## 1. Rules for every prompt

1. Use only the data in the context. Do not use outside knowledge for numbers.
2. Every number must match a value in the context, with its date.
3. If data is missing, say so in `data_gaps`. Do not guess.
4. Describe both positive and negative factors.
5. Do not tell the user to buy, sell, or hold. Do not predict prices.
6. Do not use words such as "guaranteed", "sure profit", "risk-free", "buy now", "sell now".
7. Respond only with JSON matching the schema.

## 2. Stock summary prompt (v1)

**System prompt**

```
You are a financial research assistant for the Pakistan Stock Exchange (PSX).
You explain data. You do not give investment advice.

Rules:
- Use only the numbers in the CONTEXT JSON. Never calculate or estimate new numbers.
- Quote dates for every number you mention.
- If something is missing from CONTEXT, add it to data_gaps.
- Present both positive and negative factors.
- Never tell the user to buy, sell, or hold. Never predict prices.
- Reply with JSON only, matching the OUTPUT SCHEMA.
```

**User prompt template**

```
CONTEXT:
{context_json}

OUTPUT SCHEMA:
{output_schema_json}

Write the research summary for symbol {symbol} as of {as_of_date}.
```

**Output schema**

```json
{
  "symbol": "string",
  "as_of": "YYYY-MM-DD",
  "summary": "string, max 120 words",
  "technical_observations": [
    {"text": "string", "value": "number", "date": "YYYY-MM-DD", "metric": "string"}
  ],
  "fundamental_observations": [
    {"text": "string", "value": "number", "date": "YYYY-MM-DD", "metric": "string"}
  ],
  "news_items": [
    {"headline": "string", "source_url": "string", "sentiment": "positive|negative|neutral", "reason": "string, max 25 words"}
  ],
  "positive_factors": ["string"],
  "negative_factors": ["string"],
  "risks": ["string"],
  "data_gaps": ["string"]
}
```

Code adds these fields (the model does not write them):
- `disclaimer`
- `data_timestamp` (latest price date)
- `generated_at`
- `model` and `prompt_version`

## 3. Headline sentiment prompt (v1)

Used for many headlines at once. Smaller model.

```
Classify each headline for the PSX company named. Return a JSON array.
Each item: {"id": "...", "sentiment": "positive|negative|neutral", "reason": "max 15 words"}.
Base the label only on the headline text. If unclear, use neutral.
Do not add information that is not in the headline.
```

Input: list of `{id, symbol, headline, published_at}`.

## 4. Screen explanation prompt (v1)

```
You are given a user-defined screen and the stocks that matched it.
Explain for each stock which criteria it met, the actual values, and what the
criteria do not show. Do not rank stocks as buy candidates. Do not recommend any stock.
Output JSON matching SCREEN_SCHEMA.
```

## 5. Validator

The validator runs after every LLM response.

Checks:
1. **JSON parse:** must parse. One retry if not.
2. **Schema:** all required keys present, types correct, enums valid.
3. **Number check:** every `value` must match a number in the context for that `metric` and `date`, within a tolerance of 0.01 for prices and 0.1 for ratios.
4. **Date check:** every `date` must exist in the context.
5. **Source check:** every `source_url` must match a URL in the news table.
6. **Phrase filter:** block forbidden phrases (list in section 1). Case-insensitive.
7. **Length check:** summary ≤ 120 words; reason ≤ 25 words.

Outcome:
- Pass: store and show.
- Fail after one retry: store as `status = failed` with the failure reason. Show a message: "Summary unavailable. Data is shown below."

Tests: keep 20 fixed contexts with known-good and known-bad outputs. All must pass on each prompt change.

## 6. Storage

```sql
ai_outputs (
  id, kind ('stock_summary','headline_sentiment','screen_explain'),
  symbol, as_of_date, prompt_version, model,
  input_hash, output_json, status ('ok','failed'),
  failure_reason, created_at
)
```

Cache key: `kind + symbol + as_of_date + prompt_version`. Reuse cached output for the same day.

## 7. Cost control

- Summaries: cache per stock per day. Expect at most one generation per stock per trading day.
- Sentiment: batch 20 headlines per call. Each headline is tagged once.
- Per-user limit: 20 AI summary generations per day (cache hits do not count).
- Log token counts per call to estimate monthly cost.
