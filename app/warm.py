"""Prepare and save AI summaries before a demo: python -m app.warm [SYMBOL ...]

Goes slowly because Gemini's free tier allows about 5 summaries a minute.
Saved stocks are skipped, so run it again if some lines say "NOT SAVED". It stops when the
daily limit is reached; set LLM_MODEL_SUMMARY=gemini-3.5-flash-lite to use a lighter model.
"""
import sys
import time

from . import ai, data

PAUSE = 13  # seconds between new requests

if __name__ == "__main__":
    data.prepare()
    db = data.connect()
    symbols = [s.upper() for s in sys.argv[1:]] or [c[0] for c in data.companies()]
    asked = False
    for symbol in symbols:
        row = data.latest(db, symbol)
        if row is None:
            print(symbol, "not found")
            continue
        if ai.is_saved(db, row):
            print(symbol, "already saved")
            continue
        if asked:
            time.sleep(PAUSE)
        asked = True
        result = ai.stock_summary(db, row, data.news(db, symbol))
        saved = result["status"] == "ok" and result["source"] == "ai"
        print(symbol, "saved" if saved else "NOT SAVED:", result.get("note") or result.get("problems") or "", flush=True)
        if "usage limit" in result.get("note", ""):
            print("Stopped: the AI usage limit was reached.")
            break
