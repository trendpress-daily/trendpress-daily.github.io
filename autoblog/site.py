"""Build the static website into _site/ (deployed to GitHub Pages)."""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
import shutil
from email.utils import format_datetime
from pathlib import Path

import markdown
from jinja2 import Environment, FileSystemLoader, select_autoescape

from .config import ROOT, SITE_DIR
from .images import make_card, make_pin
from .posts import Post, load_posts

ADS_DIR = ROOT / "ads"
MD_EXT = ["extra", "sane_lists", "smarty"]


def load_ads(cfg: dict) -> dict[str, str]:
    """Ad code for each slot: the GitHub secret if it is set, otherwise the file ads/<slot>.html."""
    ads = {}
    for slot, env_name in cfg.get("ads", {}).get("slots", {}).items():
        file = ADS_DIR / f"{slot}.html"
        ads[slot] = os.environ.get(env_name, "").strip() or (file.read_text(encoding="utf-8").strip() if file.exists() else "")
    return ads


def direct_link_url(ads: dict[str, str]) -> str:
    """The Adsterra direct link (Smartlink), or nothing if the secret is not a plain https address."""
    url = ads.get("direct_link", "")
    return url if re.fullmatch(r"https://[^\s\"'<>]+", url) else ""


def insert_in_article_ad(body_html: str, ad_html: str) -> str:
    if not ad_html:
        return body_html
    block = f'<div class="ad ad-in-article">{ad_html}</div>'
    # Put it just before the second section heading, or after the 3rd paragraph.
    heads = [m.start() for m in re.finditer(r"<h2", body_html)]
    if len(heads) >= 2:
        i = heads[1]
        return body_html[:i] + block + body_html[i:]
    paras = [m.end() for m in re.finditer(r"</p>", body_html)]
    if len(paras) >= 3:
        i = paras[2]
        return body_html[:i] + block + body_html[i:]
    return body_html + block


def reading_time(text: str) -> int:
    return max(1, round(len(text.split()) / 220))


def build_site(cfg: dict, out: Path = SITE_DIR) -> int:
    site = cfg["site"]
    base = site["base_url"]
    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(["html"]))
    ads = load_ads(cfg)
    ads["direct_link"] = direct_link_url(ads)
    year = dt.date.today().year
    common = {"site": site, "base": base, "ads": ads, "year": year}

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    shutil.copytree(ROOT / "static", out / "static")

    posts = load_posts()
    rendered: list[dict] = []
    for p in posts:
        body_html = markdown.markdown(p.body_md, extensions=MD_EXT)
        # Open outbound links in a new tab and mark them as not endorsed.
        body_html = re.sub(r'<a href="(https?://)', r'<a rel="noopener nofollow" target="_blank" href="\1', body_html)
        body_html = insert_in_article_ad(body_html, ads.get("in_article", ""))
        url = f"{base}/posts/{p.slug}/"
        card = out / "posts" / p.slug / "card.png"
        make_card(p.meta["title"], site["name"], f"Trending · {p.meta.get('geo', '')}", card)
        pin = (p.meta.get("social") or {}).get("pinterest")
        if pin:
            make_pin(pin["title"], site["name"], card.with_name("pin.png"))
        rendered.append({
            "slug": p.slug, "url": url, "meta": p.meta, "date": p.date,
            "date_human": p.date.strftime("%B %d, %Y"), "body_html": body_html,
            "image": f"{url}card.png", "minutes": reading_time(p.body_md), "pin": pin,
        })

    for i, r in enumerate(rendered):
        related = [x for x in rendered if x is not r][:4]
        ld = {
            "@context": "https://schema.org", "@type": "NewsArticle",
            "headline": r["meta"]["title"], "description": r["meta"]["description"],
            "datePublished": r["meta"]["date"], "dateModified": r["meta"]["date"],
            "image": [r["image"]], "mainEntityOfPage": r["url"],
            "author": {"@type": "Organization", "name": site["author"]},
            "publisher": {"@type": "Organization", "name": site["name"]},
        }
        page = env.get_template("post.html").render(
            **common, post=r, related=related, page_title=r["meta"]["title"],
            description=r["meta"]["description"], canonical=r["url"], og_image=r["image"],
            og_type="article", json_ld=json.dumps(ld, ensure_ascii=False),
        )
        (out / "posts" / r["slug"]).mkdir(parents=True, exist_ok=True)
        (out / "posts" / r["slug"] / "index.html").write_text(page, encoding="utf-8")

    (out / "index.html").write_text(env.get_template("index.html").render(
        **common, posts=rendered[:30], page_title=site["name"], description=site["tagline"],
        canonical=f"{base}/", og_type="website", og_image=None, show_archive=len(rendered) > 30,
    ), encoding="utf-8")
    (out / "archive").mkdir(exist_ok=True)
    (out / "archive" / "index.html").write_text(env.get_template("index.html").render(
        **common, posts=rendered, page_title=f"All articles · {site['name']}", description=site["tagline"],
        canonical=f"{base}/archive/", og_type="website", og_image=None, heading="All articles",
    ), encoding="utf-8")

    pages = []
    for md_file in sorted((ROOT / "pages").glob("*.md")):
        text = md_file.read_text(encoding="utf-8")
        for k, v in {"{{site_name}}": site["name"], "{{contact_url}}": site["contact_url"], "{{base_url}}": base}.items():
            text = text.replace(k, v)
        title = text.splitlines()[0].lstrip("# ").strip()
        body = markdown.markdown("\n".join(text.splitlines()[1:]), extensions=MD_EXT)
        d = out / md_file.stem
        d.mkdir(exist_ok=True)
        (d / "index.html").write_text(env.get_template("page.html").render(
            **common, title=title, body_html=body, page_title=f"{title} · {site['name']}",
            description=f"{title} - {site['name']}", canonical=f"{base}/{md_file.stem}/", og_type="website", og_image=None,
        ), encoding="utf-8")
        pages.append(md_file.stem)

    (out / "404.html").write_text(env.get_template("page.html").render(
        **common, title="Page not found", body_html=f'<p>That page does not exist. <a href="{base}/">Go to the homepage</a>.</p>',
        page_title="Not found", description="", canonical=f"{base}/", og_type="website", og_image=None,
    ), encoding="utf-8")

    for old, new in (cfg.get("redirects") or {}).items():
        target = html.escape(f"{base}/{new}")
        d = out / old
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text(
            f'<!DOCTYPE html><meta charset="utf-8"><title>Page moved</title><link rel="canonical" href="{target}">'
            f'<meta http-equiv="refresh" content="0; url={target}"><p>This page has moved to <a href="{target}">{target}</a>.</p>\n',
            encoding="utf-8")

    _write_feeds(out, site, base, rendered, pages)
    pins_on = cfg.get("social", {}).get("pins_feed", True)
    _write_pins_feed(out, site, base, rendered if pins_on else [])
    return len(rendered)


