"""Offline tests for the LinkedIn, Pinterest and Quora flow."""
import argparse
import datetime as dt
import types
import xml.etree.ElementTree as ET
from unittest import mock

import pytest
import requests

from autoblog import cli, config, posts, site, social

REPLY = """LINKEDIN_POST: Battery prices fell again this year.

That matters for anyone planning a fleet.

#energy #batteries
PIN_TITLE: Why home batteries are getting cheaper & what to check
PIN_DESCRIPTION: A plain guide to home battery prices, warranty terms and sizing.
QUORA_SEARCHES: Are home batteries worth it? | Why are batteries getting cheaper? | What size battery do I need?
QUORA_ANSWER: It depends on your tariff.

First paragraph. Second: compare the warranty.
"""
BASE = "https://trendpress-daily.github.io"


@pytest.fixture
def blog(tmp_path, monkeypatch):
    monkeypatch.setattr(posts, "CONTENT_DIR", tmp_path / "posts")
    monkeypatch.setattr(config, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    load = lambda: posts.load_posts(tmp_path / "posts")
    monkeypatch.setattr(cli, "load_posts", load)
    monkeypatch.setattr(site, "load_posts", load)
    art = types.SimpleNamespace(title="Home batteries", description="About batteries", tags=[], topic="battery", geo="US",
                                sources=[], threads_post="x", threads_tag="", model="m", body_md="Body text.\n\n## More\n\nText.")
    post = posts.save_article(art, dt.datetime.now(dt.timezone.utc))
    return types.SimpleNamespace(cfg=config.load_config(), post=post, load=load, tmp=tmp_path)


def fake_claude(monkeypatch, text, stop="end_turn"):
    msg = types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text=text)], stop_reason=stop)
    client = mock.MagicMock()
    client.beta.messages.stream.return_value.__enter__.return_value.get_final_message.return_value = msg
    monkeypatch.setattr(social.anthropic, "Anthropic", lambda: client)


class FakeGitHub:
    def __init__(self, body, author="github-actions[bot]", labels=()):
        self.issue = {"user": {"login": author}, "labels": [{"name": n} for n in labels], "body": body}
        self.calls = []

    def call(self, method, path, ok=(), **body):
        self.calls.append((method, path, body))
        return self.issue if method == "GET" else {}


def fake_linkedin(monkeypatch, status=201, error=None):
    sent = []
    monkeypatch.setenv("LINKEDIN_ACCESS_TOKEN", "tok")
    monkeypatch.setattr(social.requests, "get", lambda *a, **k: mock.Mock(status_code=200, json=lambda: {"sub": "abc"}))

    def post(url, headers, json, timeout):
        sent.append(json)
        if error:
            raise error
        return mock.Mock(status_code=status, headers={"X-RestLi-Id": "urn:li:share:1"}, text="nope")
    monkeypatch.setattr(social.requests, "post", post)
    return sent


def test_skip_and_missing_fields():
    skipped = REPLY.replace("LINKEDIN_POST: Battery", "LINKEDIN_POST: SKIP\nBattery")
    assert set(social.parse_drafts(skipped)) == {"pinterest", "quora"}
    with pytest.raises(social.SocialError):
        social.parse_drafts("PIN_TITLE: only this")


def test_drafts_to_feed_and_issue(blog, monkeypatch, capsys):
    fake_claude(monkeypatch, REPLY)
    assert cli.cmd_draft_social(blog.cfg, None) == 0
    post = blog.load()[0]
    assert post.meta["social"]["linkedin"].endswith("#batteries") and "Body text." in post.body_md

    out = blog.tmp / "_site"
    blog.cfg["social"]["pins_feed"] = True
    monkeypatch.setenv("ADSTERRA_DIRECT_LINK", "https://ads.example/x?key=1")
    site.build_site(blog.cfg, out)
    item = ET.parse(out / "pins.xml").find("channel/item")
    assert item.findtext("title") == "Why home batteries are getting cheaper & what to check"
    image = item.find("enclosure").get("url")
    assert (out / image.removeprefix(blog.cfg["site"]["base_url"] + "/")).stat().st_size > 1000
    page = (out / "posts" / post.slug / "index.html").read_text()
    assert "Advertisement" in page and "https://ads.example/x?key=1" in page and 'rel="sponsored' in page

    cli.cmd_open_issues(blog.cfg, argparse.Namespace(dry_run=True))
    body = capsys.readouterr().out
    assert "quora.com/search?q=Are%20home" in body and "I run TrendPress" in body
    assert "ads.example" not in body            # the ad link never goes onto a platform


def test_unsafe_direct_link_is_dropped():
    for bad in ("javascript:alert(1)", 'https://x.test/"><script>', "<script>", ""):
        assert site.direct_link_url({"direct_link": bad}) == ""


