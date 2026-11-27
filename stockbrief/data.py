"""Price data providers with automatic fallback. All return a DataFrame indexed by date with
lower-case columns: open, high, low, close, volume (split/dividend-adjusted where the source supports it).

Providers:
  yfinance  — free, global (US, .HK, .NS/.BO, .T, .L, .TO, .AX, .KS, …), no key
  stooq     — free CSV fallback for US/EU/JP symbols, no key
  csv       — your own files: <dir>/<SYMBOL>.csv with Date,Open,High,Low,Close,Volume (any market, e.g. DSE)
  demo      — deterministic synthetic data for symbols starting with DEMO (tests, offline demos)
"""
from __future__ import annotations

import hashlib
import io
import logging
from pathlib import Path

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)
PERIOD_DAYS = {"6mo": 183, "1y": 366, "2y": 731, "3y": 1096, "5y": 1827}


class DataError(RuntimeError):
    pass


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.rename(columns=str.lower)
    if "adj close" in df.columns and "close" not in df.columns:
        df["close"] = df["adj close"]
    missing = {"open", "high", "low", "close", "volume"} - set(df.columns)
    if missing:
        raise DataError(f"missing columns {missing}")
    df = df[["open", "high", "low", "close", "volume"]].astype(float)
    idx = pd.to_datetime(df.index)
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_localize(None)
    df.index = idx.normalize()
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df = df[(df["close"] > 0) & df["close"].notna()]
    if df.empty:
        raise DataError("no rows")
    return df


def yfinance_history(symbol: str, period: str = "2y") -> pd.DataFrame:
    try:
        import yfinance as yf
    except ImportError as e:
        raise DataError("yfinance not installed (pip install yfinance)") from e
    df = yf.Ticker(symbol).history(period=period, auto_adjust=True)
    if df is None or df.empty:
        raise DataError(f"yfinance returned no data for {symbol}")
    return _clean(df)


def stooq_symbol(symbol: str) -> str:
    s = symbol.lower()
    if "." not in s:
        return s + ".us"
    base, suf = s.rsplit(".", 1)
    return {"t": f"{base}.jp", "l": f"{base}.uk", "de": f"{base}.de", "hk": f"{base}.hk"}.get(suf, s)


def stooq_history(symbol: str, period: str = "2y") -> pd.DataFrame:
    import requests
    url = f"https://stooq.com/q/d/l/?s={stooq_symbol(symbol)}&i=d"
    r = requests.get(url, timeout=20, headers={"User-Agent": "daily-stock-brief"})
    r.raise_for_status()
    if not r.text.startswith("Date"):
        raise DataError(f"stooq has no data for {symbol}")
    df = pd.read_csv(io.StringIO(r.text), index_col="Date", parse_dates=True)
    df = _clean(df)
    return df[df.index >= df.index[-1] - pd.Timedelta(days=PERIOD_DAYS.get(period, 731))]


def csv_history(symbol: str, directory: str = "data") -> pd.DataFrame:
    path = Path(directory) / f"{symbol}.csv"
    if not path.exists():
        raise DataError(f"{path} not found")
    df = pd.read_csv(path)
    date_col = next(c for c in df.columns if c.lower() in ("date", "datetime", "time"))
    return _clean(df.set_index(date_col))


def demo_history(symbol: str, days: int = 520, end: str | None = None) -> pd.DataFrame:
    """Synthetic but realistic-looking OHLCV (geometric random walk with regimes), seeded by the symbol."""
    seed = int(hashlib.sha256(symbol.encode()).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(end=pd.Timestamp(end or "2026-11-27"), periods=days)
    drift = np.repeat(rng.normal(0.0006, 0.0012, days // 60 + 1), 60)[:days]
    rets = drift + rng.normal(0, 0.016, days)
    close = 100 * np.exp(np.cumsum(rets))
    spread = np.abs(rng.normal(0, 0.009, days)) * close
    open_ = close * (1 + rng.normal(0, 0.004, days))
    high = np.maximum(open_, close) + spread
    low = np.minimum(open_, close) - spread
    vol = rng.lognormal(15, 0.35, days) * (1 + 3 * np.abs(rets))
    return pd.DataFrame({"open": open_, "high": high, "low": low, "close": close, "volume": vol}, index=idx)


def get_history(symbol: str, providers=("yfinance", "stooq"), period: str = "2y", csv_dir: str = "data") -> tuple[pd.DataFrame, str]:
    """Try providers in order; return (data, provider_name)."""
    if symbol.upper().startswith("DEMO"):
        return demo_history(symbol), "demo"
    errors = []
    for p in providers:
        try:
            if p == "yfinance":
                df = yfinance_history(symbol, period)
            elif p == "stooq":
                df = stooq_history(symbol, period)
            elif p == "csv":
                df = csv_history(symbol, csv_dir)
            else:
                raise DataError(f"unknown provider {p}")
            if len(df) < 60:
                raise DataError(f"only {len(df)} rows")
            return df, p
        except Exception as e:  # noqa: BLE001 — every provider failure is recoverable
            errors.append(f"{p}: {e}")
            log.warning("data provider %s failed for %s: %s", p, symbol, e)
    raise DataError(f"no data for {symbol} ({'; '.join(errors)})")
