"""Render the brief as Markdown, a self-contained HTML dashboard (inline SVG charts, light/dark), and JSON."""
from __future__ import annotations

import html
import json
from pathlib import Path

DISCLAIMER = ("For research and education only — not investment advice. Scores describe past price and volume "
              "behaviour; they are not predictions. Do your own research and consider a licensed adviser.")
LABEL_COLORS = {"Strong uptrend": "#1a9e5c", "Constructive": "#5fb36b", "Neutral": "#9aa0a6", "Weak": "#e08a3c", "Downtrend": "#d64545"}


def pct(x, d=1):
    return "—" if x is None else f"{x:+.{d}%}"


def num(x, d=2):
    return "—" if x is None else f"{x:,.{d}f}"


# ------------------------------------------------------------------ Markdown

def markdown(brief: dict) -> str:
    out = [f"# {brief['title']} — {brief['results'][0]['facts']['date'] if brief['results'] else ''}", "",
           f"_Generated {brief['generated_at']}. {DISCLAIMER}_", "",
           "| Symbol | Close | 1D | 20D | Score | Condition |", "|---|---:|---:|---:|---:|---|"]
    for r in brief["results"]:
        f = r["facts"]
        out.append(f"| **{f['symbol']}** {html.escape(f['name']) if f['name'] != f['symbol'] else ''} | {num(f['close'])} | "
                   f"{pct(f['change_1d'])} | {pct(f['change_20d'])} | {f['score']:.0f} | {f['label']} |")
    for e in brief["errors"]:
        out.append(f"| **{e['symbol']}** | — | — | — | — | ⚠️ {e['error'][:60]} |")
    for r in brief["results"]:
        f, lv = r["facts"], r["levels"]
        out += ["", f"## {f['symbol']} · {f['name']}", "",
                f"**{f['score']:.0f}/100 · {f['label']}** · close {num(f['close'])} ({pct(f['change_1d'])}) · {f['date']}", "",
                r["narrative"], f"<sub>Summary: {r['narrative_source']}</sub>", ""]
        if f["risk_flags"]:
            out += ["**Risk flags**", *[f"- ⚠️ {x}" for x in f["risk_flags"]], ""]
        out += ["**Score breakdown**", "", "| Component | Points | Why |", "|---|---:|---|"]
        for name, c in f["components"].items():
            out.append(f"| {name} | {c['points']:.0f}/{c['max']:.0f} | {'; '.join(c['reasons'])} |")
        out += ["", f"**Levels** — support: {', '.join(num(l['price']) for l in lv['support']) or '—'} · "
                f"resistance: {', '.join(num(l['price']) for l in lv['resistance']) or '—'} · ATR {lv['atr_pct']:.1%} of price", ""]
        bt = r["backtest"]
        if bt:
            out += [f"**Backtest ({bt['horizon']}-day forward returns, {bt['days']} days)** — {bt['verdict']}", "",
                    "| Score bucket | Days | Avg return | Positive |", "|---|---:|---:|---:|",
                    f"| all days | {bt['days']} | {pct(bt['base_avg_return'])} | {bt['base_hit_rate']:.0%} |"]
            for b in bt["buckets"]:
                out.append(f"| {b['bucket']} | {b['days']} | {pct(b['avg_return'])} | {'—' if b['hit_rate'] is None else f'{b['hit_rate']:.0%}'} |")
            out.append("")
        if r["news"]:
            out += ["**Headlines**", *[f"- [{h['title']}]({h['link']}) — {h['source']} {h['published']}" for h in r["news"]], ""]
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ HTML

def _svg_chart(ch: dict, w=640, h=250) -> str:
    """Price (+20/50-day averages) on top, volume bars below, labels in their own strip."""
    closes = [v for v in ch["close"] if v is not None]
    if len(closes) < 2:
        return ""
    vals = closes + [v for v in ch["sma20"] + ch["sma50"] if v is not None]
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.06 or 1
    lo, hi = lo - pad, hi + pad
    n = len(ch["close"])
    top, ph = 20, h * 0.62          # price panel
    vtop, vh = top + ph + 6, h * 0.16  # volume panel

    def x(i):
        return i * (w - 1) / (n - 1)

    def xy(i, v):
        return f"{x(i):.1f},{top + ph - (v - lo) / (hi - lo) * ph:.1f}"

    def line(series, cls):
        pts = " ".join(xy(i, v) for i, v in enumerate(series) if v is not None)
        return f'<polyline class="{cls}" points="{pts}"/>' if pts else ""

    vmax = max((v for v in ch["volume"] if v), default=1)
    bars = "".join(f'<rect class="vol" x="{x(i) - 1.2:.1f}" y="{vtop + vh - v / vmax * vh:.1f}" width="2.4" height="{v / vmax * vh:.1f}"/>'
                   for i, v in enumerate(ch["volume"]) if v)
    area = f"0,{top + ph} " + " ".join(xy(i, v) for i, v in enumerate(ch["close"]) if v is not None) + f" {w - 1},{top + ph}"
    fy = h - 4
    return (f'<svg viewBox="0 0 {w} {h}" class="chart" role="img" aria-label="Price chart">'
            f'<polygon class="area" points="{area}"/>{bars}{line(ch["sma50"], "s50")}{line(ch["sma20"], "s20")}{line(ch["close"], "px")}'
            f'<text x="2" y="14" class="ax">high {num(hi - pad)}</text><text x="{w - 2}" y="14" text-anchor="end" class="ax">low {num(lo + pad)}</text>'
            f'<text x="2" y="{fy}" class="ax">{ch["dates"][0]}</text><text x="{w - 2}" y="{fy}" text-anchor="end" class="ax">{ch["dates"][-1]}</text></svg>')


