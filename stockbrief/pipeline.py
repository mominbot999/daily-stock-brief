"""Analyse one symbol end to end: data → indicators → score → levels → backtest → news → narrative."""
from __future__ import annotations

import logging
from datetime import datetime, timezone

import pandas as pd

from . import backtest, data, indicators, levels, llm, news, signals

log = logging.getLogger(__name__)


def _r(x, n=2):
    return None if x is None or pd.isna(x) else round(float(x), n)


def facts_for(sym: dict, df: pd.DataFrame, a: signals.Assessment, lv: dict, bt, headlines) -> dict:
    r = df.iloc[-1]
    c = df["close"]
    return {
        "symbol": sym["symbol"],
        "name": sym.get("name") or sym["symbol"],
        "date": df.index[-1].strftime("%Y-%m-%d"),
        "close": _r(r["close"]),
        "change_1d": _r(indicators.pct_change(c, 1), 4),
        "change_5d": _r(indicators.pct_change(c, 5), 4),
        "change_20d": _r(indicators.pct_change(c, 20), 4),
        "change_60d": _r(indicators.pct_change(c, 60), 4),
        "sma20": _r(r["sma20"]), "sma50": _r(r["sma50"]), "sma200": _r(r["sma200"]),
        "rsi14": _r(r["rsi14"], 1),
        "macd_hist": _r(r["hist"], 3),
        "volume_vs_avg20": _r(r["volume"] / r["vol_avg20"], 2) if pd.notna(r["vol_avg20"]) and r["vol_avg20"] else None,
        "volatility_annual": _r(r["vol20"], 3),
        "high_52w": _r(r["high52"]), "low_52w": _r(r["low52"]),
        "drawdown_from_52w_high": _r(r["close"] / r["high52"] - 1, 4) if pd.notna(r["high52"]) else None,
        "score": a.score,
        "label": a.label,
        "components": {comp.name: {"points": round(comp.points, 1), "max": comp.max_points, "reasons": comp.reasons} for comp in a.components},
        "risk_flags": a.flags,
        "support": [l["price"] for l in lv["support"]],
        "resistance": [l["price"] for l in lv["resistance"]],
        "atr_pct": lv["atr_pct"],
        "backtest": None if bt is None else {
            "horizon_days": bt.horizon, "verdict": bt.verdict,
            "high_score_avg_return": _r(bt.buckets[-1].avg_return, 4), "all_days_avg_return": _r(bt.base_avg_return, 4)},
        "headlines": [h["title"] for h in headlines],
    }


def template_narrative(f: dict) -> str:
    """Deterministic summary built only from the facts (used when no AI is configured or AI output fails checks)."""
    parts = []
    ch = f.get("change_1d")
    move = "was flat" if ch is None or abs(ch) < 0.001 else (f"rose {ch:.1%}" if ch > 0 else f"fell {abs(ch):.1%}")
    parts.append(f"{f['name']} {move} to {f['close']:,} on {f['date']}; the technical score is {f['score']:.0f}/100 ({f['label'].lower()}).")
    trend = f["components"].get("Trend", {}).get("reasons", [])
    if trend:
        parts.append(trend[0] + (", and " + trend[2][0].lower() + trend[2][1:] if len(trend) > 2 else "") + ".")
    if f.get("rsi14") is not None:
        parts.append(f["components"]["Momentum"]["reasons"][0] + ".")
    if f["risk_flags"]:
        parts.append("Watch: " + "; ".join(x[0].lower() + x[1:] for x in f["risk_flags"][:2]) + ".")
    lv = []
    if f["support"]:
        lv.append(f"support near {f['support'][0]:,}")
    if f["resistance"]:
        lv.append(f"resistance near {f['resistance'][0]:,}")
    if lv:
        parts.append("Chart levels: " + " and ".join(lv) + ".")
    if f.get("backtest"):
        parts.append(f["backtest"]["verdict"])
    return " ".join(parts)


def analyse(sym: dict, cfg: dict) -> dict:
    dcfg = cfg.get("data", {})
    raw, provider = data.get_history(sym["symbol"], providers=dcfg.get("providers", ["yfinance", "stooq"]),
                                     period=dcfg.get("history", "2y"), csv_dir=dcfg.get("csv_dir", "data"))
    df = indicators.add_all(raw)
    a = signals.assess(df)
    lv = levels.key_levels(df)
    bt = backtest.run(df, horizon=cfg.get("analysis", {}).get("backtest_horizon", 20)) if cfg.get("analysis", {}).get("backtest", True) else None
    ncfg = cfg.get("news", {})
    headlines = []
    if ncfg.get("enabled", True) and provider != "demo":
        headlines = news.google_news(sym.get("news_query") or f"{sym.get('name') or sym['symbol']} stock", ncfg.get("max_items", 3))
    f = facts_for(sym, df, a, lv, bt, headlines)
    fallback = template_narrative(f)
    text, source = llm.narrate(cfg.get("llm", {}), f, fallback)
    return {"symbol": sym["symbol"], "name": f["name"], "provider": provider, "facts": f, "assessment": a.to_dict(),
            "levels": lv, "backtest": bt.to_dict() if bt else None, "news": headlines, "narrative": text,
            "narrative_source": source, "chart": _chart_data(df)}


def _chart_data(df: pd.DataFrame, n: int = 130) -> dict:
    d = df.tail(n)
    clean = lambda s: [None if pd.isna(v) else round(float(v), 4) for v in s]  # noqa: E731
    return {"dates": [x.strftime("%Y-%m-%d") for x in d.index], "close": clean(d["close"]),
            "sma20": clean(d["sma20"]), "sma50": clean(d["sma50"]), "volume": clean(d["volume"])}


def run_all(cfg: dict) -> dict:
    results, errors = [], []
    for sym in cfg["watchlist"]:
        try:
            log.info("analysing %s", sym["symbol"])
            results.append(analyse(sym, cfg))
        except Exception as e:  # noqa: BLE001 — one bad symbol must not stop the brief
            log.error("failed %s: %s", sym["symbol"], e)
            errors.append({"symbol": sym["symbol"], "error": str(e)})
    results.sort(key=lambda r: -r["assessment"]["score"])
    return {"generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "results": results, "errors": errors,
            "title": cfg.get("title", "Daily Stock Brief")}
