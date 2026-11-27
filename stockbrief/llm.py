"""Optional AI narrative, grounded in computed facts.

The model gets a JSON block of facts (prices, indicators, score components, levels, backtest, headlines)
and must write a short summary using only those numbers. grounding.check() then verifies every number
in the answer against the facts. If the model invents a number, we retry once with feedback, and if it
still fails we fall back to the deterministic template — so the report never contains made-up figures.

Providers (set in config.yaml → llm.provider, key in env LLM_API_KEY):
  openai     — any OpenAI-compatible API: OpenAI, DeepSeek, Groq, OpenRouter, Together, local Ollama/LM Studio (llm.base_url)
  anthropic  — Anthropic Claude Messages API
  gemini     — Google Gemini generateContent API
"""
from __future__ import annotations

import json
import logging
import os

from . import grounding

log = logging.getLogger(__name__)

SYSTEM = """You are a careful equity research assistant writing a daily technical brief.
Rules:
- Use ONLY the facts in the JSON. Every number you write must appear in the facts (you may round it).
- Do not predict prices, give targets, or tell the reader to buy or sell. Describe the technical picture,
  what changed, the main risks, and what would change the picture (e.g. "a close below the 50-day average").
- Mention the backtest verdict in one short clause if it is present.
- If headlines are given, mention at most one relevant headline briefly, without inventing details.
- 3 to 5 sentences, plain English, no headings, no bullet points."""


def _post(url, headers, payload, timeout=60):
    import requests
    r = requests.post(url, headers=headers, json=payload, timeout=timeout)
    if r.status_code >= 400:
        raise RuntimeError(f"LLM HTTP {r.status_code}: {r.text[:300]}")
    return r.json()


def complete(cfg: dict, system: str, user: str) -> str:
    provider = (cfg.get("provider") or "none").lower()
    model = cfg.get("model") or os.environ.get("LLM_MODEL")
    key = os.environ.get("LLM_API_KEY") or cfg.get("api_key") or ""
    temperature = cfg.get("temperature", 0.2)
    if provider == "openai":
        base = (cfg.get("base_url") or os.environ.get("LLM_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
        data = _post(f"{base}/chat/completions", {"Authorization": f"Bearer {key}"} if key else {},
                     {"model": model, "temperature": temperature,
                      "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
        return data["choices"][0]["message"]["content"].strip()
    if provider == "anthropic":
        data = _post("https://api.anthropic.com/v1/messages",
                     {"x-api-key": key, "anthropic-version": "2023-06-01"},
                     {"model": model, "max_tokens": 600, "temperature": temperature, "system": system,
                      "messages": [{"role": "user", "content": user}]})
        return "".join(b.get("text", "") for b in data["content"]).strip()
    if provider == "gemini":
        data = _post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}", {},
                     {"systemInstruction": {"parts": [{"text": system}]},
                      "contents": [{"role": "user", "parts": [{"text": user}]}],
                      "generationConfig": {"temperature": temperature}})
        return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"]).strip()
    raise ValueError(f"unknown LLM provider {provider!r}")


def narrate(cfg: dict, facts: dict, fallback: str) -> tuple[str, str]:
    """Return (text, source) where source is 'ai-verified', 'template' or 'template (AI rejected: …)'."""
    if not cfg or (cfg.get("provider") or "none").lower() == "none":
        return fallback, "template"
    user = "Facts (JSON):\n" + json.dumps(facts, default=str, ensure_ascii=False, indent=1)
    feedback = ""
    for attempt in range(2):
        try:
            text = complete(cfg, SYSTEM, user + feedback)
        except Exception as e:  # noqa: BLE001
            log.warning("LLM call failed: %s", e)
            return fallback, f"template (AI unavailable: {str(e)[:80]})"
        bad = grounding.check(text, facts)
        if not bad:
            return text, "ai-verified"
        log.warning("LLM used unverified numbers %s (attempt %d)", bad, attempt + 1)
        feedback = (f"\n\nYour previous answer used numbers that are not in the facts: {', '.join(bad)}. "
                    "Rewrite it using only numbers from the facts.")
    return fallback, "template (AI rejected: unverified numbers)"
