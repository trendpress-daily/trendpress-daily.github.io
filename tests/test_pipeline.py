"""Offline end-to-end test: fake trends feed + fake Claude reply -> site -> Threads dry run."""
import argparse
import types
from pathlib import Path
from unittest import mock

from autoblog import cli, config, posts, site, trends, writer, threads

FIXTURE = (Path(__file__).parent / "fixtures" / "trends_us.xml").read_text()

FAKE_REPLY = """Let me research this first.TITLE: Northern Lights Could Reach the Northern US Tonight
DESCRIPTION: A geomagnetic storm watch means the aurora may be visible far further south than usual tonight. Here is where and when to look, and how to get a good view.
TAGS: aurora, space weather, astronomy
THREADS_POST: The northern lights might be visible from places that almost never see them tonight. The trick most people miss: look north about an hour after dark, away from city lights. Will you be watching?
THREADS_TAG: Aurora
---
""" + ("A strong geomagnetic storm watch is in effect, according to [Example News](https://example.com/aurora). " * 3) + "\n\n" + "\n\n".join(
    f"## Section {i}\n\n" + ("Useful explanatory sentence about space weather and viewing tips. " * 25) for i in range(1, 5))


class FakeStream:
    def __init__(self, msg): self.msg = msg
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def get_final_message(self): return self.msg


def fake_client():
    cite = types.SimpleNamespace(url="https://www.swpc.noaa.gov/", title="NOAA SWPC")
    msg = types.SimpleNamespace(
        content=[types.SimpleNamespace(type="text", text=FAKE_REPLY, citations=[cite])],
        stop_reason="end_turn", model="claude-opus-5-5")
    c = mock.MagicMock()
    c.beta.messages.stream.return_value = FakeStream(msg)
    return c


def test_parse_feed():
    t = trends.parse_feed(FIXTURE, "US")
    assert [x.query for x in t] == ["nz vs ind", "aurora forecast", "no news topic"]
    assert t[1].traffic == 50000 and t[1].news[0].source == "Example News"


def test_pick_skips_covered_and_newsless():
    cfg = config.load_config()
    t = trends.parse_feed(FIXTURE, "US")
    picked = trends.pick_trends(t, cfg, {"nz vs ind"})
    assert [x.query for x in picked] == ["aurora forecast"]


def test_skip_reply():
    import pytest
    with pytest.raises(writer.SkipTopic):
        writer.parse_response("SKIP: not enough reliable information")


def test_end_to_end(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(config, "CONTENT_DIR", tmp_path / "posts")
    monkeypatch.setattr(posts, "CONTENT_DIR", tmp_path / "posts")
    monkeypatch.setattr(config, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(cli, "load_state", config.load_state)
    monkeypatch.setattr(cli, "save_state", config.save_state)
    monkeypatch.setattr(cli, "fetch_trends", lambda geo: trends.parse_feed(FIXTURE, geo))
    client = fake_client()
    monkeypatch.setattr(writer.anthropic, "Anthropic", lambda: client)
    monkeypatch.setenv("ADSTERRA_IN_ARTICLE", '<div id="adsterra-300x250">AD</div>')
    monkeypatch.setenv("ADSTERRA_BODY_END", '<script>/*social bar*/</script>')

    cfg = config.load_config()
    assert cli.cmd_generate(cfg, argparse.Namespace(count=2)) == 0
    files = list((tmp_path / "posts").glob("*.md"))
    # "nz vs ind" and "aurora forecast" both get the same fake article; the 3rd has no news.
    assert len(files) >= 1
    kwargs = client.beta.messages.stream.call_args.kwargs
    assert kwargs["model"] == "claude-opus-5-5" and kwargs["tools"][0]["type"] == "web_search_20260209"

    out = tmp_path / "_site"
    monkeypatch.setattr(site, "load_posts", lambda: _load(tmp_path / "posts"))
    n = site.build_site(cfg, out)
    assert n == len(files)
    slug = sorted(files)[0].stem
    page = (out / "posts" / slug / "index.html").read_text()
    assert "adsterra-300x250" in page and "social bar" in page
    assert "NOAA SWPC" in page and "Example News" in page          # sources listed
    assert (out / "posts" / slug / "card.png").stat().st_size > 1000
    assert "sitemap" in (out / "robots.txt").read_text()
    assert (out / "privacy" / "index.html").exists()

    monkeypatch.setattr(cli, "load_posts", lambda: _load(tmp_path / "posts"))
    assert cli.cmd_promote(cfg, argparse.Namespace(dry_run=True)) == 0
    printed = capsys.readouterr().out
    assert "Full story, with sources:" in printed and "TAG: Aurora" in printed


def _load(directory):
    import json, re
    res = []
    for p in sorted(directory.glob("*.md")):
        raw = p.read_text()
        m = re.match(r"^```json\n(.*?)\n```\n", raw, re.S)
        res.append(posts.Post(p.stem, json.loads(m.group(1)), raw[m.end():].strip(), p))
    return sorted(res, key=lambda x: x.date, reverse=True)


def test_threads_publish_flow(monkeypatch):
    calls = []

    def fake_post(url, data, timeout):
        calls.append((url, dict(data)))
        r = mock.Mock(status_code=200, content=b"x")
        r.json.return_value = {"id": "C1"} if url.endswith("/threads") else {"id": "P1"}
        return r

    monkeypatch.setattr(threads.requests, "post", fake_post)
    monkeypatch.setattr(threads.time, "sleep", lambda s: None)
    c = threads.ThreadsClient("tok", "me")
    assert c.publish_text("hello", link="https://x.test/a", topic_tag="Aurora") == "P1"
    assert calls[0][0] == "https://graph.threads.net/v1.0/me/threads"
    assert calls[0][1]["media_type"] == "TEXT" and calls[0][1]["link_attachment"] == "https://x.test/a"
    assert calls[1][1]["creation_id"] == "C1"
