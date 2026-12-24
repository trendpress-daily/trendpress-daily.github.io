"""Command line entry point.

  python -m autoblog.cli trends     # save today's trending topics to data/trends.json
  python -m autoblog.cli add FILE   # check a finished article and add it to the blog
  python -m autoblog.cli generate   # optional: write articles with a paid Anthropic API key
  python -m autoblog.cli build      # render the static site into _site/
  python -m autoblog.cli promote    # post new articles to Threads
  python -m autoblog.cli draft-social     # write LinkedIn, Pinterest and Quora drafts
  python -m autoblog.cli open-issues      # open one GitHub review issue per article
  python -m autoblog.cli publish-linkedin --issue 12
  python -m autoblog.cli refresh-threads-token
"""
from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import json
import logging
import os
import sys
import time

from .config import DATA_DIR, load_config, load_state, save_state
from .posts import load_posts, save_article, update_meta
from .trends import fetch_trends, normalize_topic, pick_trends

log = logging.getLogger("autoblog")


def _candidates(cfg: dict, state: dict, now: dt.datetime) -> list:
    cutoff = now - dt.timedelta(days=cfg["trends"].get("skip_repeat_days", 5))
    covered = {k for k, v in state["topics"].items() if dt.datetime.fromisoformat(v) >= cutoff}

    trends = []
    for geo in cfg["trends"]["geos"]:
        try:
            trends += fetch_trends(geo)
        except Exception as e:  # one bad geo shouldn't stop the run
            log.error("Could not fetch trends for %s: %s", geo, e)
    candidates = pick_trends(trends, cfg, covered)
    log.info("%d trends fetched, %d candidates", len(trends), len(candidates))
    return candidates


def cmd_trends(cfg: dict, args) -> int:
    now = dt.datetime.now(dt.timezone.utc)
    found = _candidates(cfg, load_state(), now)
    if not found:
        log.error("No trends collected, keeping the previous list")
        return 1
    data = {"collected_at": now.isoformat(timespec="seconds"), "trends": [dataclasses.asdict(t) for t in found]}
    (DATA_DIR / "trends.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


def cmd_add(cfg: dict, args) -> int:
    from .posts import read_draft

    article, problems = read_draft(args.file, cfg)
    if problems:
        for p in problems:
            log.error("%s", p)
        return 1
    state = load_state()
    now = dt.datetime.now(dt.timezone.utc)
    post = save_article(article, now)
    update_meta(post, social=article.social)
    state["topics"][normalize_topic(article.topic)] = now.isoformat()
    save_state(state)
    log.info("Added %s (%d words)", post.path.name, len(article.body_md.split()))
    return 0


def cmd_generate(cfg: dict, args) -> int:
    from .writer import SkipTopic, write_article

    state = load_state()
    now = dt.datetime.now(dt.timezone.utc)
    candidates = _candidates(cfg, state, now)
    want = args.count or cfg["trends"]["posts_per_day"]

    written = 0
    for trend in candidates:
        if written >= want:
            break
        log.info("Writing: %s (%s, %s+)", trend.query, trend.geo, trend.traffic)
        try:
            article = write_article(trend, cfg)
        except SkipTopic as e:
            log.warning("Skipped %r: %s", trend.query, e)
            state["topics"][normalize_topic(trend.query)] = now.isoformat()
            continue
        except Exception as e:
            log.error("Failed on %r: %s", trend.query, e)
            continue
        words = len(article.body_md.split())
        if words < cfg["writer"].get("min_words", 600) * 0.6:
            log.warning("Article for %r too short (%d words), not publishing", trend.query, words)
            continue
        post = save_article(article, now=dt.datetime.now(dt.timezone.utc))
        state["topics"][normalize_topic(trend.query)] = now.isoformat()
        log.info("Saved %s (%d words)", post.path.name, words)
        written += 1
    # Forget topics older than 30 days so the state file stays small.
    old = now - dt.timedelta(days=30)
    state["topics"] = {k: v for k, v in state["topics"].items() if dt.datetime.fromisoformat(v) >= old}
    save_state(state)
    log.info("Done: %d new article(s)", written)
    return 0


def cmd_build(cfg: dict, args) -> int:
    from .site import build_site

    if args.base_url:
        cfg["site"]["base_url"] = args.base_url.rstrip("/")
    n = build_site(cfg)
    log.info("Built site with %d posts into _site/", n)
    return 0


def cmd_promote(cfg: dict, args) -> int:
    from .threads import ThreadsClient, ThreadsError, compose

    tcfg = cfg["threads"]
    if not tcfg.get("enabled"):
        log.info("Threads posting disabled in config.yaml")
        return 0
    state = load_state()
    base = cfg["site"]["base_url"]
    recent = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=2)
    pending = [p for p in load_posts() if p.slug not in state["threads"] and p.date >= recent]
    pending = list(reversed(pending))[: tcfg.get("max_posts_per_run", 3)]
    if not pending:
        log.info("Nothing new to post on Threads")
        return 0
    if args.dry_run:
        for p in pending:
            main, link, reply = compose(p.meta["threads_post"], f"{base}/posts/{p.slug}/", tcfg.get("link_mode", "reply"))
            print(f"--- {p.slug}\nPOST: {main}\nLINK: {link}\nREPLY: {reply}\nTAG: {p.meta.get('threads_tag')}\n")
        return 0

    client = ThreadsClient(os.environ.get("THREADS_ACCESS_TOKEN", ""), os.environ.get("THREADS_USER_ID", "me"))
    failures = 0
    for i, p in enumerate(pending):
        if i:
            time.sleep(tcfg.get("delay_between_posts", 90))
        url = f"{base}/posts/{p.slug}/"
        main, link, reply = compose(p.meta["threads_post"], url, tcfg.get("link_mode", "reply"))
        tag = p.meta.get("threads_tag") if tcfg.get("hashtags") else None
        try:
            post_id = client.publish_text(main, link=link, topic_tag=tag or None)
            if reply:
                time.sleep(10)
                client.publish_text(reply, link=url, reply_to=post_id)
            state["threads"][p.slug] = {"id": post_id, "posted_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
            save_state(state)
            log.info("Posted %s to Threads (%s)", p.slug, post_id)
        except ThreadsError as e:
            failures += 1
            log.error("Threads post failed for %s: %s", p.slug, e)
    return 1 if failures and failures == len(pending) else 0


def _recent(days: int = 2) -> list:
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)
    return [p for p in reversed(load_posts()) if p.date >= cutoff]