def _card(r: dict) -> str:
    f, lv, a = r["facts"], r["levels"], r["assessment"]
    e = html.escape
    color = LABEL_COLORS.get(f["label"], "#9aa0a6")
    comps = "".join(
        f'<tr><td>{e(c["name"])}</td><td><div class="bar"><span style="width:{max(0, c["points"]) / c["max_points"] * 100:.0f}%"></span></div></td>'
        f'<td class="r">{c["points"]:.0f}/{c["max_points"]:.0f}</td><td class="why">{e("; ".join(c["reasons"]))}</td></tr>'
        for c in a["components"])
    flags = "".join(f"<li>{e(x)}</li>" for x in f["risk_flags"])
    sup = ", ".join(num(l["price"]) for l in lv["support"]) or "—"
    res = ", ".join(num(l["price"]) for l in lv["resistance"]) or "—"
    bt = r["backtest"]
    bt_html = ""
    if bt:
        rows = f'<tr><td>all days</td><td class="r">{bt["days"]}</td><td class="r">{pct(bt["base_avg_return"])}</td><td class="r">{bt["base_hit_rate"]:.0%}</td></tr>'
        rows += "".join(f'<tr><td>{e(b["bucket"])}</td><td class="r">{b["days"]}</td><td class="r">{pct(b["avg_return"])}</td>'
                        f'<td class="r">{"—" if b["hit_rate"] is None else f"{b["hit_rate"]:.0%}"}</td></tr>' for b in bt["buckets"])
        bt_html = (f'<details><summary>Backtest: does the score help for {e(f["symbol"])}?</summary><p class="muted">{e(bt["verdict"])}</p>'
                   f'<table class="t"><tr><th>Score bucket</th><th class="r">Days</th><th class="r">Avg {bt["horizon"]}-day return</th><th class="r">Positive</th></tr>{rows}</table></details>')
    news = "".join(f'<li><a href="{e(h["link"])}" rel="noopener" target="_blank">{e(h["title"])}</a> <span class="muted">{e(h["source"])} {e(h["published"])}</span></li>' for h in r["news"])
    badge = "AI · verified" if r["narrative_source"] == "ai-verified" else "rule-based"
    chg = f["change_1d"] or 0
    return f'''<article class="card">
  <header><div><h2>{e(f["symbol"])}</h2><div class="muted">{e(f["name"]) if f["name"] != f["symbol"] else ""}</div></div>
  <div class="px"><div class="price">{num(f["close"])}</div><div class="{"up" if chg >= 0 else "down"}">{pct(f["change_1d"])} today · {pct(f["change_20d"])} 20d</div></div></header>
  <div class="score"><div class="gauge"><span style="width:{f["score"]}%;background:{color}"></span></div><b style="color:{color}">{f["score"]:.0f}</b><span class="lbl" style="border-color:{color};color:{color}">{e(f["label"])}</span></div>
  {_svg_chart(r["chart"])}
  <div class="legend"><i class="k px"></i>close <i class="k s20"></i>20-day <i class="k s50"></i>50-day</div>
  <p class="story">{e(r["narrative"])} <span class="badge" title="{e(r["narrative_source"])}">{badge}</span></p>
  {f'<ul class="flags">{flags}</ul>' if flags else ""}
  <div class="kv"><div><span>Support</span>{sup}</div><div><span>Resistance</span>{res}</div><div><span>RSI</span>{num(f["rsi14"], 0)}</div><div><span>Volatility</span>{"—" if f["volatility_annual"] is None else f'{f["volatility_annual"]:.0%}'}</div></div>
  <details><summary>Score breakdown</summary><table class="t comps">{comps}</table></details>
  {bt_html}
  {f'<details open><summary>Headlines</summary><ul class="news">{news}</ul></details>' if news else ""}
</article>'''