def test_unsuitable_topic_gets_no_pin_or_issue(blog, monkeypatch, capsys):
    fake_claude(monkeypatch, "\n".join(f"{f}: SKIP" for f in social.FIELDS))
    cli.cmd_draft_social(blog.cfg, None)
    site.build_site(blog.cfg, blog.tmp / "_site")
    assert ET.parse(blog.tmp / "_site" / "pins.xml").find("channel/item") is None
    cli.cmd_open_issues(blog.cfg, argparse.Namespace(dry_run=True))
    assert capsys.readouterr().out == ""


def test_issue_opened_once(blog, monkeypatch):
    posts.update_meta(blog.post, social=social.parse_drafts(REPLY))
    monkeypatch.setenv("GITHUB_TOKEN", "t"); monkeypatch.setenv("GITHUB_REPOSITORY", "me/trendpress")
    opened = []
    monkeypatch.setattr(social.GitHub, "ensure_labels", lambda s: None)
    monkeypatch.setattr(social.GitHub, "open_issue", lambda s, t, b: opened.append(t) or 7)
    monkeypatch.setattr(cli, "load_state", config.load_state); monkeypatch.setattr(cli, "save_state", config.save_state)
    blog.cfg["social"]["review_issues"] = False
    cli.cmd_open_issues(blog.cfg, argparse.Namespace(dry_run=False))
    assert opened == []
    blog.cfg["social"]["review_issues"] = True
    for _ in range(2):
        cli.cmd_open_issues(blog.cfg, argparse.Namespace(dry_run=False))
    assert opened == ["Review: Home batteries"]


def test_linkedin_publishes_edited_text(blog, monkeypatch):
    posts.update_meta(blog.post, social=social.parse_drafts(REPLY))
    body = social.issue_body(blog.post, blog.cfg).replace("fell again", "dropped").replace("\n", "\r\n")
    sent, gh = fake_linkedin(monkeypatch), FakeGitHub(body)
    assert social.publish_from_issue(7, blog.load(), blog.cfg, gh) == "urn:li:share:1"
    share = sent[0]["specificContent"]["com.linkedin.ugc.ShareContent"]
    assert sent[0]["author"] == "urn:li:person:abc"
    assert share["shareCommentary"]["text"] == "Battery prices dropped again this year.\n\nThat matters for anyone planning a fleet.\n\n#energy #batteries".replace("dropped again", "dropped")
    assert share["media"][0]["originalUrl"] == f"{BASE}/posts/{blog.post.slug}/"
    assert ("POST", "issues/7/labels", {"labels": [social.DONE_LABEL]}) in gh.calls


def test_linkedin_refuses_strangers_and_repeats(blog, monkeypatch):
    sent = fake_linkedin(monkeypatch)
    with pytest.raises(social.SocialError):
        social.publish_from_issue(7, blog.load(), blog.cfg, FakeGitHub("x", author="stranger"))
    assert social.publish_from_issue(7, blog.load(), blog.cfg, FakeGitHub("x", labels=[social.DONE_LABEL])) is None
    assert sent == []


@pytest.mark.parametrize("status,error,expected", [(401, None, "expired"), (201, requests.Timeout(), "Check your LinkedIn profile")])
def test_linkedin_failure_is_explained_and_retryable(blog, monkeypatch, status, error, expected):
    posts.update_meta(blog.post, social=social.parse_drafts(REPLY))
    sent = fake_linkedin(monkeypatch, status, error)
    gh = FakeGitHub(social.issue_body(blog.post, blog.cfg))
    with pytest.raises(social.SocialError):
        social.publish_from_issue(7, blog.load(), blog.cfg, gh)
    assert len(sent) == 1
    assert any(m == "DELETE" and p.endswith(social.APPROVE_LABEL) for m, p, _ in gh.calls)
    assert expected in gh.calls[-1][2]["body"]
    assert not any(p == "issues/7/labels" for _, p, _ in gh.calls)


def test_old_addresses_forward(blog):
    blog.cfg["redirects"] = {"old/": "", "old/a/": "posts/a/"}
    site.build_site(blog.cfg, blog.tmp / "_site")
    assert f"url={BASE}/posts/a/" in (blog.tmp / "_site/old/a/index.html").read_text()
    assert f"url={BASE}/\"" in (blog.tmp / "_site/old/index.html").read_text()


def test_ad_code_from_file_or_secret(blog, monkeypatch):
    monkeypatch.setattr(site, "ADS_DIR", blog.tmp)
    (blog.tmp / "native.html").write_text("<b>file</b>\n")
    assert site.load_ads(blog.cfg)["native"] == "<b>file</b>" and site.load_ads(blog.cfg)["head"] == ""
    monkeypatch.setenv("ADSTERRA_NATIVE", "<b>secret</b>")
    assert site.load_ads(blog.cfg)["native"] == "<b>secret</b>"
