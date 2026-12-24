"""Store articles as Markdown files with a JSON front-matter header."""
from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

from .config import CONTENT_DIR


def slugify(text: str, max_len: int = 70) -> str:
    s = re.sub(r"[^\w\s-]", "", text.lower()).strip()
    s = re.sub(r"[\s_-]+", "-", s)
    return s[:max_len].strip("-") or "post"


@dataclass
class Post:
    slug: str
    meta: dict
    body_md: str
    path: Path

    @property
    def date(self) -> dt.datetime:
        return dt.datetime.fromisoformat(self.meta["date"])


def save_article(article, now: dt.datetime | None = None) -> Post:
    now = now or dt.datetime.now(dt.timezone.utc)
    slug = f"{now:%Y-%m-%d}-{slugify(article.title, 60)}"
    meta = {
        "title": article.title,
        "description": article.description,
        "tags": article.tags,
        "date": now.isoformat(timespec="seconds"),
        "topic": article.topic,
        "geo": article.geo,
        "sources": article.sources,
        "threads_post": article.threads_post,
        "threads_tag": article.threads_tag,
        "model": article.model,
    }
    CONTENT_DIR.mkdir(parents=True, exist_ok=True)
    path = CONTENT_DIR / f"{slug}.md"
    path.write_text("```json\n" + json.dumps(meta, indent=2, ensure_ascii=False) + "\n```\n\n" + article.body_md.strip() + "\n", encoding="utf-8")
    return Post(slug, meta, article.body_md, path)


def update_meta(post: Post, **changes) -> None:
    """Change an article's front matter and rewrite its file."""
    post.meta.update(changes)
    post.path.write_text("```json\n" + json.dumps(post.meta, indent=2, ensure_ascii=False) + "\n```\n\n" + post.body_md + "\n", encoding="utf-8")


def _is_text(value, limit: int) -> bool:
    return isinstance(value, str) and 0 < len(value.strip()) <= limit


def read_draft(path: str | Path, cfg: dict) -> tuple[SimpleNamespace, list[str]]:
    """Read a finished article (format in WRITING.md). Returns it with a list of problems to fix."""
    m = re.match(r"^```json\n(.*?)\n```\n(.*)$", Path(path).read_text(encoding="utf-8"), re.S)
    if not m:
        return SimpleNamespace(), ["The file must start with a ```json block"]
    meta, body = json.loads(m.group(1)), m.group(2).strip()
    social = meta.get("social")
    problems = []
    for name, limit in {"title": 70, "description": 170, "topic": 100, "threads_post": 450, "threads_tag": 50}.items():
        if not _is_text(meta.get(name), limit):
            problems.append(f"{name} must be text of 1 to {limit} characters")
    sources = meta.get("sources") or []
    if len({s.get("url") for s in sources}) < 2 or not all(re.match(r"https?://", s.get("url", "")) and s.get("title") for s in sources):
        problems.append("sources needs at least 2 different entries, each with a title and url")
    if not any(s.get("url") and s["url"] in body for s in sources):
        problems.append("The article must link to at least one of its sources")
    words, minimum = len(body.split()), cfg["writer"].get("min_words", 600)
    if words < minimum:
        problems.append(f"The article has {words} words, the minimum is {minimum}")
    if not isinstance(social, dict):
        problems.append("social is missing (use {} when no platform fits)")
    else:
        pin, quora = social.get("pinterest"), social.get("quora")
        if "linkedin" in social and not _is_text(social["linkedin"], 2800):
            problems.append("social.linkedin must be text of 1 to 2800 characters")
        if pin is not None and not (_is_text(pin.get("title"), 100) and _is_text(pin.get("description"), 500)):
            problems.append("social.pinterest needs a title (max 100) and description (max 500)")
        if quora is not None and not (_is_text(quora.get("answer"), 5000) and quora.get("searches")):
            problems.append("social.quora needs an answer and searches")
    return SimpleNamespace(**{"tags": [], "geo": "US", "model": "", **meta, "body_md": body}), problems


def load_posts(directory: Path = CONTENT_DIR) -> list[Post]:
    posts = []
    for p in sorted(directory.glob("*.md")):
        raw = p.read_text(encoding="utf-8")
        m = re.match(r"^```json\n(.*?)\n```\n", raw, re.S)
        if not m:
            continue
        posts.append(Post(p.stem, json.loads(m.group(1)), raw[m.end():].strip(), p))
    return sorted(posts, key=lambda x: x.date, reverse=True)
