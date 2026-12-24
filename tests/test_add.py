"""Tests for the free flow: collect trends, then add an article written outside the API."""
import argparse
import json

import pytest

from autoblog import cli, config, posts
from test_pipeline import FIXTURE
from autoblog import trends

META = {"title": "Home batteries explained", "description": "A guide.", "topic": "Home Battery", "threads_post": "Hi?", "threads_tag": "Energy",
        "sources": [{"title": "A", "url": "https://a.test/1"}, {"title": "B", "url": "https://b.test/2"}],
        "social": {"pinterest": {"title": "T", "description": "D"}}}
BODY = "See [A](https://a.test/1). " + "word " * 620


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(posts, "CONTENT_DIR", tmp_path / "posts")
    monkeypatch.setattr(config, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(cli, "DATA_DIR", tmp_path)
    return tmp_path


def add(env, meta, body=BODY):
    f = env / "draft.md"
    f.write_text("```json\n" + json.dumps(meta) + "\n```\n\n" + body)
    return cli.cmd_add(config.load_config(), argparse.Namespace(file=f))


def test_add_saves_article_and_remembers_topic(env):
    assert add(env, META) == 0
    post = posts.load_posts(env / "posts")[0]
    assert post.meta["social"] == META["social"] and post.meta["title"] == META["title"]
    assert "home battery" in config.load_state()["topics"]


@pytest.mark.parametrize("change,body", [
    ({"sources": META["sources"][:1]}, BODY), ({"title": "x" * 71}, BODY), ({"social": None}, BODY),
    ({"social": {"pinterest": {"title": "T"}}}, BODY), ({}, "Too short https://a.test/1"), ({}, "word " * 700),
])
def test_add_rejects_bad_articles(env, change, body):
    assert add(env, {**META, **change}, body) == 1
    assert not (env / "posts").exists()


def test_trends_saved_and_kept_on_failure(env, monkeypatch):
    monkeypatch.setattr(cli, "fetch_trends", lambda geo: trends.parse_feed(FIXTURE, geo))
    assert cli.cmd_trends(config.load_config(), None) == 0
    saved = (env / "trends.json").read_text()
    assert json.loads(saved)["trends"][0]["news"][0]["url"].startswith("http")
    monkeypatch.setattr(cli, "fetch_trends", lambda geo: [])
    assert cli.cmd_trends(config.load_config(), None) == 1
    assert (env / "trends.json").read_text() == saved
