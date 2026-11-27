"""Hallucination guard: every number in an AI-written text must exist in the facts it was given.

A number passes if some fact rounds to it at the precision it is written with, allowing percent/fraction
conversion (0.034 in the facts allows "3.4%" or "3%", but not "8%"; 187.43 allows "187" or "$187.4"). Common indicator periods (20-day, 52-week…)
and calendar years are always allowed.
"""
from __future__ import annotations

import math
import re

NUM = re.compile(r"(?<![\w.])[-+−]?\$?\d{1,3}(?:,\d{3})+(?:\.\d+)?%?|(?<![\w.])[-+−]?\$?\d+(?:\.\d+)?%?")
ALWAYS_OK = {0, 1, 2, 3, 4, 5, 9, 10, 12, 14, 20, 26, 50, 52, 60, 100, 200}  # indicator periods, "/100"


def _numbers_in(obj, out):
    if isinstance(obj, bool) or obj is None:
        return out
    if isinstance(obj, (int, float)):
        if math.isfinite(obj):
            out.append(float(obj))
    elif isinstance(obj, str):
        for m in NUM.findall(obj):
            v = _parse(m)
            if v is not None:
                out.append(v)
    elif isinstance(obj, dict):
        for v in obj.values():
            _numbers_in(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _numbers_in(v, out)
    return out


def _parse(tok: str):
    t = tok.replace("−", "-").replace("$", "").replace(",", "")
    pct = t.endswith("%")
    t = t.rstrip("%")
    try:
        v = float(t)
    except ValueError:
        return None
    return v / 100 if pct else v


def _decimals(tok: str) -> int:
    t = tok.rstrip("%")
    return len(t.split(".")[1]) if "." in t else 0


def _matches(val: float, decimals: int, is_pct: bool, allowed: list[float]) -> bool:
    """`val` is the number as written (percent units if is_pct). A fact matches if it rounds to it."""
    tol = 0.75 * 10 ** -decimals + 1e-9
    for a in allowed:
        cand = a * 100 if is_pct else a  # facts store percentages as fractions (0.034 = 3.4 %)
        if abs(abs(val) - abs(cand)) <= tol:
            return True
    return False


def check(text: str, facts) -> list[str]:
    """Return the list of number tokens in `text` that can't be traced to `facts` (empty = grounded)."""
    allowed = _numbers_in(facts, [])
    bad = []
    for tok in NUM.findall(text):
        raw = tok.replace("−", "-").replace("$", "").replace(",", "").rstrip("%")
        try:
            plain = abs(float(raw))
        except ValueError:
            continue
        money = "$" in tok
        if not tok.endswith("%") and not money and (plain in ALWAYS_OK or (1900 <= plain <= 2100 and plain.is_integer())):
            continue
        is_pct = tok.endswith("%")
        if not _matches(plain, _decimals(raw), is_pct, allowed):
            bad.append(tok)
    return bad
