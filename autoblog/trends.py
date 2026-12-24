"""Fetch today's trending searches from the public Google Trends RSS feed."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime

import requests

FEED_URL = "https://trends.google.com/trending/rss?geo={geo}"
HT = "{https://trends.google.com/trending/rss}"


@dataclass
class NewsItem:
    title: str
    url: str
    source: str
    snippet: str = ""


@dataclass
class Trend:
    query: str
    geo: str
    traffic: int
    published: str
    news: list[NewsItem] = field(default_factory=list)


def _traffic_to_int(text: str | None) -> int:
    if not text:
        return 0
    digits = re.sub(r"[^\d]", "", text)
    mult = 1
    t = text.upper()
    if "K" in t:
        mult = 1_000
    elif "M" in t:
        mult = 1_000_000
    return int(digits or 0) * mult


def _text(el: ET.Element, tag: str) -> str:
    found = el.find(tag)
    return (found.text or "").strip() if found is not None and found.text else ""


def parse_feed(xml_text: str, geo: str) -> list[Trend]:
    root = ET.fromstring(xml_text)
    trends: list[Trend] = []
    for item in root.iter("item"):
        news = [
            NewsItem(
                title=_text(n, f"{HT}news_item_title"),
                url=_text(n, f"{HT}news_item_url"),
                source=_text(n, f"{HT}news_item_source"),
                snippet=_text(n, f"{HT}news_item_snippet"),
            )
            for n in item.findall(f"{HT}news_item")
        ]
        pub = _text(item, "pubDate")
        try:
            pub = parsedate_to_datetime(pub).isoformat() if pub else ""
        except (TypeError, ValueError):
            pass
        trends.append(
            Trend(
                query=_text(item, "title"),
                geo=geo,
                traffic=_traffic_to_int(_text(item, f"{HT}approx_traffic")),
                published=pub,
                news=[n for n in news if n.url and n.title],
            )
        )
    return trends


def fetch_trends(geo: str, timeout: int = 20) -> list[Trend]:
    resp = requests.get(
        FEED_URL.format(geo=geo),
        timeout=timeout,
        headers={"User-Agent": "Mozilla/5.0 (compatible; TrendPress/1.0)"},
    )
    resp.raise_for_status()
    return parse_feed(resp.text, geo)


def pick_trends(trends: list[Trend], cfg: dict, already_covered: set[str]) -> list[Trend]:
    """Highest-traffic trends with news coverage that we haven't covered recently."""
    tcfg = cfg["trends"]
    blocklist = [w.lower() for w in tcfg.get("blocklist", [])]
    seen: set[str] = set()
    picked: list[Trend] = []
    for t in sorted(trends, key=lambda t: t.traffic, reverse=True):
        key = normalize_topic(t.query)
        if not key or key in seen or key in already_covered:
            continue
        if any(b in key for b in blocklist):
            continue
        if len(t.news) < tcfg.get("min_news_items", 1):
            continue
        seen.add(key)
        picked.append(t)
    return picked


def normalize_topic(q: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", q.lower())).strip()
