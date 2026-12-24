# How articles are written

Articles are written by Claude in the owner's Claude project, once a day. No API key is used.

1. Read `data/trends.json`. If it is more than a day old, find today's topics with web search.
2. Choose up to `posts_per_day` topics. Prefer ones people will still search for in a month. Skip deaths,
   violence, disasters, gossip about private people, adult topics, and anything without reliable coverage.
3. Research each topic with web search. State only what the sources support, and say when something is unconfirmed.
4. Write the article to a temporary file in the format below. Use original wording, `##` headings, a short summary first,
   "Key takeaways", a 3-question FAQ, and inline links to sources.
5. Run `python -m autoblog.cli add FILE`, fix anything it reports, then commit `content` and `data` and push to `main`.
   The site, Threads post, Pinterest feed and review issues follow automatically.

````
```json
{
  "title": "max 70 characters",
  "description": "max 170 characters",
  "tags": ["one", "two"],
  "topic": "the trending search",
  "geo": "US",
  "sources": [{"title": "Page title", "url": "https://...", "source": "Publisher"}],
  "threads_post": "max 450 characters, no links or hashtags",
  "threads_tag": "One topic",
  "model": "model that wrote it",
  "social": {
    "linkedin": "600 to 1200 characters, at most 3 hashtags",
    "pinterest": {"title": "max 100 characters", "description": "max 500 characters"},
    "quora": {"searches": ["A likely question?"], "answer": "120 to 250 words"}
  }
}
```

The article in Markdown, at least 600 words.
````

Leave a platform out of `social` when the topic does not suit it. Social posts must be useful without the link,
use only facts from the article, and never invent personal experience.
