"""Pure indicator functions. Each takes closes (oldest first) and returns a list
of the same length, with None where there is not enough history."""
import math


def sma(closes, window):
    out, total = [], 0.0
    for i, close in enumerate(closes):
        total += close
        if i >= window:
            total -= closes[i - window]
        out.append(total / window if i >= window - 1 else None)
    return out


def rsi(closes, period=14):
    """Wilder's RSI."""
    out = [None] * len(closes)
    if len(closes) <= period:
        return out
    changes = [b - a for a, b in zip(closes, closes[1:])]
    gain = sum(max(c, 0) for c in changes[:period]) / period
    loss = sum(max(-c, 0) for c in changes[:period]) / period

    def value():
        if gain == loss == 0:
            return 50.0
        return 100 * gain / (gain + loss)

    out[period] = value()
    for i in range(period, len(changes)):
        gain = (gain * (period - 1) + max(changes[i], 0)) / period
        loss = (loss * (period - 1) + max(-changes[i], 0)) / period
        out[i + 1] = value()
    return out


def pct_return(closes, days):
    return [None if i < days else (c / closes[i - days] - 1) * 100 for i, c in enumerate(closes)]


def volatility(closes, window=30):
    """Sample standard deviation of daily log returns, annualised, in percent."""
    logs = [math.log(b / a) for a, b in zip(closes, closes[1:])]
    out = [None] * len(closes)
    for i in range(window, len(closes)):
        chunk = logs[i - window:i]
        mean = sum(chunk) / window
        variance = sum((x - mean) ** 2 for x in chunk) / (window - 1)
        out[i] = math.sqrt(variance) * math.sqrt(252) * 100
    return out


def gap_pct(closes, averages):
    """How far the price is above (+) or below (-) its average, in percent."""
    return [None if a is None else (c / a - 1) * 100 for c, a in zip(closes, averages)]


def ratio_to_average(values, window=20):
    """Today's value compared with the average of the previous `window` days."""
    return [None if i < window or not sum(values[i - window:i]) else v / (sum(values[i - window:i]) / window)
            for i, v in enumerate(values)]


def compute_all(closes, volumes):
    sma50, sma200 = sma(closes, 50), sma(closes, 200)
    return {
        "sma_50": sma50,
        "sma_200": sma200,
        "gap_sma_50": gap_pct(closes, sma50),
        "gap_sma_200": gap_pct(closes, sma200),
        "rsi_14": rsi(closes),
        "volatility_30d": volatility(closes),
        "return_1d": pct_return(closes, 1),
        "return_1m": pct_return(closes, 21),
        "return_3m": pct_return(closes, 63),
        "return_1y": pct_return(closes, 252),
        "volume_ratio": ratio_to_average(volumes),
    }
