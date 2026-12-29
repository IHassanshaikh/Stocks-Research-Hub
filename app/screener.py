"""User-defined screens. Rules are fixed and neutral; the user picks the thresholds."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Sector = Literal["Automobile", "Banking", "Cement", "Energy", "Fertilizer", "Food", "Insurance", "Pharma",
                 "Technology", "Textile"]
SECTORS = list(Sector.__args__)

METRICS = {
    "gap_sma_50": ("Price vs 50-day average", "%"),
    "gap_sma_200": ("Price vs 200-day average", "%"),
    "rsi_14": ("RSI (14)", ""),
    "return_1d": ("1-day change", "%"),
    "return_1m": ("1-month return", "%"),
    "return_3m": ("3-month return", "%"),
    "return_1y": ("1-year return", "%"),
    "volatility_30d": ("30-day volatility (yearly)", "%"),
    "volume_ratio": ("Volume vs 20-day average", "x"),
    "pe": ("P/E ratio", ""),
    "dividend_yield": ("Dividend yield", "%"),
}


PRESETS = [
    {"name": "Steady and rising", "about": "Small price swings, above the long-term average",
     "rules": [("volatility_30d", "below", 25), ("gap_sma_200", "above", 0)]},
    {"name": "Dividend payers", "about": "Dividend yield above 4% and a positive P/E below 15",
     "rules": [("dividend_yield", "above", 4), ("pe", "below", 15)]},
    {"name": "Strong recent momentum", "about": "Up over 10% in three months, above both averages",
     "rules": [("return_3m", "above", 10), ("gap_sma_50", "above", 0), ("gap_sma_200", "above", 0)]},
    {"name": "Fallen a lot", "about": "Down over 10% in a year, RSI below 45",
     "rules": [("return_1y", "below", -10), ("rsi_14", "below", 45)]},
    {"name": "Unusual volume", "about": "Volume at least 1.5 times its 20-day average",
     "rules": [("volume_ratio", "above", 1.5)]},
]


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    metric: Literal["gap_sma_50", "gap_sma_200", "rsi_14", "return_1d", "return_1m", "return_3m", "return_1y",
                    "volatility_30d", "volume_ratio", "pe", "dividend_yield", "sector"]
    op: Literal["above", "below", "is"]
    value: float | None = Field(default=None, allow_inf_nan=False)
    sector: Sector | None = None

    @model_validator(mode="after")
    def consistent(self):
        if self.metric == "sector":
            if self.op != "is" or self.sector is None:
                raise ValueError("A sector rule needs a sector")
        elif self.op == "is" or self.value is None:
            raise ValueError("This rule needs above or below, and a number")
        return self


def run(rows, rules):
    """Number rules must all pass; several sector rules mean 'any of these sectors'.
    Stocks missing a needed value are reported separately, never silently dropped."""
    sectors = {r.sector for r in rules if r.metric == "sector"}
    numeric = [r for r in rules if r.metric != "sector"]
    matches, missing = [], []
    for row in rows:
        if sectors and row["sector"] not in sectors:
            continue
        checks = [(r, row[r.metric]) for r in numeric]
        if any(v is not None and not (v > r.value if r.op == "above" else v < r.value) for r, v in checks):
            continue
        gaps = [METRICS[r.metric][0] for r, v in checks if v is None]
        if gaps:
            missing.append({"symbol": row["symbol"], "name": row["name"], "missing": gaps})
            continue
        reasons = [{"label": METRICS[r.metric][0], "unit": METRICS[r.metric][1], "actual": v,
                    "op": r.op, "threshold": r.value} for r, v in checks]
        matches.append({**row, "reasons": reasons})
    return {"matches": matches, "missing": missing, "checked": len(rows)}
