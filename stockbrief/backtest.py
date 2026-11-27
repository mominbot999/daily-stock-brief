"""How informative has the score been for this symbol? Honest, look-ahead-free evaluation.

For every past day we compute the score using only data up to that day, then look at what the
price did over the next N days. Results are grouped by score bucket and compared with the average
N-day return of all days (the base rate). If high scores don't beat the base rate, the report says so.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict

import pandas as pd

from .signals import score_series

BUCKETS = [(0, 40, "score < 40"), (40, 60, "40–60"), (60, 101, "score ≥ 60")]


@dataclass
class BucketStat:
    bucket: str
    days: int
    avg_return: float | None
    hit_rate: float | None  # share of days with a positive forward return


@dataclass
class BacktestResult:
    horizon: int
    days: int
    base_avg_return: float
    base_hit_rate: float
    buckets: list[BucketStat]
    edge: float | None  # avg return of high bucket minus base rate
    verdict: str

    def to_dict(self):
        return asdict(self)


def run(df: pd.DataFrame, horizon: int = 20, step: int = 2) -> BacktestResult | None:
    """df must contain indicator columns (indicators.add_all). Needs ~1 year of data to be meaningful."""
    if len(df) < 120 + horizon:
        return None
    scores = score_series(df, step=step)
    fwd = df["close"].shift(-horizon) / df["close"] - 1
    data = pd.DataFrame({"score": scores, "fwd": fwd.reindex(scores.index)}).dropna()
    if len(data) < 30:
        return None
    base_avg = float(data["fwd"].mean())
    base_hit = float((data["fwd"] > 0).mean())
    stats = []
    for lo, hi, name in BUCKETS:
        b = data[(data["score"] >= lo) & (data["score"] < hi)]["fwd"]
        stats.append(BucketStat(name, int(len(b)), float(b.mean()) if len(b) else None, float((b > 0).mean()) if len(b) else None))
    high = stats[-1]
    edge = (high.avg_return - base_avg) if high.avg_return is not None and high.days >= 10 else None
    if edge is None:
        verdict = "Not enough high-score days in the history to judge the score for this symbol."
    elif edge > 0.005:
        verdict = f"Historically, high scores were followed by better-than-average {horizon}-day returns for this symbol."
    elif edge < -0.005:
        verdict = f"Historically, high scores were followed by worse-than-average {horizon}-day returns — treat the score with caution here."
    else:
        verdict = f"Historically, the score made little difference to {horizon}-day returns for this symbol."
    return BacktestResult(horizon, int(len(data)), base_avg, base_hit, stats, edge, verdict)
