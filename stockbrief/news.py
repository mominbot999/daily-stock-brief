"""Recent headlines from Google News RSS (free, no API key). Headlines are shown with links;
the AI summary may refer to them but numbers it uses must still come from the computed facts."""
from __future__ import annotations

import logging
import urllib.parse
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

log = logging.getLogger(__name__)


def google_news(query: str, max_items: int = 4, lang: str = "en-US", country: str = "US", timeout: int = 15):
    import requests
    q = urllib.parse.quote(f"{query} when:7d")
    url = f"https://news.google.com/rss/search?q={q}&hl={lang}&gl={country}&ceid={country}:{lang.split('-')[0]}"
    try:
        r = requests.get(url, timeout=timeout, headers={"User-Agent": "daily-stock-brief"})
        r.raise_for_status()
        root = ET.fromstring(r.content)
    except Exception as e:  # noqa: BLE001
        log.warning("news lookup failed for %s: %s", query, e)
        return []
    items = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        source = it.find("source")
        try:
            published = parsedate_to_datetime(it.findtext("pubDate")).strftime("%Y-%m-%d")
        except Exception:  # noqa: BLE001
            published = ""
        items.append({"title": title, "link": it.findtext("link") or "", "source": source.text if source is not None else "",
                      "published": published})
        if len(items) >= max_items:
            break
    return items