def _write_pins_feed(out: Path, site: dict, base: str, posts: list[dict]) -> None:
    """RSS feed for Pinterest's own auto-publish feature: one item, one tall image, one Pin."""
    items = []
    for p in [p for p in posts if p["pin"]][:30]:
        size = (out / "posts" / p["slug"] / "pin.png").stat().st_size
        items.append(
            f"<item><title>{html.escape(p['pin']['title'])}</title><link>{p['url']}</link><guid>{p['url']}</guid>"
            f"<pubDate>{format_datetime(p['date'])}</pubDate><description>{html.escape(p['pin']['description'])}</description>"
            f'<enclosure url="{p["url"]}pin.png" length="{size}" type="image/png"/></item>')
    (out / "pins.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel><title>{html.escape(site["name"])} Pins</title>'
        f'<link>{base}/</link><description>{html.escape(site["tagline"])}</description>{"".join(items)}</channel></rss>\n', encoding="utf-8")


def _write_feeds(out: Path, site: dict, base: str, posts: list[dict], pages: list[str]) -> None:
    urls = [f"<url><loc>{base}/</loc></url>"]
    urls += [f"<url><loc>{p['url']}</loc><lastmod>{p['date'].date().isoformat()}</lastmod></url>" for p in posts]
    urls += [f"<url><loc>{base}/{pg}/</loc></url>" for pg in pages]
    (out / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(urls) + "\n</urlset>\n", encoding="utf-8")
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {base}/sitemap.xml\n", encoding="utf-8")
    items = "".join(
        f"<item><title>{html.escape(p['meta']['title'])}</title><link>{p['url']}</link><guid>{p['url']}</guid>"
        f"<pubDate>{format_datetime(p['date'])}</pubDate><description>{html.escape(p['meta']['description'])}</description></item>"
        for p in posts[:30])
    (out / "feed.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel><title>{html.escape(site["name"])}</title>'
        f'<link>{base}/</link><description>{html.escape(site["tagline"])}</description>{items}</channel></rss>\n', encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
