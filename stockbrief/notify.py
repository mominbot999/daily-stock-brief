"""Send the brief to Telegram, Discord, Slack, email or any webhook. Secrets come from environment variables:

  TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
  DISCORD_WEBHOOK_URL
  SLACK_WEBHOOK_URL
  SMTP_HOST, SMTP_PORT (587), SMTP_USER, SMTP_PASSWORD, EMAIL_TO (comma separated), EMAIL_FROM (optional)
  WEBHOOK_URL  (receives the full brief as JSON)
  REPORT_URL   (optional link to the HTML dashboard, e.g. your GitHub Pages URL, added to messages)

A channel is used when its variables are set. Failures are logged and never stop the others.
"""
from __future__ import annotations

import html
import logging
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from .report import DISCLAIMER, pct, num

log = logging.getLogger(__name__)
ARROW = {"Strong uptrend": "🟢", "Constructive": "🟢", "Neutral": "⚪", "Weak": "🟠", "Downtrend": "🔴"}


def summary_lines(brief: dict, max_len: int = 220) -> list[str]:
    lines = []
    for r in brief["results"]:
        f = r["facts"]
        flag = f" ⚠️ {f['risk_flags'][0]}" if f["risk_flags"] else ""
        lines.append(f"{ARROW.get(f['label'], '•')} {f['symbol']} {num(f['close'])} ({pct(f['change_1d'])}) — "
                     f"{f['score']:.0f}/100 {f['label']}{flag}"[:max_len])
    for e in brief["errors"]:
        lines.append(f"⚠️ {e['symbol']}: no data")
    return lines


def plain_text(brief: dict) -> str:
    date = brief["results"][0]["facts"]["date"] if brief["results"] else ""
    body = [f"{brief['title']} · {date}", "", *summary_lines(brief)]
    if os.environ.get("REPORT_URL"):
        body += ["", f"Full report: {os.environ['REPORT_URL']}"]
    body += ["", DISCLAIMER]
    return "\n".join(body)


def chunks(text: str, limit: int):
    buf = ""
    for line in text.split("\n"):
        if len(buf) + len(line) + 1 > limit and buf:
            yield buf
            buf = ""
        buf += line + "\n"
    if buf.strip():
        yield buf


def _post(url, **kw):
    import requests
    r = requests.post(url, timeout=20, **kw)
    if r.status_code >= 400:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
    return r


def telegram(text: str):
    token, chat = os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"]
    for part in chunks(html.escape(text), 3900):
        _post(f"https://api.telegram.org/bot{token}/sendMessage",
              json={"chat_id": chat, "text": part, "parse_mode": "HTML", "disable_web_page_preview": True})


def discord(text: str):
    for part in chunks(text, 1900):
        _post(os.environ["DISCORD_WEBHOOK_URL"], json={"content": part})


def slack(text: str):
    _post(os.environ["SLACK_WEBHOOK_URL"], json={"text": text})


def email(subject: str, text: str, html_body: str):
    host = os.environ["SMTP_HOST"]
    port = int(os.environ.get("SMTP_PORT", "587"))
    user, pwd = os.environ.get("SMTP_USER", ""), os.environ.get("SMTP_PASSWORD", "")
    to = [x.strip() for x in os.environ["EMAIL_TO"].split(",") if x.strip()]
    msg = MIMEMultipart("alternative")
    msg["Subject"], msg["From"], msg["To"] = subject, os.environ.get("EMAIL_FROM", user), ", ".join(to)
    msg.attach(MIMEText(text, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))
    with (smtplib.SMTP_SSL(host, port, timeout=30) if port == 465 else smtplib.SMTP(host, port, timeout=30)) as s:
        if port != 465:
            s.starttls()
        if user:
            s.login(user, pwd)
        s.sendmail(msg["From"], to, msg.as_string())


def webhook(brief: dict):
    _post(os.environ["WEBHOOK_URL"], json=brief)


def send_all(brief: dict, html_page: str, dry_run: bool = False) -> dict:
    text = plain_text(brief)
    date = brief["results"][0]["facts"]["date"] if brief["results"] else ""
    channels = {
        "telegram": (("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"), lambda: telegram(text)),
        "discord": (("DISCORD_WEBHOOK_URL",), lambda: discord(text)),
        "slack": (("SLACK_WEBHOOK_URL",), lambda: slack(text)),
        "email": (("SMTP_HOST", "EMAIL_TO"), lambda: email(f"{brief['title']} · {date}", text, html_page)),
        "webhook": (("WEBHOOK_URL",), lambda: webhook(brief)),
    }
    status = {}
    for name, (needs, fn) in channels.items():
        if not all(os.environ.get(k) for k in needs):
            continue
        if dry_run:
            status[name] = "dry-run"
            continue
        try:
            fn()
            status[name] = "sent"
        except Exception as e:  # noqa: BLE001
            log.error("%s failed: %s", name, e)
            status[name] = f"failed: {e}"
    return status
