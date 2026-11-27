"""Command line:

  python -m stockbrief run      [--config config.yaml] [--symbols AAPL,MSFT] [--no-llm] [--no-news] [--dry-run]
  python -m stockbrief backtest AAPL [--horizon 20]
  python -m stockbrief check    [--config config.yaml]        # validate config, show which channels/LLM are set up
  python -m stockbrief demo                                   # offline demo with synthetic data → reports/ + site/
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import date

from . import backtest, config, data, indicators, notify, pipeline, report


def _setup_logging(verbose: bool):
    logging.basicConfig(level=logging.INFO if verbose else logging.WARNING, format="%(levelname)s %(name)s: %(message)s")


def cmd_run(a):
    cfg = config.load(a.config, a.symbols)
    if a.no_llm:
        cfg["llm"] = {"provider": "none"}
    if a.no_news:
        cfg["news"]["enabled"] = False
    brief = pipeline.run_all(cfg)
    if not brief["results"]:
        print(json.dumps(brief["errors"], indent=1), file=sys.stderr)
        sys.exit("No symbol could be analysed.")
    m = cfg.get("market", {})
    last = max(date.fromisoformat(r["facts"]["date"]) for r in brief["results"])
    if m.get("skip_if_stale") and (date.today() - last).days > m.get("max_stale_days", 4):
        print(f"Latest data is from {last} — market closed / holiday; skipping report and notifications.")
        return
    paths = report.write_all(brief, cfg["output"]["dir"], cfg["output"].get("site_dir"))
    status = notify.send_all(brief, report.html_page(brief), dry_run=a.dry_run)
    print(notify.plain_text(brief))
    print("\nFiles:", json.dumps(paths, indent=1))
    print("Notifications:", status or "none configured")


def cmd_backtest(a):
    df, provider = data.get_history(a.symbol, period=a.period)
    df = indicators.add_all(df)
    res = backtest.run(df, horizon=a.horizon, step=1)
    if res is None:
        sys.exit("Not enough history for a backtest (need ~1 year).")
    print(f"{a.symbol} ({provider}) — {res.days} days, {res.horizon}-day forward returns")
    print(f"{'bucket':<12}{'days':>6}{'avg':>9}{'positive':>10}")
    print(f"{'all days':<12}{res.days:>6}{res.base_avg_return:>9.2%}{res.base_hit_rate:>10.0%}")
    for b in res.buckets:
        avg = "—" if b.avg_return is None else f"{b.avg_return:.2%}"
        hit = "—" if b.hit_rate is None else f"{b.hit_rate:.0%}"
        print(f"{b.bucket:<12}{b.days:>6}{avg:>9}{hit:>10}")
    print("\n" + res.verdict)


def cmd_check(a):
    cfg = config.load(a.config, a.symbols)
    print("Watchlist:", ", ".join(s["symbol"] for s in cfg["watchlist"]))
    print("Data providers:", ", ".join(cfg["data"]["providers"]))
    llm = cfg.get("llm", {})
    has_key = bool(os.environ.get("LLM_API_KEY")) or llm.get("provider") in ("none", None) or (llm.get("base_url") or "").startswith("http://localhost")
    print(f"LLM: {llm.get('provider')} {llm.get('model') or ''} {'(key set)' if has_key else '(LLM_API_KEY missing!)'}")
    ch = notify.send_all({"title": "", "results": [], "errors": []}, "", dry_run=True)
    print("Notification channels:", ", ".join(ch) or "none (reports are still written to files)")


def cmd_demo(a):
    cfg = config.load(None, "DEMO-ALPHA,DEMO-BRAVO,DEMO-CHARLIE,DEMO-DELTA")
    cfg["title"] = "Daily Stock Brief — demo (synthetic data)"
    cfg["news"]["enabled"] = False
    cfg["llm"] = {"provider": "none"}
    brief = pipeline.run_all(cfg)
    paths = report.write_all(brief, a.out, a.site)
    print(notify.plain_text(brief))
    print("\nFiles:", json.dumps(paths, indent=1))


def main(argv=None):
    p = argparse.ArgumentParser(prog="stockbrief", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--config", default="config.yaml")
    r.add_argument("--symbols")
    r.add_argument("--no-llm", action="store_true")
    r.add_argument("--no-news", action="store_true")
    r.add_argument("--dry-run", action="store_true", help="write reports but don't send notifications")
    r.set_defaults(fn=cmd_run)
    b = sub.add_parser("backtest")
    b.add_argument("symbol")
    b.add_argument("--horizon", type=int, default=20)
    b.add_argument("--period", default="5y")
    b.set_defaults(fn=cmd_backtest)
    c = sub.add_parser("check")
    c.add_argument("--config", default="config.yaml")
    c.add_argument("--symbols")
    c.set_defaults(fn=cmd_check)
    d = sub.add_parser("demo")
    d.add_argument("--out", default="reports/demo")
    d.add_argument("--site", default="site/demo")
    d.set_defaults(fn=cmd_demo)
    a = p.parse_args(argv)
    _setup_logging(a.verbose)
    a.fn(a)


if __name__ == "__main__":
    main()
