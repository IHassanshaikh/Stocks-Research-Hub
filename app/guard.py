"""The number guard.

The AI may only refer to facts by placeholder, e.g. {{rsi_14}}. Code fills in the value
from the database. Text that contains its own numbers, unknown placeholders or advice
is rejected. This proves where numbers come from; it does not prove the wording is right.
"""
import re
import unicodedata

PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z0-9_.]+)\s*\}\}")
NUMBER_WORDS = re.compile(
    r"\b(two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen|"
    r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundreds?|thousands?|millions?|billions?|trillions?|lakhs?|crores?|"
    r"zero|dozens?|percent(?:age points?)?|per cent|half|halves|halved|halving|(?:a|one) (?:third|quarter|fifth|tenth) of|thirds|"
    r"doubl(?:e|es|ed|ing)|tripl(?:e|es|ed|ing)|quadrupl(?:e|es|ed|ing)|quintupl(?:e|es|ed|ing)|twice|thrice|"
    r"(?:two|three|four|five|six|seven|eight|nine|ten|hundred|many)fold)\b", re.I)
ADVICE = re.compile(
    r"\b(guaranteed?|risk[- ]free|sure profit|can'?t lose|price target|target price|must[- ]buy|buy the dip|load up on|go (?:long|short)|"
    r"(?:buy|sell|accumulate) (?:your|these|those|shares?|stocks?)|"
    r"(?:should|must|recommend|advise) (?:\w+ly |you |investors |to )+(?:buy|sell|hold|accumulate)|"
    r"(?:is|are) (?:going|set|bound|sure|certain) to (?:rise|fall|go up|go down|increase|decrease|drop|climb|rally|surge)|"
    r"(?:buy|sell) (?:now|this|it|the stock|today)|"
    r"(?:should|must|recommend(?:ed)?|time to|worth|strong|good|consider) (?:to )?(?:a )?(?:buy|sell|hold)(?:ing)?|"
    r"(?:price|stock|shares?) will (?:rise|fall|go|increase|decrease|drop|climb))\b", re.I)


# Names of measures contain numbers, but they are not claims about a stock.
# Only these exact names are allowed: "3-day" or "3 months" is still a number.
_MEASURE_NAMES = re.compile(r"\b(20|30|50|200)[- ]day (?=(simple |moving |average|volatility))|\b(1|one)[- ](day|month|year) (?=(return|change|gain|loss))"
                            r"|\b(3|three)[- ]month (?=(return|change|gain|loss))|\bRSI \(14\)", re.I)


def check(text, facts):
    """Return a list of problems. An empty list means the text is safe to show."""
    # Look at what a reader sees: hidden characters and look-alike forms must not split or disguise a word.
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    text = _MEASURE_NAMES.sub("named ", text)
    problems = [f"Unknown fact: {key}" for key in PLACEHOLDER.findall(text) if key not in facts]
    rest = PLACEHOLDER.sub(" ", text)
    digits = re.findall(r"\d[\d.,]*%?", rest)
    digits += [c for c in rest if unicodedata.category(c) in ("No", "Nl")]
    problems += [f"Invented number: {d.rstrip('.,')}" for d in digits]
    plain = unicodedata.normalize("NFKC", rest)
    problems += [f"Number written as a word: {m.group(0)}" for m in NUMBER_WORDS.finditer(plain)]
    problems += [f"Advice or prediction: {m.group(0)}" for m in ADVICE.finditer(plain)]
    if "{" in rest or "}" in rest:
        problems.append("Broken placeholder")
    return list(dict.fromkeys(problems))


def fill(text, facts):
    """Split checked text into plain parts and fact parts filled from the database."""
    parts, end = [], 0
    for match in PLACEHOLDER.finditer(text):
        if match.start() > end:
            parts.append({"text": text[end:match.start()]})
        parts.append({"fact": facts[match.group(1)]})
        end = match.end()
    if end < len(text):
        parts.append({"text": text[end:]})
    return parts


def _fact(label, value, unit, day):
    number = f"{value:,.2f}" if unit in ("Rs", "") else f"{value:+.1f}" if unit == "±%" else f"{value:.1f}"
    shown = f"Rs {number}" if unit == "Rs" else f"{number}x" if unit == "x" else f"{number}%" if "%" in unit else number
    return {"label": label, "value": value, "shown": shown, "date": day}


def build_facts(row):
    """Facts available for one stock, and the names of those that are missing."""
    day, fday = row["trade_date"], row["fundamentals_date"]
    eps, close = row["eps"], row["close"]
    spec = {
        "close": ("Close", close, "Rs", day),
        "sma_50": ("50-day average", row["sma_50"], "Rs", day),
        "sma_200": ("200-day average", row["sma_200"], "Rs", day),
        "gap_sma_50": ("Price vs 50-day average", row["gap_sma_50"], "±%", day),
        "gap_sma_200": ("Price vs 200-day average", row["gap_sma_200"], "±%", day),
        "rsi_14": ("RSI (14)", row["rsi_14"], "", day),
        "volatility_30d": ("30-day volatility (yearly)", row["volatility_30d"], "%", day),
        "return_1d": ("1-day change", row["return_1d"], "±%", day),
        "return_3m": ("3-month return", row["return_3m"], "±%", day),
        "volume_ratio": ("Volume vs 20-day average", row["volume_ratio"], "x", day),
        "return_1m": ("1-month return", row["return_1m"], "±%", day),
        "return_1y": ("1-year return", row["return_1y"], "±%", day),
        "eps": ("Earnings per share", eps, "Rs", fday),
        "pe": ("P/E ratio", row["pe"], "", day),
        "dividend_yield": ("Dividend yield", row["dividend_yield"], "%", day),
    }
    facts = {key: _fact(*s) for key, s in spec.items() if s[1] is not None}
    return facts, {key: s[0] for key, s in spec.items() if s[1] is None}