def cmd_draft_social(cfg: dict, args) -> int:
    from .social import write_drafts

    if not cfg.get("social", {}).get("enabled"):
        log.info("Social drafts disabled in config.yaml")
        return 0
    for p in _recent():
        if "social" in p.meta:
            continue
        try:
            drafts = write_drafts(p, cfg)
        except Exception as e:  # drafts are extra: never block the blog. Retried on the next run.
            log.error("No social drafts for %s: %s", p.slug, e)
            continue
        update_meta(p, social=drafts)
        log.info("Drafts for %s: %s", p.slug, ", ".join(drafts) or "none (topic not suitable)")
    return 0


def cmd_open_issues(cfg: dict, args) -> int:
    from .social import GitHub, issue_body

    if not cfg.get("social", {}).get("enabled"):
        return 0
    state = load_state()
    done = state.setdefault("social_issues", {})
    pending = [p for p in _recent() if p.meta.get("social") and p.slug not in done]
    if args.dry_run:
        for p in pending:
            print(f"--- {p.meta['title']}\n{issue_body(p, cfg)}")
        return 0
    if not cfg["social"].get("review_issues", True):
        log.info("Review issues are off in config.yaml")
        return 0
    if not pending:
        log.info("No new drafts to review")
        return 0
    gh = GitHub(os.environ.get("GITHUB_TOKEN", ""), os.environ.get("GITHUB_REPOSITORY", ""))
    gh.ensure_labels()
    for p in pending:
        done[p.slug] = gh.open_issue(f"Review: {p.meta['title']}", issue_body(p, cfg))
        save_state(state)
        log.info("Opened issue #%s for %s", done[p.slug], p.slug)
    return 0


def cmd_publish_linkedin(cfg: dict, args) -> int:
    from .social import GitHub, SocialError, publish_from_issue

    gh = GitHub(os.environ.get("GITHUB_TOKEN", ""), os.environ.get("GITHUB_REPOSITORY", ""))
    try:
        urn = publish_from_issue(args.issue, load_posts(), cfg, gh)
    except SocialError as e:
        log.error("%s", e)
        return 1
    log.info("Published %s", urn) if urn else log.info("Already published, nothing to do")
    return 0


def cmd_refresh(cfg: dict, args) -> int:
    from .threads import refresh_long_lived_token

    data = refresh_long_lived_token(os.environ.get("THREADS_ACCESS_TOKEN", ""))
    days = int(data.get("expires_in", 0)) // 86400
    # Print the token only to a file the workflow reads, never to the log.
    out = os.environ.get("NEW_TOKEN_FILE")
    if out:
        with open(out, "w") as f:
            f.write(data["access_token"])
    log.info("Threads token refreshed, valid for ~%d more days", days)
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser(prog="autoblog")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate"); g.add_argument("--count", type=int)
    sub.add_parser("trends")
    a = sub.add_parser("add"); a.add_argument("file")
    b = sub.add_parser("build"); b.add_argument("--base-url")
    p = sub.add_parser("promote"); p.add_argument("--dry-run", action="store_true")
    sub.add_parser("refresh-threads-token")
    sub.add_parser("draft-social")
    o = sub.add_parser("open-issues"); o.add_argument("--dry-run", action="store_true")
    li = sub.add_parser("publish-linkedin"); li.add_argument("--issue", type=int, required=True)
    args = ap.parse_args(argv)
    cfg = load_config()
    return {"generate": cmd_generate, "trends": cmd_trends, "add": cmd_add, "build": cmd_build, "promote": cmd_promote,
            "refresh-threads-token": cmd_refresh, "draft-social": cmd_draft_social,
            "open-issues": cmd_open_issues, "publish-linkedin": cmd_publish_linkedin}[args.cmd](cfg, args)


if __name__ == "__main__":
    sys.exit(main())