CSS = """
:root{--bg:#f6f5f2;--card:#fff;--fg:#1d1f23;--muted:#6b7078;--line:#e6e4df;--up:#1a9e5c;--down:#d64545;--px:#2463eb;--s20:#e08a3c;--s50:#8b5cf6}
@media (prefers-color-scheme:dark){:root{--bg:#111316;--card:#1a1d21;--fg:#eceef1;--muted:#9aa0a8;--line:#2a2e34;--px:#6ea8ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 Inter,system-ui,-apple-system,Segoe UI,sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:28px 18px 60px}h1{font-size:28px;margin:0 0 4px}.muted{color:var(--muted)}
.disc{font-size:13px;color:var(--muted);border-left:3px solid var(--line);padding-left:10px;margin:10px 0 22px}
.sum{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:22px}.chip{background:var(--card);border:1px solid var(--line);border-radius:999px;padding:6px 14px;font-size:14px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(360px,1fr));gap:18px}
.card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:18px}
.card header{display:flex;justify-content:space-between;align-items:flex-start}.card h2{margin:0;font-size:20px}
.price{font-size:22px;font-weight:700;text-align:right}.up{color:var(--up);font-size:13px}.down{color:var(--down);font-size:13px}
.score{display:flex;align-items:center;gap:10px;margin:12px 0}.gauge{flex:1;height:8px;background:var(--line);border-radius:9px;overflow:hidden}.gauge span{display:block;height:100%}
.lbl{font-size:12px;border:1px solid;border-radius:999px;padding:1px 9px;white-space:nowrap}
.chart{width:100%;height:auto;display:block}.chart .px{fill:none;stroke:var(--px);stroke-width:2}.chart .s20{fill:none;stroke:var(--s20);stroke-width:1.3}
.chart .s50{fill:none;stroke:var(--s50);stroke-width:1.3}.chart .area{fill:var(--px);opacity:.07}.chart .vol{fill:var(--muted);opacity:.35}.chart .ax{font-size:17px;fill:var(--muted)}
.legend{font-size:12px;color:var(--muted);margin:2px 0 8px}.legend .k{display:inline-block;width:14px;height:3px;margin:0 4px 3px 10px;vertical-align:middle}
.legend .k.px{background:var(--px);margin-left:0}.legend .k.s20{background:var(--s20)}.legend .k.s50{background:var(--s50)}
.story{margin:8px 0}.badge{font-size:11px;color:var(--muted);border:1px solid var(--line);border-radius:6px;padding:0 6px;white-space:nowrap}
.flags{margin:6px 0;padding-left:20px;color:var(--down);font-size:14px}
.kv{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin:10px 0;font-size:14px}.kv span{display:block;font-size:11px;color:var(--muted);text-transform:uppercase;letter-spacing:.04em}
details{border-top:1px solid var(--line);padding:8px 0}summary{cursor:pointer;font-weight:600;font-size:14px}
.t{width:100%;border-collapse:collapse;font-size:13px;margin-top:6px}.t td,.t th{padding:4px 6px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}.r{text-align:right!important}
.comps .why{color:var(--muted)}.bar{width:70px;height:6px;background:var(--line);border-radius:9px;overflow:hidden;margin-top:6px}.bar span{display:block;height:100%;background:var(--px)}
.news{padding-left:18px;font-size:14px}.news a{color:var(--fg)}footer{margin-top:30px;font-size:13px;color:var(--muted)}
"""


def html_page(brief: dict) -> str:
    e = html.escape
    counts = {}
    for r in brief["results"]:
        counts[r["facts"]["label"]] = counts.get(r["facts"]["label"], 0) + 1
    chips = "".join(f'<span class="chip" style="border-color:{LABEL_COLORS[k]}">{e(k)}: <b>{counts[k]}</b></span>' for k in LABEL_COLORS if k in counts)
    errs = "".join(f'<span class="chip">⚠️ {e(x["symbol"])}: no data</span>' for x in brief["errors"])
    date = brief["results"][0]["facts"]["date"] if brief["results"] else ""
    cards = "".join(_card(r) for r in brief["results"])
    return f'''<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(brief["title"])} — {date}</title><style>{CSS}</style></head><body><div class="wrap">
<h1>{e(brief["title"])}</h1><div class="muted">Market date {date} · generated {e(brief["generated_at"])} · {len(brief["results"])} symbols</div>
<p class="disc">{e(DISCLAIMER)}</p><div class="sum">{chips}{errs}</div><div class="grid">{cards}</div>
<footer>Made with <a href="https://github.com/mominbot999/daily-stock-brief">daily-stock-brief</a>. Data: Yahoo Finance / Stooq / your CSVs; headlines: Google News.</footer>
</div></body></html>'''


def write_all(brief: dict, out_dir: str, site_dir: str | None = None) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    date = brief["results"][0]["facts"]["date"] if brief["results"] else "no-data"
    paths = {"markdown": out / f"{date}.md", "json": out / f"{date}.json", "html": out / f"{date}.html"}
    md, page = markdown(brief), html_page(brief)
    paths["markdown"].write_text(md, encoding="utf-8")
    paths["json"].write_text(json.dumps(brief, indent=1, default=str, ensure_ascii=False), encoding="utf-8")
    paths["html"].write_text(page, encoding="utf-8")
    (out / "latest.md").write_text(md, encoding="utf-8")
    if site_dir:
        site = Path(site_dir)
        site.mkdir(parents=True, exist_ok=True)
        (site / "index.html").write_text(page, encoding="utf-8")
        (site / f"{date}.html").write_text(page, encoding="utf-8")
        paths["site"] = site / "index.html"
    return {k: str(v) for k, v in paths.items()}
