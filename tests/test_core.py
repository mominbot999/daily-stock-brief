import json

import numpy as np
import pandas as pd
import pytest

from stockbrief import backtest, config, data, grounding, indicators, levels, llm, notify, pipeline, report, signals


@pytest.fixture
def demo():
    return indicators.add_all(data.demo_history("DEMO-TEST"))


# ---------------------------------------------------------------- indicators

def test_sma_ema_basic():
    s = pd.Series([1.0, 2, 3, 4, 5])
    assert indicators.sma(s, 2).tolist()[1:] == [1.5, 2.5, 3.5, 4.5]
    e = indicators.ema(s, 3)
    assert e.iloc[2] == pytest.approx(2.25) and e.iloc[-1] == pytest.approx(4.0625)


def test_rsi_extremes_and_range(demo):
    up = pd.Series(np.arange(1, 40, dtype=float))
    assert indicators.rsi(up).iloc[-1] == 100
    down = pd.Series(np.arange(40, 1, -1, dtype=float))
    assert indicators.rsi(down).iloc[-1] == pytest.approx(0)
    r = demo["rsi14"].dropna()
    assert ((r >= 0) & (r <= 100)).all()


def test_macd_hist_is_line_minus_signal(demo):
    assert (demo["hist"] - (demo["macd"] - demo["signal"])).abs().max() < 1e-9


def test_atr_positive_and_bollinger_order(demo):
    assert (demo["atr14"].dropna() > 0).all()
    d = demo.dropna(subset=["bb_upper"])
    assert (d["bb_upper"] >= d["bb_lower"]).all()


def test_pct_change_and_drawdown():
    s = pd.Series([100.0, 110, 99])
    assert indicators.pct_change(s, 1) == pytest.approx(-0.1)
    assert indicators.max_drawdown(s) == pytest.approx(-0.1)
    assert indicators.pct_change(s, 5) is None


# ---------------------------------------------------------------- signals / backtest

def test_score_bounds_and_reasons(demo):
    a = signals.assess(demo)
    assert 0 <= a.score <= 100
    assert a.label in [l for _, l in signals.LABELS]
    assert sum(c.max_points for c in a.components) == 100
    assert all(c.reasons for c in a.components)


def test_no_look_ahead(demo):
    """The score for a past day must not change when future data is added."""
    past = signals.assess(demo.iloc[:300]).score
    full = signals.score_series(demo.iloc[:310], step=1)
    assert full.loc[demo.index[299]] == past


def test_uptrend_scores_higher_than_downtrend():
    idx = pd.bdate_range("2024-01-01", periods=300)
    up = np.linspace(50, 150, 300) * (1 + 0.01 * np.sin(np.arange(300)))
    def frame(c):
        return indicators.add_all(pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1e6}, index=idx))
    assert signals.assess(frame(up)).score > signals.assess(frame(up[::-1])).score + 30


def test_backtest_shape(demo):
    bt = backtest.run(demo, horizon=20)
    assert bt is not None and bt.days > 100
    assert sum(b.days for b in bt.buckets) == bt.days
    assert bt.verdict


def test_levels_sides(demo):
    lv = levels.key_levels(demo)
    close = demo["close"].iloc[-1]
    assert all(l["price"] < close for l in lv["support"])
    assert all(l["price"] > close for l in lv["resistance"])


# ---------------------------------------------------------------- grounding + LLM

FACTS = {"close": 187.43, "change_1d": 0.034, "rsi14": 62.7, "score": 71.0, "support": [181.2], "text": "RSI 63 positive"}


@pytest.mark.parametrize("text,ok", [
    ("Closed at $187.43, up 3.4%, RSI 63, score 71/100.", True),
    ("Up 3% with the 50-day and 200-day averages rising since 2025.", True),
    ("Support sits near 181.", True),
    ("It jumped 8% to 190.", False),
    ("Analysts see a target of $250.", False),
])
def test_grounding(text, ok):
    assert (grounding.check(text, FACTS) == []) is ok


def test_narrate_rejects_hallucinations(monkeypatch):
    calls = []
    def fake(cfg, system, user):
        calls.append(user)
        return "Shares closed at 187.43 and could reach 250 soon." if len(calls) == 1 else "Shares closed at 187.43, up 3.4%."
    monkeypatch.setattr(llm, "complete", fake)
    text, src = llm.narrate({"provider": "openai"}, FACTS, "fallback")
    assert src == "ai-verified" and "250" not in text
    assert "not in the facts: 250" in calls[1]


