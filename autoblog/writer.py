"""Turn a trend into an original, sourced article using the Claude API."""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field

import anthropic

from .trends import Trend

SYSTEM_PROMPT = """You are a careful news explainer writing for a general-audience blog.
Each article explains ONE trending search topic: what it is, why people are searching for it today,
the key facts, useful background, and what to watch next.

Rules:
- Be accurate. Only state facts supported by the provided news items or by your web search results.
  If something is unconfirmed, say so plainly. Never invent quotes, numbers, dates or people.
- Write original prose in your own words. Do not copy sentences from sources.
- Cite sources inline as Markdown links, e.g. "according to [Reuters](https://...)".
- Be genuinely useful: add context, explain jargon, and include a short "Key takeaways" list
  and a short FAQ (3 questions) a reader would actually ask.
- Neutral, respectful tone. No clickbait, no sensationalism. For tragedies, deaths or crimes,
  be sober and factual and never speculate about victims.
- If the topic is adult/sexual content, targets a private individual, or you cannot find enough
  reliable information to write something accurate, reply with exactly: SKIP: <reason>
"""

FORMAT_INSTRUCTIONS = """Return your answer in exactly this format and nothing else:

TITLE: <clear, specific headline, max 70 characters, no clickbait>
DESCRIPTION: <meta description, 140-160 characters>
TAGS: <3-5 comma-separated tags>
THREADS_POST: <a Threads post of max 400 characters that gives one genuinely interesting fact or
angle about the topic and ends with a question or a reason to read more. No links, no hashtags,
at most one emoji.>
THREADS_TAG: <one topic tag for Threads, a single word or short phrase without #>
---
<the article body in Markdown, at least {min_words} words. Start with a 2-3 sentence summary
paragraph (no heading). Use ## headings. Do not repeat the title as a heading.>
"""


@dataclass
class Article:
    title: str
    description: str
    tags: list[str]
    body_md: str
    threads_post: str
    threads_tag: str
    topic: str
    geo: str
    sources: list[dict] = field(default_factory=list)
    model: str = ""


class SkipTopic(Exception):
    pass


def _build_user_prompt(trend: Trend, cfg: dict) -> str:
    today = dt.date.today().strftime("%B %d, %Y")
    news_lines = "\n".join(
        f"- {n.title} ({n.source}): {n.url}" + (f"\n  Snippet: {n.snippet}" if n.snippet else "")
        for n in trend.news
    )
    research = (
        "Use web search to read up on the topic before writing (a few searches are enough), "
        "and prefer reputable, recent sources."
        if cfg["writer"].get("web_search")
        else "Base the article on these news items and well-established background knowledge only."
    )
    return (
        f"Today is {today}. The search term \"{trend.query}\" is trending on Google in {trend.geo} "
        f"(about {trend.traffic:,}+ searches).\n\n"
        f"News coverage Google linked to this trend:\n{news_lines}\n\n"
        f"{research}\n\n"
        + FORMAT_INSTRUCTIONS.format(min_words=cfg["writer"].get("min_words", 600))
    )


def parse_response(text: str) -> dict:
    text = text.strip()
    if text.startswith("SKIP") or "\nSKIP:" in text[:200]:
        raise SkipTopic(text[:300])
    head, sep, body = text.partition("\n---")
    if not sep:
        raise ValueError("Model output is missing the '---' separator")
    fields: dict[str, str] = {}
    current = None
    for line in head.splitlines():
        m = re.match(r"^(TITLE|DESCRIPTION|TAGS|THREADS_POST|THREADS_TAG):\s*(.*)$", line.strip())
        if m:
            current = m.group(1)
            fields[current] = m.group(2).strip()
        elif current and line.strip():
            fields[current] += " " + line.strip()
    for required in ("TITLE", "DESCRIPTION", "THREADS_POST"):
        if not fields.get(required):
            raise ValueError(f"Model output is missing {required}")
    body = body.lstrip("-").strip()
    return {
        "title": fields["TITLE"].strip('"'),
        "description": fields["DESCRIPTION"],
        "tags": [t.strip() for t in fields.get("TAGS", "").split(",") if t.strip()][:5],
        "threads_post": fields["THREADS_POST"][:450],
        "threads_tag": fields.get("THREADS_TAG", "").lstrip("#").strip()[:50],
        "body_md": body,
    }


def _collect(response, texts: list[str], cited: dict[str, str]) -> None:
    for block in response.content:
        if block.type != "text":
            continue
        texts.append(block.text)
        for c in getattr(block, "citations", None) or []:
            url = getattr(c, "url", None)
            if url:
                cited.setdefault(url, getattr(c, "title", None) or url)


def write_article(trend: Trend, cfg: dict, client: anthropic.Anthropic | None = None) -> Article:
    client = client or anthropic.Anthropic()
    wcfg = cfg["writer"]
    tools = []
    if wcfg.get("web_search"):
        tools.append({"type": "web_search_20260209", "name": "web_search", "max_uses": wcfg.get("max_searches", 4)})

    messages: list = [{"role": "user", "content": _build_user_prompt(trend, cfg)}]
    texts: list[str] = []
    cited: dict[str, str] = {}

    # Web search can pause a long turn; continue it a few times if needed.
    for _ in range(4):
        with client.beta.messages.stream(
            model=wcfg.get("model", "claude-opus-5-5"),
            max_tokens=32000,
            system=SYSTEM_PROMPT,
            messages=messages,
            tools=tools,
            thinking={"type": "adaptive"},
            output_config={"effort": wcfg.get("effort", "medium")},
            # If the model declines on a safety false positive, the API retries on a fallback model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        ) as stream:
            response = stream.get_final_message()
        _collect(response, texts, cited)
        if response.stop_reason == "refusal":
            raise SkipTopic("model declined this topic")
        if response.stop_reason == "pause_turn":
            messages.append({"role": "assistant", "content": response.content})
            continue
        break

    # Text blocks before the final answer are research notes; the answer starts at TITLE:.
    full = "".join(texts)
    idx = full.rfind("TITLE:")
    if idx == -1 and "SKIP" in full:
        raise SkipTopic(full[full.find("SKIP"):][:300])
    parsed = parse_response(full[idx:] if idx != -1 else full)

    sources = [{"title": n.title, "url": n.url, "source": n.source} for n in trend.news]
    known = {s["url"] for s in sources}
    for url, title in cited.items():
        if url not in known:
            sources.append({"title": title, "url": url, "source": _domain(url)})
            known.add(url)

    return Article(topic=trend.query, geo=trend.geo, sources=sources, model=response.model, **parsed)


def _domain(url: str) -> str:
    m = re.match(r"https?://(?:www\.)?([^/]+)", url)
    return m.group(1) if m else url
