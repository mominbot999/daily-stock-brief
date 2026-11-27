# Contributing

Thanks for helping!

```bash
git clone https://github.com/<you>/daily-stock-brief && cd daily-stock-brief
pip install -r requirements.txt pytest
python -m pytest -q
python -m stockbrief demo
```

## Principles

1. **Numbers come from code, never from the model.** New facts go into `pipeline.facts_for()`; the AI may only describe them.
2. **No look-ahead.** Anything used by the score must only use data up to the scored day (`test_no_look_ahead`).
3. **Explain every point.** New score logic adds human-readable reasons to its component.
4. **No advice.** Describe the technical picture; never output buy/sell instructions or price targets.
5. **Tests for everything** — add or update tests in `tests/`.

## Good first contributions

- New data providers (e.g. a free API for a market Yahoo doesn't cover), new notification channels (WhatsApp Cloud API, Microsoft Teams, ntfy).
- New indicators with tests against known values.
- Dashboard improvements (sorting/filtering, sector grouping) — keep it a single self-contained HTML file.
