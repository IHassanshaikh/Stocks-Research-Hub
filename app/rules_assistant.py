"""Answers from fixed rules, used for questions about signals and when no AI is available.

No language model is involved, so every number here comes straight from the calculations.
"""
import re

TERMS = [
    (r"\brsi\b|relative strength", "RSI (14) compares recent gains with recent losses, from 0 to 100. Many people call above 70 overbought and below 30 oversold. A strong stock can stay above 70 for weeks, so it describes the past and does not predict."),
    (r"\bmacd\b", "MACD is the gap between a 12-day and a 26-day average of the price. The histogram compares it with its own 9-day average: above zero means momentum has been improving. It reacts late and gives false turns in a sideways market."),
    (r"\bbollinger", "Bollinger Bands sit two standard deviations above and below the 20-day average. A price near a band is stretched compared with recent weeks. It can stay stretched during a strong trend."),
    (r"\batr\b|average true range", "ATR (14) is the average size of a day's price range in rupees. Here it sets how far the stop and target levels are from the price."),
    (r"\bsharpe", "The Sharpe ratio is the return above a safe rate (12% a year is assumed here) divided by how much the price jumped around. Higher means more return for the risk taken, in the past."),
    (r"\bdrawdown", "Maximum drawdown is the largest fall from a high point to a later low point over the past year."),
    (r"\bvolatil", "Volatility is how much the daily price has jumped around over 30 days, scaled to a year. Higher means bigger swings in both directions."),
    (r"\bp/?e\b|price.to.earnings", "The P/E ratio is the price divided by yearly earnings per share. A low value can mean cheap, or that people expect profits to fall."),
    (r"\bdividend yield|\byield\b", "Dividend yield is the yearly dividend as a share of the price. A very high yield often means the price has fallen, and dividends can be cut."),
    (r"\bmoving average|\bsma\b|\bema\b|golden cross|death cross", "A moving average is the average price over the last so many days. A price above its 200-day average is in a longer uptrend. Averages react late."),
]
_MEANING = re.compile(r"\b(what (is|are|does)|mean(s|ing)?|explain|define|how (is|are|does))\b")


def about_signals(question):
    """True for questions about the app's own signals, which rules answer better than a language model."""
    return bool(re.search(r"\b(buy|sell|hold)\b[\w /-]*\bsignals?\b|\bsignals?\b[\w /-]*\b(buy|sell|hold)\b", question.lower()))


def _line(s):
    return f"{s['name']} ({s['symbol']}): {s['verdict']}, score {s['score']:+.0f}. {s['top_reason']}"


def answer(signals, sectors, question):
    """`signals` come sorted, best score first. `sectors` come sorted by one-month return."""
    q, lines, shown = question.lower(), [], []
    has = lambda pattern: re.search(r"\b(" + pattern + r")\b", q)
    named = [s for s in signals if re.search(r"\b" + re.escape(s["symbol"]) + r"\b", question)
             or s["name"].lower() in q or (len(s["symbol"]) > 4 and re.search(r"\b" + s["symbol"].lower() + r"\b", q))][:4]
    term = next((text for pattern, text in TERMS if re.search(pattern, q)), None)
    if named:
        for s in named:
            lines.append(f"{_line(s)} Trend: {s['trend'].lower()}. Close Rs {s['close']:,.2f}.")
        shown = named
    elif term and _MEANING.search(q):
        lines.append(term)
    elif has("sectors?|industry|industries"):
        lines.append("Sectors by average return over the past month:")
        lines += [f"{s['sector']}: {s['return_1m']:+.1f}% ({s['count']} stocks)" for s in sectors if s["return_1m"] is not None]
    elif has("sell|avoid|weak|weakest|worst|caution|bearish"):
        shown = [s for s in reversed(signals) if s["verdict"] in ("Strong Sell", "Sell")][:5]
        lines.append("Lowest scores among stocks with a Sell signal:" if shown else "No stock has a Sell signal right now.")
        lines += [_line(s) for s in shown]
    elif has("buy|best|top|picks?|strong|strongest|bullish|invest"):
        shown = [s for s in signals if s["verdict"] in ("Strong Buy", "Buy")][:5]
        lines.append("Highest scores among stocks with a Buy signal:" if shown else "No stock has a Buy signal right now.")
        lines += [_line(s) for s in shown]
    elif term:
        lines.append(term)
    else:
        lines.append("I can't answer that without the AI. I can list Buy or Sell signals, compare sectors, explain a measure such as RSI, "
                     "or show one stock if you type its symbol in capitals, like OGDC.")
    if shown:
        lines.append("These are results of fixed rules on past prices, not a recommendation.")
    return {"status": "ok", "source": "rules", "model": "Algorithmic Engine (local)", "left_out": 0,
            "paragraphs": [[{"text": line}] for line in lines],
            "stocks": [{"symbol": s["symbol"], "name": s["name"]} for s in shown]}
