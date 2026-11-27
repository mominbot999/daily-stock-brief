"""Technical indicators computed with pandas only. Every function takes/returns pandas objects indexed by date.

Conventions match the common definitions used by charting platforms:
RSI and ATR use Wilder's smoothing; MACD is EMA(12) - EMA(26) with a 9-period signal line.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    avg_loss = loss.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.where(avg_loss != 0, 100.0).where(avg_gain.notna())


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = ema(close, fast) - ema(close, slow)
    sig = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return pd.DataFrame({"macd": line, "signal": sig, "hist": line - sig})


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0) -> pd.DataFrame:
    mid = sma(close, n)
    sd = close.rolling(n, min_periods=n).std(ddof=0)
    upper, lower = mid + k * sd, mid - k * sd
    pct_b = (close - lower) / (upper - lower)
    return pd.DataFrame({"mid": mid, "upper": upper, "lower": lower, "pct_b": pct_b})


def true_range(df: pd.DataFrame) -> pd.Series:
    prev = df["close"].shift(1)
    return pd.concat([df["high"] - df["low"], (df["high"] - prev).abs(), (df["low"] - prev).abs()], axis=1).max(axis=1)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    return true_range(df).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def volatility(close: pd.Series, n: int = 20, periods_per_year: int = 252) -> pd.Series:
    """Annualised volatility of daily log returns over n days."""
    return np.log(close).diff().rolling(n, min_periods=n).std() * np.sqrt(periods_per_year)


def max_drawdown(close: pd.Series) -> float:
    peak = close.cummax()
    return float((close / peak - 1).min())


def pct_change(close: pd.Series, n: int) -> float | None:
    if len(close) <= n:
        return None
    return float(close.iloc[-1] / close.iloc[-1 - n] - 1)


def add_all(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of OHLCV df with all indicator columns added."""
    out = df.copy()
    c = out["close"]
    for n in (20, 50, 200):
        out[f"sma{n}"] = sma(c, n)
    out["ema12"], out["ema26"] = ema(c, 12), ema(c, 26)
    out["rsi14"] = rsi(c)
    out = out.join(macd(c))
    bb = bollinger(c)
    out["bb_upper"], out["bb_lower"], out["bb_pct"] = bb["upper"], bb["lower"], bb["pct_b"]
    out["atr14"] = atr(out)
    out["vol20"] = volatility(c)
    out["vol_avg20"] = out["volume"].rolling(20, min_periods=20).mean()
    out["high52"] = out["high"].rolling(252, min_periods=20).max()
    out["low52"] = out["low"].rolling(252, min_periods=20).min()
    return out
