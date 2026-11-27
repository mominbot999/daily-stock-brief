"""Support / resistance from swing points, plus ATR-based reference distances.

Levels are where price has turned before. They are reference points for reading a chart — not targets,
and not entry or exit instructions.
"""
from __future__ import annotations

import pandas as pd


def swing_points(df: pd.DataFrame, window: int = 5):
    """Local highs/lows: a bar whose high (low) is the max (min) of the surrounding window on both sides."""
    hi = df["high"]
    lo = df["low"]
    w = 2 * window + 1
    is_hi = hi == hi.rolling(w, center=True).max()
    is_lo = lo == lo.rolling(w, center=True).min()
    return hi[is_hi].tolist(), lo[is_lo].tolist()


def cluster(prices, tolerance: float):
    """Merge prices within `tolerance` (fraction) into levels; returns [(level, touches)] sorted by price."""
    out = []
    for p in sorted(prices):
        if out and abs(p / out[-1][0] - 1) <= tolerance:
            lvl, n = out[-1]
            out[-1] = ((lvl * n + p) / (n + 1), n + 1)
        else:
            out.append((p, 1))
    return out


def key_levels(df: pd.DataFrame, lookback: int = 250, max_levels: int = 3):
    """Nearest support levels below and resistance levels above the last close."""
    d = df.tail(lookback)
    close = float(d["close"].iloc[-1])
    highs, lows = swing_points(d)
    atr = float(d["atr14"].iloc[-1]) if "atr14" in d and pd.notna(d["atr14"].iloc[-1]) else close * 0.02
    tol = max(0.01, 0.5 * atr / close)
    levels = cluster(highs + lows, tol)
    support = sorted([(round(l, 2), n) for l, n in levels if l < close * 0.995], key=lambda x: -x[0])[:max_levels]
    resistance = sorted([(round(l, 2), n) for l, n in levels if l > close * 1.005], key=lambda x: x[0])[:max_levels]
    return {
        "support": [{"price": p, "touches": n} for p, n in support],
        "resistance": [{"price": p, "touches": n} for p, n in resistance],
        "atr": round(atr, 4),
        "atr_pct": round(atr / close, 4),
        "two_atr_below": round(close - 2 * atr, 2),
    }
