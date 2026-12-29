"""Full algorithmic technical, ROI, risk, sentiment, and Buy/Sell/Hold signal engine.

Pure Python (no numpy/pandas). Uses historical OHLCV series and live news tags
to produce transparent, explainable scores and risk levels for educational research.
"""
import math
import re

from . import indicators
from .limits import beyond_limit

# Rule-based headline sentiment lexicon for instant offline/live news scoring.
_POS_WORDS = re.compile(
    r"\b(surge[sd]?|rally|rallies|rallied|jump[sed]*|gain[sed]*|soar[sed]*|profit|profits|record|"
    r"growth|grow[sn]?|dividend|bonus|approval|approved|contract|export[s]?|expansion|expand[sed]*|"
    r"upgrade[sd]?|bullish|recovery|recover[sed]*|higher|boost[sed]*|rise[sn]?|rose|rising|outperform|"
    r"strong|positive|milestone|deal|agreement|rebound|surplus|inflow[s]?|launch(?:es|ed)?|"
    r"cuts? rates?|rates? cuts?|easing|investment|invests?)\b",
    re.I,
)
_NEG_WORDS = re.compile(
    r"\b(fall[s]?|fell|falling|drop[sped]*|plunge[sd]?|slump[sed]*|decline[sd]?|loss(?:es)?|"
    r"deficit|warn[sed]*|warning|delay[sed]*|squeeze[sd]?|pressure|bearish|lower|weak|cut[s]?|"
    r"shortage[s]?|outage|halt[sed]*|suspend[sed]*|default|debt|probe|penalty|fine[sd]?|"
    r"inflation|hike[sd]?|tax|levy|risk[s]?|uncertainty|concern[s]?|downgrade[sd]?|sell[- ]?off|"
    r"outflow[s]?|crash|tumble[sd]?|shrink|crisis|cost[s]? rise|higher cost)\b",
    re.I,
)


def classify_headline(headline: str):
    """Return (sentiment, reason) using transparent keyword matching."""
    pos = list(dict.fromkeys(m.group(0).lower() for m in _POS_WORDS.finditer(headline)))
    # "Rate cut" is one positive cue; its "cut" must not count again as a negative one.
    rest = re.sub(r"\b(cuts? rates?|rates? cuts?)\b", " ", headline, flags=re.I)
    neg = list(dict.fromkeys(m.group(0).lower() for m in _NEG_WORDS.finditer(rest)))
    if len(pos) > len(neg):
        return "positive", f"Positive cue: {', '.join(pos[:2])}"
    if len(neg) > len(pos):
        return "negative", f"Negative cue: {', '.join(neg[:2])}"
    if pos and neg:
        return "neutral", "Mixed positive and negative wording"
    return "neutral", "Informational headline"


def ema(values, period):
    out = [None] * len(values)
    if len(values) < period:
        return out
    k = 2.0 / (period + 1)
    cur = sum(values[:period]) / period
    out[period - 1] = cur
    for i in range(period, len(values)):
        cur = values[i] * k + cur * (1 - k)
        out[i] = cur
    return out


def macd(closes, fast=12, slow=26, signal_period=9):
    e_fast, e_slow = ema(closes, fast), ema(closes, slow)
    line = [None if (a is None or b is None) else a - b for a, b in zip(e_fast, e_slow)]
    valid_start = next((i for i, v in enumerate(line) if v is not None), None)
    sig = [None] * len(closes)
    if valid_start is not None:
        sub = ema(line[valid_start:], signal_period)
        for idx, v in enumerate(sub):
            sig[valid_start + idx] = v
    hist = [None if (l is None or s is None) else l - s for l, s in zip(line, sig)]
    return line, sig, hist


def bollinger(closes, window=20, mult=2.0):
    upper, mid, lower, pct_b = [], [], [], []
    for i in range(len(closes)):
        if i < window - 1:
            upper.append(None)
            mid.append(None)
            lower.append(None)
            pct_b.append(None)
            continue
        chunk = closes[i - window + 1 : i + 1]
        m = sum(chunk) / window
        sd = math.sqrt(sum((x - m) ** 2 for x in chunk) / window)
        u, l = m + mult * sd, m - mult * sd
        upper.append(u)
        mid.append(m)
        lower.append(l)
        pct_b.append((closes[i] - l) / (u - l) if u > l else 0.5)
    return upper, mid, lower, pct_b