def test_narrate_falls_back(monkeypatch):
    monkeypatch.setattr(llm, "complete", lambda *a: "Target 999.")
    text, src = llm.narrate({"provider": "openai"}, FACTS, "fallback")
    assert text == "fallback" and src.startswith("template (AI rejected")


def test_narrate_without_provider():
    assert llm.narrate({"provider": "none"}, FACTS, "fb") == ("fb", "template")


def test_template_narrative_is_grounded(demo):
    sym = {"symbol": "DEMO-TEST"}
    a = signals.assess(demo)
    f = pipeline.facts_for(sym, demo, a, levels.key_levels(demo), backtest.run(demo), [])
    assert grounding.check(pipeline.template_narrative(f), f) == []


# ---------------------------------------------------------------- data / config / output

def test_clean_handles_tz_and_duplicates():
    idx = pd.to_datetime(["2024-01-02 09:30", "2024-01-02 16:00", "2024-01-03 00:00"]).tz_localize("America/New_York")
    df = pd.DataFrame({"Open": [1, 1, 2], "High": [1, 1, 2], "Low": [1, 1, 2], "Close": [1, 1.5, 2], "Volume": [1, 1, 1]}, index=idx)
    out = data._clean(df)
    assert len(out) == 2 and out.index.tz is None and out["close"].iloc[0] == 1.5


def test_stooq_symbol_mapping():
    assert data.stooq_symbol("AAPL") == "aapl.us"
    assert data.stooq_symbol("7203.T") == "7203.jp"


def test_csv_provider(tmp_path):
    df = data.demo_history("DEMO-CSV").reset_index().rename(columns={"index": "Date"})
    df.columns = [c.capitalize() for c in df.columns]
    df.to_csv(tmp_path / "GP.csv", index=False)
    out, prov = data.get_history("GP", providers=["csv"], csv_dir=str(tmp_path))
    assert prov == "csv" and len(out) == len(df)


def test_config_env(monkeypatch, tmp_path):
    monkeypatch.setenv("STOCK_LIST", "AAPL, MSFT")
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    cfg = config.load(str(tmp_path / "missing.yaml"))
    assert [s["symbol"] for s in cfg["watchlist"]] == ["AAPL", "MSFT"]
    assert cfg["llm"]["provider"] == "anthropic" and cfg["data"]["providers"] == ["yfinance", "stooq"]


def test_end_to_end_demo(tmp_path):
    cfg = config.load(None, "DEMO-A,DEMO-B")
    cfg["llm"] = {"provider": "none"}
    brief = pipeline.run_all(cfg)
    assert len(brief["results"]) == 2 and not brief["errors"]
    paths = report.write_all(brief, str(tmp_path / "r"), str(tmp_path / "site"))
    html = (tmp_path / "site" / "index.html").read_text()
    assert "<svg" in html and "not investment advice" in html
    assert (tmp_path / "r" / "latest.md").read_text().count("\n## ") == 2
    text = notify.plain_text(brief)
    assert "DEMO-A" in text and "not investment advice" in text


def test_bad_symbol_does_not_stop_brief(monkeypatch):
    cfg = config.load(None, "DEMO-A,NOPE")
    cfg["llm"] = {"provider": "none"}
    monkeypatch.setattr(data, "yfinance_history", lambda *a, **k: (_ for _ in ()).throw(data.DataError("offline")))
    monkeypatch.setattr(data, "stooq_history", lambda *a, **k: (_ for _ in ()).throw(data.DataError("offline")))
    brief = pipeline.run_all(cfg)
    assert [r["symbol"] for r in brief["results"]] == ["DEMO-A"] and brief["errors"][0]["symbol"] == "NOPE"


def test_chunks_respect_limit():
    text = "\n".join("x" * 50 for _ in range(200))
    parts = list(notify.chunks(text, 1900))
    assert all(len(p) <= 1900 for p in parts) and "".join(parts).count("x") == 50 * 200


def test_dry_run_reports_configured_channels(monkeypatch):
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://example.invalid/x")
    brief = pipeline.run_all({**config.load(None, "DEMO-A"), "llm": {"provider": "none"}})
    assert notify.send_all(brief, "", dry_run=True) == {"discord": "dry-run"}
