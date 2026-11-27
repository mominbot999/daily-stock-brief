# daily-stock-brief

**A daily stock brief you can actually trust: transparent technical scores, AI summaries that are checked against the data, a backtest of the score for every symbol, and a clean dashboard — free to run on GitHub Actions.**

[![CI](https://github.com/mominbot999/daily-stock-brief/actions/workflows/ci.yml/badge.svg)](https://github.com/mominbot999/daily-stock-brief/actions/workflows/ci.yml)
![python](https://img.shields.io/badge/python-3.10%2B-blue) ![license](https://img.shields.io/badge/license-MIT-blue)

![Dashboard](docs/dashboard.png)
<sub>Screenshot from `python -m stockbrief demo` (synthetic data).</sub>

> ⚠️ **For research and education only — not investment advice.** Scores describe past price and volume behaviour; they are not predictions.

## Why another stock-analysis bot?

Most AI stock bots ask a language model to "analyse" a ticker and send you whatever comes back — including numbers the model made up and confident buy/sell calls with no track record. This project is built the other way round:

| | Typical AI stock bot | daily-stock-brief |
|---|---|---|
| Where the numbers come from | The model's text | **Computed in code** (pandas), shown with every report |
| AI hallucinated a price or % ? | Ends up in your report | **Rejected** — every number in the AI summary is verified against the computed facts; one retry with feedback, then a rule-based summary |
| Why is the score 72? | Black box | **Every point explained**: trend, momentum, range position, volume, risk — each with plain-English reasons |
| Does the signal even work? | Unknown | **Backtested per symbol, look-ahead-free**: forward returns by score bucket vs the base rate, with an honest verdict |
| Needs API keys? | Usually | **No** — free data + rule-based summaries out of the box; AI is optional |
| Output | Chat message | Telegram / Discord / Slack / email / webhook **plus** Markdown, JSON and a self-contained **HTML dashboard** (light/dark, SVG charts) you can publish on GitHub Pages |

## Features

- **Any market Yahoo Finance covers** — US, Hong Kong (`0700.HK`), India (`RELIANCE.NS`), Japan (`7203.T`), UK, Europe, Korea, ETFs… with **Stooq** as automatic fallback and **CSV** input for anything else (e.g. Dhaka Stock Exchange data you export yourself).
- **Indicators:** SMA 20/50/200, EMA, RSI (Wilder), MACD, Bollinger %B, ATR, annualised volatility, 52-week range, volume vs 20-day average.
- **Score 0–100** in five transparent components → *Strong uptrend · Constructive · Neutral · Weak · Downtrend*, plus risk flags (overbought/oversold, heavy selling volume, extended above average, very high volatility, near 52-week low).
- **Chart levels:** nearest support/resistance from clustered swing points, ATR as % of price.
- **Backtest** of the score for each symbol (20-day forward returns by default).
- **Headlines** from Google News RSS (no key).
- **Optional AI summary** via any OpenAI-compatible API (OpenAI, DeepSeek, Groq, OpenRouter, local **Ollama**/LM Studio), **Anthropic Claude** or **Google Gemini** — grounded and verified.
- **Skips holidays automatically**: if the newest data is stale, no brief is sent.
- **One bad ticker never breaks the run** — it's listed as an error and the rest continue.

## Quick start (local)

```bash
git clone https://github.com/mominbot999/daily-stock-brief && cd daily-stock-brief
pip install -r requirements.txt
python -m stockbrief demo                         # offline demo → site/demo/index.html
cp config.example.yaml config.yaml                # edit your watchlist
python -m stockbrief run --dry-run                # real data, no notifications
python -m stockbrief backtest AAPL --horizon 20   # how informative is the score for AAPL?
python -m stockbrief check                        # which LLM / channels are configured
```

Open `site/index.html` in a browser for the dashboard; `reports/` has Markdown + JSON per day.

## Run it free every day on GitHub Actions

1. **Fork** this repo (or use it as a template).
2. Edit `config.yaml` (copy from `config.example.yaml`) — or set a `STOCK_LIST` secret like `AAPL,MSFT,0700.HK`.
3. Add **secrets** for the channels you want (Settings → Secrets and variables → Actions): `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID`, `DISCORD_WEBHOOK_URL`, `SLACK_WEBHOOK_URL`, `SMTP_HOST`/`SMTP_USER`/`SMTP_PASSWORD`/`EMAIL_TO`, `WEBHOOK_URL`.
4. Optional AI: variables `LLM_PROVIDER` (`openai` / `anthropic` / `gemini`), `LLM_MODEL`, optional `LLM_BASE_URL`, and secret `LLM_API_KEY`.
5. Optional dashboard hosting: enable **Pages** (Settings → Pages → Source: GitHub Actions) and set variable `PUBLISH_PAGES=true`; set `REPORT_URL` to the Pages URL to link it from messages.
6. Actions → **Daily brief** → *Run workflow* to test. It then runs every weekday after the US close (edit the cron in `.github/workflows/daily.yml` for your market) and commits each day's report to `reports/`.

### Docker

```bash
docker build -t daily-stock-brief .
docker run --rm --env-file .env -v $PWD/config.yaml:/app/config.yaml -v $PWD/reports:/app/reports -v $PWD/site:/app/site daily-stock-brief
```

## How the score works

| Component | Max | What it looks at |
|---|---:|---|
| Trend | 30 | Price vs 20/50/200-day averages, 20 > 50 alignment, rising 50-day |
| Momentum | 25 | RSI zone (50–70 best; >70 flagged overbought), MACD vs signal, histogram improving |
| Range position | 15 | Where price sits in its 52-week range |
| Volume | 15 | Up days on above-average volume score higher; heavy-volume selling is flagged |
| Risk | 15 | Deductions for very high volatility or being far above/below the 20-day average |

The score is computed with data up to each day only (tests enforce no look-ahead), so the backtest measures what you would actually have seen.

## How the AI is kept honest

1. The code computes a JSON block of facts (prices, changes, indicators, score components, levels, backtest verdict, headline titles).
2. The model is told to use only those numbers, describe rather than predict, and never say buy/sell.
3. `grounding.check()` extracts every number from the answer and verifies it against the facts at the precision written (percent ↔ fraction aware; indicator periods like "50-day" allowed). Money amounts are never auto-allowed.
4. Any unverified number → one retry with feedback → otherwise the deterministic summary is used. The report shows whether a summary is **AI · verified** or **rule-based**.

## Project layout

```
stockbrief/
  data.py        providers: yfinance, stooq, csv, demo (+ fallback chain)
  indicators.py  SMA/EMA/RSI/MACD/Bollinger/ATR/volatility
  signals.py     transparent 0–100 score + risk flags
  levels.py      support/resistance from swing points
  backtest.py    look-ahead-free evaluation of the score
  news.py        Google News RSS headlines
  llm.py         OpenAI-compatible / Anthropic / Gemini, grounded narration
  grounding.py   number-level hallucination guard
  report.py      Markdown, JSON, HTML dashboard
  notify.py      Telegram, Discord, Slack, email, webhook
  pipeline.py    per-symbol analysis, run_all
  cli.py         run · backtest · check · demo
tests/           27 tests (indicators, no look-ahead, grounding, providers, end-to-end)
```

## Credits

Inspired by [ZhuLinsen/daily_stock_analysis](https://github.com/ZhuLinsen/daily_stock_analysis). This is an independent, English-first implementation focused on verifiability: computed facts, verified AI text and per-symbol backtests.

## License & disclaimer

MIT © Momin. This software is provided for research and education. It does not provide investment advice, and nothing it outputs is a recommendation to buy or sell any security. Market data can be delayed or wrong. You are responsible for your own decisions.