def atr(history, period=14):
    """Average True Range using high/low/close dicts."""
    if len(history) <= period:
        return None
    trs = []
    for i in range(1, len(history)):
        h = history[i].get("high") or history[i]["close"]
        l = history[i].get("low") or history[i]["close"]
        pc = history[i - 1]["close"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    if len(trs) < period:
        return None
    val = sum(trs[:period]) / period
    for tr in trs[period:]:
        val = (val * (period - 1) + tr) / period
    return val


def max_drawdown(closes):
    if not closes:
        return None
    peak, worst = closes[0], 0.0
    for c in closes:
        if c > peak:
            peak = c
        if peak > 0:
            worst = min(worst, c / peak - 1)
    return worst * 100


def sharpe_ratio(closes, risk_free_annual=0.12):
    """Annualized Sharpe ratio (default 12% PKR risk-free benchmark)."""
    if len(closes) < 30:
        return None
    rets = [(b / a - 1) for a, b in zip(closes, closes[1:]) if a > 0]
    if len(rets) < 20:
        return None
    rf_daily = risk_free_annual / 252
    excess = [r - rf_daily for r in rets]
    mean = sum(excess) / len(excess)
    var = sum((x - mean) ** 2 for x in excess) / (len(excess) - 1)
    sd = math.sqrt(var)
    if sd == 0:
        return None
    return (mean / sd) * math.sqrt(252)


def _ret(closes, days):
    if len(closes) <= days or closes[-1 - days] <= 0:
        return None
    return (closes[-1] / closes[-1 - days] - 1) * 100


def _cagr(closes):
    if len(closes) <= 252 or closes[0] <= 0:
        return None  # stretching less than a year to a year would mislead
    years = (len(closes) - 1) / 252
    return ((closes[-1] / closes[0]) ** (1 / years) - 1) * 100


def price_jumps(history):
    """Moves too large for one day of trading: usually a bonus or rights issue, sometimes a data fault."""
    return [{"date": b["date"], "pct": round((b["close"] / a["close"] - 1) * 100, 1)}
            for a, b in zip(history, history[1:]) if a["close"] > 0 and beyond_limit(a["close"], b["close"])]


def _within(points, limit):
    return max(-limit, min(limit, points))


def _verdict(score):
    if score >= 45:
        return "Strong Buy"
    if score >= 18:
        return "Buy"
    if score <= -45:
        return "Strong Sell"
    if score <= -18:
        return "Sell"
    return "Hold"


def analyze_stock(row, history, news_items):
    """Compute full algorithmic analysis, ROI metrics, risk levels, and Buy/Sell/Hold call."""
    closes = [h["close"] for h in history]
    volumes = [h.get("volume") or 0 for h in history]
    highs = [h.get("high") or h["close"] for h in history]
    lows = [h.get("low") or h["close"] for h in history]
    price = closes[-1] if closes else row["close"]

    sma20 = indicators.sma(closes, 20)[-1] if closes else None
    sma50 = indicators.sma(closes, 50)[-1] if closes else None
    sma200 = indicators.sma(closes, 200)[-1] if closes else None
    macd_line, macd_sig, macd_hist = macd(closes)
    ml, ms, mh = macd_line[-1], macd_sig[-1], macd_hist[-1]
    prev_mh = macd_hist[-2] if len(macd_hist) >= 2 else None
    bb_u, bb_m, bb_l, bb_pct = bollinger(closes)
    rsi_val = indicators.rsi(closes)[-1] if closes else row.get("rsi_14")
    vol_30 = indicators.volatility(closes)[-1] if closes else row.get("volatility_30d")
    vol_ratio = indicators.ratio_to_average(volumes)[-1] if volumes else row.get("volume_ratio")
    atr14 = atr(history, 14)

    support_20 = min(lows[-20:]) if len(lows) >= 20 else min(lows)
    resist_20 = max(highs[-20:]) if len(highs) >= 20 else max(highs)
    support_60 = min(lows[-60:]) if len(lows) >= 60 else min(lows)
    resist_60 = max(highs[-60:]) if len(highs) >= 60 else max(highs)

    roi = {
        "1d": _ret(closes, 1),
        "1w": _ret(closes, 5),
        "1m": _ret(closes, 21),
        "3m": _ret(closes, 63),
        "6m": _ret(closes, 126),
        "1y": _ret(closes, 252),
        "annualized": _cagr(closes),
        "max_drawdown": max_drawdown(closes[-252:] if len(closes) > 252 else closes),
        "sharpe": sharpe_ratio(closes[-252:] if len(closes) > 252 else closes),
    }

    # --- News sentiment aggregation ---
    pos_n, neg_n, neu_n = 0, 0, 0
    for n in news_items:
        s = n.get("sentiment") or classify_headline(n["headline"])[0]
        if s == "positive":
            pos_n += 1
        elif s == "negative":
            neg_n += 1
        else:
            neu_n += 1
    total_n = pos_n + neg_n + neu_n
    news_score = ((pos_n - neg_n) / total_n * 100) if total_n else 0.0

    # --- Weighted scoring (-100 to +100) ---
    score = 0.0
    reasons = []
    signals_agree = []

    # 1. Trend (up to ±35)
    trend_pts = 0.0
    if sma20 and price > sma20:
        trend_pts += 7
    elif sma20:
        trend_pts -= 7
    if sma50:
        if price > sma50:
            trend_pts += 10
            reasons.append({"factor": "Trend (50-day)", "impact": "bullish",
                            "text": f"Trading {((price/sma50)-1)*100:.1f}% above its 50-day average (Rs {sma50:,.2f})."})
        else:
            trend_pts -= 10
            reasons.append({"factor": "Trend (50-day)", "impact": "bearish",
                            "text": f"Trading {(1-(price/sma50))*100:.1f}% below its 50-day average (Rs {sma50:,.2f})."})
    if sma200:
        if price > sma200:
            trend_pts += 12
            reasons.append({"factor": "Long-term trend", "impact": "bullish",
                            "text": f"Above its 200-day moving average (Rs {sma200:,.2f}), signaling a primary uptrend."})
        else:
            trend_pts -= 12
            reasons.append({"factor": "Long-term trend", "impact": "bearish",
                            "text": f"Below its 200-day moving average (Rs {sma200:,.2f}), signaling a primary downtrend."})
    if sma50 and sma200:
        if sma50 > sma200:
            trend_pts += 6
            reasons.append({"factor": "MA Crossover", "impact": "bullish",
                            "text": "Golden Cross structure: 50-day average sits above 200-day average."})
        else:
            trend_pts -= 6
            reasons.append({"factor": "MA Crossover", "impact": "bearish",
                            "text": "Death Cross structure: 50-day average sits below 200-day average."})
    score += trend_pts
    signals_agree.append(1 if trend_pts > 4 else -1 if trend_pts < -4 else 0)

    if trend_pts >= 18:
        trend_label = "Strong Uptrend"
    elif trend_pts >= 6:
        trend_label = "Uptrend"
    elif trend_pts <= -18:
        trend_label = "Strong Downtrend"
    elif trend_pts <= -6:
        trend_label = "Downtrend"
    else:
        trend_label = "Sideways"

    # 2. Momentum: MACD + RSI (up to ±30)
    mom_pts = 0.0
    if mh is not None:
        if mh > 0:
            mom_pts += 10
            if prev_mh is not None and prev_mh <= 0:
                mom_pts += 6
                reasons.append({"factor": "MACD", "impact": "bullish",
                                "text": "Fresh bullish MACD crossover (momentum turning up)."})
            else:
                reasons.append({"factor": "MACD", "impact": "bullish",
                                "text": f"MACD histogram is positive ({mh:+.2f}), supporting upward momentum."})
        else:
            mom_pts -= 10
            if prev_mh is not None and prev_mh >= 0:
                mom_pts -= 6
                reasons.append({"factor": "MACD", "impact": "bearish",
                                "text": "Fresh bearish MACD crossover (momentum turning down)."})
            else:
                reasons.append({"factor": "MACD", "impact": "bearish",
                                "text": f"MACD histogram is negative ({mh:+.2f}), showing fading momentum."})

    if rsi_val is not None:
        if rsi_val < 30:
            mom_pts += 14
            reasons.append({"factor": "RSI (14)", "impact": "bullish",
                            "text": f"RSI at {rsi_val:.1f} is deeply oversold (<30) — potential rebound zone."})
        elif 45 <= rsi_val <= 65:
            mom_pts += 8
            reasons.append({"factor": "RSI (14)", "impact": "bullish",
                            "text": f"RSI at {rsi_val:.1f} sits in a healthy bullish zone without overheating."})
        elif rsi_val > 72:
            mom_pts -= 12
            reasons.append({"factor": "RSI (14)", "impact": "bearish",
                            "text": f"RSI at {rsi_val:.1f} is overbought (>72) — short-term pullback risk."})
        elif rsi_val < 40:
            mom_pts -= 6
            reasons.append({"factor": "RSI (14)", "impact": "bearish",
                            "text": f"RSI at {rsi_val:.1f} reflects weak buying momentum."})
    score += mom_pts
    signals_agree.append(1 if mom_pts > 4 else -1 if mom_pts < -4 else 0)

    # 3. Mean Reversion & Valuation (up to ±15)
    val_pts = 0.0
    pb = bb_pct[-1]
    if pb is not None:
        if pb < 0.15:
            val_pts += 7
            reasons.append({"factor": "Bollinger Bands", "impact": "bullish",
                            "text": "Price is near the lower Bollinger Band, indicating stretched downside."})
        elif pb > 0.90:
            val_pts -= 6
            reasons.append({"factor": "Bollinger Bands", "impact": "bearish",
                            "text": "Price is hugging the upper Bollinger Band, indicating stretched upside."})

    pe = row.get("pe")
    dy = row.get("dividend_yield")
    if pe is not None:
        if 0 < pe < 10:
            val_pts += 5
            reasons.append({"factor": "Valuation (P/E)", "impact": "bullish",
                            "text": f"Attractive P/E of {pe:.1f}x relative to earnings."})
        elif pe > 22:
            val_pts -= 4
            reasons.append({"factor": "Valuation (P/E)", "impact": "bearish",
                            "text": f"Elevated P/E of {pe:.1f}x leaves less margin of safety."})
    if dy is not None and dy >= 6:
        val_pts += 4
        reasons.append({"factor": "Dividend Yield", "impact": "bullish",
                        "text": f"Strong dividend yield of {dy:.1f}% cushions downside."})
    val_pts = _within(val_pts, 15)
    score += val_pts
    signals_agree.append(1 if val_pts > 2 else -1 if val_pts < -2 else 0)

    # 4. Volume & Risk-Adjusted ROI (up to ±10)
    risk_pts = 0.0
    ret1d = roi["1d"] or 0.0
    if vol_ratio is not None and vol_ratio > 1.4:
        if ret1d > 0:
            risk_pts += 5
            reasons.append({"factor": "Volume Confirmation", "impact": "bullish",
                            "text": f"Heavy buying volume ({vol_ratio:.2f}x 20-day average) confirms the move."})
        elif ret1d < 0:
            risk_pts -= 5
            reasons.append({"factor": "Volume Confirmation", "impact": "bearish",
                            "text": f"Heavy selling volume ({vol_ratio:.2f}x 20-day average) signals distribution."})
    if roi["sharpe"] is not None:
        if roi["sharpe"] > 1.0:
            risk_pts += 5
            reasons.append({"factor": "Risk-Adjusted ROI", "impact": "bullish",
                            "text": f"Positive Sharpe ratio ({roi['sharpe']:.2f}) shows strong return for the risk."})
        elif roi["sharpe"] < -0.5:
            risk_pts -= 5
            reasons.append({"factor": "Risk-Adjusted ROI", "impact": "bearish",
                            "text": f"Negative Sharpe ratio ({roi['sharpe']:.2f}) shows poor risk-adjusted return."})
    if vol_30 is not None and vol_30 > 45:
        risk_pts -= 3
        reasons.append({"factor": "Volatility", "impact": "warning",
                        "text": f"High annualized volatility ({vol_30:.1f}%) — size positions carefully."})
    risk_pts = _within(risk_pts, 10)
    score += risk_pts
    signals_agree.append(1 if risk_pts > 2 else -1 if risk_pts < -2 else 0)

    # 5. Live News Sentiment (up to ±10)
    news_pts = 0.0
    if total_n > 0:
        news_pts = max(-10.0, min(10.0, news_score * 0.10))
        if pos_n > neg_n:
            reasons.append({"factor": "News", "impact": "bullish",
                            "text": f"News sentiment leans positive ({pos_n} positive, {neg_n} negative, {neu_n} neutral)."})
        elif neg_n > pos_n:
            reasons.append({"factor": "News", "impact": "bearish",
                            "text": f"News sentiment leans negative ({neg_n} negative, {pos_n} positive, {neu_n} neutral)."})
        else:
            reasons.append({"factor": "News", "impact": "neutral",
                            "text": f"Recent news flow is balanced ({total_n} headlines reviewed)."})
    score += news_pts
    if total_n > 0:
        signals_agree.append(1 if news_pts > 1 else -1 if news_pts < -1 else 0)

    final_score = round(max(-100.0, min(100.0, score)), 1)
    verdict = _verdict(final_score)

    # Confidence based on agreement across signal pillars
    direction = 1 if final_score >= 0 else -1
    nonzero = [s for s in signals_agree if s != 0]
    aligned = sum(1 for s in nonzero if s == direction)
    agreement = (aligned / len(nonzero)) if nonzero else 0.5
    data_factor = 1.0 if len(closes) >= 200 else 0.75 if len(closes) >= 60 else 0.5
    confidence = int(round(max(35, min(94, (45 + agreement * 40 + abs(final_score) * 0.15) * data_factor))))

    # Risk-managed Entry / Stop-Loss / Target levels
    risk_unit = atr14 if (atr14 and atr14 > 0) else price * 0.025
    stop_loss = round(max(0.01, min(price - 1.5 * risk_unit, support_20 * 0.99)), 2)
    target_1 = round(max(price + 2.0 * risk_unit, resist_20), 2)
    target_2 = round(max(target_1 + 1.5 * risk_unit, resist_60), 2)
    potential_risk = max(0.01, price - stop_loss)
    potential_reward = max(0.0, target_1 - price)
    rr_ratio = round(potential_reward / potential_risk, 2) if potential_risk > 0 else 0.0

    # Summary one-liner
    top_reason = reasons[0]["text"] if reasons else "Insufficient history for detailed rationale."

    return {
        "symbol": row["symbol"],
        "name": row["name"],
        "sector": row["sector"],
        "close": round(price, 2),
        "as_of": row["trade_date"],
        "verdict": verdict,
        "score": final_score,
        "confidence": confidence,
        "trend": trend_label,
        "top_reason": top_reason,
        "roi": {k: (round(v, 2) if v is not None else None) for k, v in roi.items()},
        "indicators": {
            "sma_20": round(sma20, 2) if sma20 is not None else None,
            "sma_50": round(sma50, 2) if sma50 is not None else None,
            "sma_200": round(sma200, 2) if sma200 is not None else None,
            "rsi_14": round(rsi_val, 2) if rsi_val is not None else None,
            "macd": round(ml, 3) if ml is not None else None,
            "macd_signal": round(ms, 3) if ms is not None else None,
            "macd_hist": round(mh, 3) if mh is not None else None,
            "bb_upper": round(bb_u[-1], 2) if bb_u[-1] is not None else None,
            "bb_lower": round(bb_l[-1], 2) if bb_l[-1] is not None else None,
            "bb_pct": round(pb * 100, 1) if pb is not None else None,
            "atr_14": round(atr14, 2) if atr14 is not None else None,
            "volatility_30d": round(vol_30, 2) if vol_30 is not None else None,
            "volume_ratio": round(vol_ratio, 2) if vol_ratio is not None else None,
            "pe": round(pe, 2) if pe is not None else None,
            "dividend_yield": round(dy, 2) if dy is not None else None,
        },
        "levels": {
            "support_20": round(support_20, 2),
            "resistance_20": round(resist_20, 2),
            "support_60": round(support_60, 2),
            "resistance_60": round(resist_60, 2),
            "stop_loss": stop_loss,
            "target_1": target_1,
            "target_2": target_2,
            "risk_reward": rr_ratio,
            "upside_pct": round((target_1 / price - 1) * 100, 2) if price > 0 else 0.0,
            "downside_pct": round((stop_loss / price - 1) * 100, 2) if price > 0 else 0.0,
        },
        "news_sentiment": {
            "score": round(news_score, 1),
            "positive": pos_n,
            "negative": neg_n,
            "neutral": neu_n,
            "total": total_n,
        },
        "reasons": reasons,
        "price_jumps": price_jumps(history[-253:]),
    }
