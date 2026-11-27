"""Load config.yaml (watchlist + options); secrets come from environment variables only."""
from __future__ import annotations

import os
from pathlib import Path

import yaml

DEFAULTS = {
    "title": "Daily Stock Brief",
    "data": {"providers": ["yfinance", "stooq"], "history": "2y", "csv_dir": "data"},
    "analysis": {"backtest": True, "backtest_horizon": 20},
    "news": {"enabled": True, "max_items": 3},
    "llm": {"provider": "none"},
    "market": {"skip_if_stale": False, "max_stale_days": 4},
    "output": {"dir": "reports", "site_dir": "site"},
    "notify": {},
}


def _merge(a: dict, b: dict) -> dict:
    out = dict(a)
    for k, v in (b or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load(path: str | None = None, symbols: str | None = None) -> dict:
    cfg = dict(DEFAULTS)
    if path and Path(path).exists():
        cfg = _merge(cfg, yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {})
    # environment overrides (handy for GitHub Actions)
    symbols = symbols or os.environ.get("STOCK_LIST")
    if symbols:
        cfg["watchlist"] = [s.strip() for s in symbols.split(",") if s.strip()]
    if os.environ.get("LLM_PROVIDER"):
        cfg["llm"] = {**cfg.get("llm", {}), "provider": os.environ["LLM_PROVIDER"]}
    if os.environ.get("LLM_MODEL"):
        cfg["llm"] = {**cfg.get("llm", {}), "model": os.environ["LLM_MODEL"]}
    if os.environ.get("LLM_BASE_URL"):
        cfg["llm"] = {**cfg.get("llm", {}), "base_url": os.environ["LLM_BASE_URL"]}
    wl = cfg.get("watchlist") or []
    if not wl:
        raise SystemExit("No watchlist: add `watchlist:` to config.yaml or set STOCK_LIST=AAPL,MSFT")
    cfg["watchlist"] = [w if isinstance(w, dict) else {"symbol": str(w)} for w in wl]
    return cfg
