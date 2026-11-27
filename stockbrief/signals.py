"""Transparent, rule-based scoring. Every point in the score comes with a human-readable reason.

The score (0–100) is the sum of five components. It describes the *technical condition* of a stock
from price and volume alone. It is not a prediction and not advice — the backtest module measures
how informative it has actually been for each symbol.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict

import numpy as np
import pandas as pd

MIN_BARS = 60


@dataclass
class Component:
    name: str
    points: float
    max_points: float
    reasons: list[str] = field(default_factory=list)


@dataclass
class Assessment:
    score: float
    label: str
    components: list[Component]
    flags: list[str]  # risk warnings

    def to_dict(self):
        return asdict(self)


LABELS = [(75, "Strong uptrend"), (60, "Constructive"), (40, "Neutral"), (25, "Weak"), (0, "Downtrend")]


def label_for(score: float) -> str:
    return next(name for cut, name in LABELS if score >= cut)


def _f(x):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else float(x)


def assess(df: pd.DataFrame) -> Assessment:
    """Score the last row of an indicator DataFrame (see indicators.add_all)."""
    if len(df) < MIN_BARS:
        raise ValueError(f"need at least {MIN_BARS} bars, got {len(df)}")
    r = df.iloc[-1]
    close = float(r["close"])
    comps: list[Component] = []
    flags: list[str] = []

    # 1. Trend (0–30): price vs moving averages and their order
    t = Component("Trend", 0, 30)
    s20, s50, s200 = _f(r.get("sma20")), _f(r.get("sma50")), _f(r.get("sma200"))
    if s20 and close > s20:
        t.points += 6; t.reasons.append("Price is above the 20-day average")
    elif s20:
        t.reasons.append("Price is below the 20-day average")
    if s50 and close > s50:
        t.points += 8; t.reasons.append("Price is above the 50-day average")
    elif s50:
        t.reasons.append("Price is below the 50-day average")
    if s200:
        if close > s200:
            t.points += 8; t.reasons.append("Price is above the 200-day average (long-term uptrend)")
        else:
            t.reasons.append("Price is below the 200-day average (long-term downtrend)")
    else:
        t.points += 4; t.reasons.append("Less than 200 days of history; long-term trend not scored")
    if s20 and s50 and s20 > s50:
        t.points += 4; t.reasons.append("20-day average is above the 50-day average")
    sma50_prev = _f(df["sma50"].iloc[-11]) if len(df) > 11 else None
    if s50 and sma50_prev and s50 > sma50_prev:
        t.points += 4; t.reasons.append("50-day average is rising")
    comps.append(t)

    # 2. Momentum (0–25): RSI zone + MACD
    m = Component("Momentum", 0, 25)
    rsi = _f(r.get("rsi14"))
    if rsi is not None:
        if 50 <= rsi <= 70:
            m.points += 12; m.reasons.append(f"RSI {rsi:.0f}: positive momentum without being overbought")
        elif rsi > 70:
            m.points += 7; m.reasons.append(f"RSI {rsi:.0f}: strong but overbought")
            flags.append(f"Overbought (RSI {rsi:.0f}) — pullbacks are common from here")
        elif 40 <= rsi < 50:
            m.points += 6; m.reasons.append(f"RSI {rsi:.0f}: neutral momentum")
        elif rsi < 30:
            m.points += 3; m.reasons.append(f"RSI {rsi:.0f}: oversold")
            flags.append(f"Oversold (RSI {rsi:.0f}) — selling pressure is heavy")
        else:
            m.points += 3; m.reasons.append(f"RSI {rsi:.0f}: weak momentum")
    hist, macd_line = _f(r.get("hist")), _f(r.get("macd"))
    hist_prev = _f(df["hist"].iloc[-2]) if len(df) > 1 else None
    if hist is not None:
        if hist > 0:
            m.points += 8; m.reasons.append("MACD is above its signal line")
        else:
            m.reasons.append("MACD is below its signal line")
        if hist_prev is not None and hist > hist_prev:
            m.points += 5; m.reasons.append("MACD histogram is improving")
        if hist_prev is not None and np.sign(hist) != np.sign(hist_prev):
            m.reasons.append("MACD crossed its signal line today")
    comps.append(m)

    # 3. Position in range (0–15): where price sits in its 52-week range
    p = Component("Range position", 0, 15)
    hi, lo = _f(r.get("high52")), _f(r.get("low52"))
    if hi and lo and hi > lo:
        pos = (close - lo) / (hi - lo)
        p.points += round(15 * pos, 1)
        p.reasons.append(f"Price is at {pos:.0%} of its 52-week range")
        if close >= hi * 0.98:
            p.reasons.append("Trading near a 52-week high")
        if close <= lo * 1.02:
            flags.append("Trading near a 52-week low")
    comps.append(p)

    # 4. Volume confirmation (0–15)
    v = Component("Volume", 0, 15)
    vol, vavg = _f(r.get("volume")), _f(r.get("vol_avg20"))
    chg = float(close / df["close"].iloc[-2] - 1) if len(df) > 1 else 0.0
    if vol and vavg:
        ratio = vol / vavg
        if chg > 0 and ratio >= 1.2:
            v.points += 15; v.reasons.append(f"Up day on {ratio:.1f}× average volume (buyers in control)")
        elif chg > 0:
            v.points += 9; v.reasons.append(f"Up day on {ratio:.1f}× average volume")
        elif chg < 0 and ratio >= 1.5:
            v.points += 0; v.reasons.append(f"Down day on heavy volume ({ratio:.1f}× average)")
            flags.append(f"Heavy selling volume ({ratio:.1f}× the 20-day average)")
        else:
            v.points += 6; v.reasons.append(f"Down day on {ratio:.1f}× average volume (light selling)")
    comps.append(v)

    # 5. Risk (0–15): lower volatility and smaller distance from the 20-day average score higher
    k = Component("Risk", 15, 15)
    vol20 = _f(r.get("vol20"))
    if vol20 is not None:
        if vol20 > 0.6:
            k.points -= 8; k.reasons.append(f"Very high volatility ({vol20:.0%} annualised)")
            flags.append(f"Very high volatility ({vol20:.0%} annualised)")
        elif vol20 > 0.35:
            k.points -= 4; k.reasons.append(f"Elevated volatility ({vol20:.0%} annualised)")
        else:
            k.reasons.append(f"Moderate volatility ({vol20:.0%} annualised)")
    if s20:
        ext = close / s20 - 1
        if ext > 0.12:
            k.points -= 5; k.reasons.append(f"Price is {ext:.0%} above its 20-day average (extended)")
            flags.append(f"Extended {ext:.0%} above the 20-day average")
        elif ext < -0.12:
            k.points -= 3; k.reasons.append(f"Price is {abs(ext):.0%} below its 20-day average")
    comps.append(k)

    score = round(max(0.0, min(100.0, sum(c.points for c in comps))), 1)
    return Assessment(score=score, label=label_for(score), components=comps, flags=flags)


def score_series(df: pd.DataFrame, step: int = 1) -> pd.Series:
    """Score every bar using only data up to that bar (no look-ahead). Used by the backtest."""
    vals, idx = [], []
    for i in range(MIN_BARS, len(df) + 1, step):
        vals.append(assess(df.iloc[:i]).score)
        idx.append(df.index[i - 1])
    return pd.Series(vals, index=idx, name="score")
