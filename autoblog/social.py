"""LinkedIn, Pinterest and Quora: write drafts, open one review issue per article, publish on approval.

- LinkedIn:  published through the official API, only after you add the approval label to the issue.
- Pinterest: Pinterest itself reads pins.xml (see site.py); the issue also has a one-tap Save link.
- Quora:     has no posting API, so the issue holds a copy-and-paste answer and question search links.
"""
from __future__ import annotations

import os
import re
from urllib.parse import quote, urlencode

import anthropic
import requests

from .posts import Post

FIELDS = ["LINKEDIN_POST", "PIN_TITLE", "PIN_DESCRIPTION", "QUORA_SEARCHES", "QUORA_ANSWER"]
LINKEDIN_MAX = 3000
APPROVE_LABEL = "post-to-linkedin"
DONE_LABEL = "linkedin-posted"
REVIEW_LABEL = "social-drafts"
LABELS = {
    REVIEW_LABEL: ("5319e7", "Drafts waiting for you to review"),
    APPROVE_LABEL: ("0a66c2", "Add this to publish the LinkedIn post"),
    DONE_LABEL: ("0e8a16", "Already published on LinkedIn"),
}

SYSTEM_PROMPT = """You adapt a finished blog article for other platforms. Someone will review and edit
your drafts, then publish them under their own name.

Rules:
- Use only facts that are in the article. Never add numbers, quotes or claims.
- Never invent personal experience, credentials or opinions for the person posting.
- Write plain text: no Markdown, no links, no clickbait. A link is added separately.
- Every draft must be useful on its own, even to someone who never opens the link.
- Reply SKIP for a field when the platform is a poor fit. Always SKIP all fields for deaths,
  violence, disasters and other tragedies: those are not material for promotion.
"""

FORMAT = """Return exactly these fields and nothing else:

LINKEDIN_POST: <600-1200 characters in short paragraphs. First line states the most useful point.
Explain why it matters to people at work. At most 3 hashtags on the last line. SKIP if the topic has
no professional, business, technology, science or economic angle.>
PIN_TITLE: <max 90 characters, says what the reader will learn. SKIP if nobody would save this.>
PIN_DESCRIPTION: <150-400 characters using words people would search for. SKIP if PIN_TITLE is SKIP.>
QUORA_SEARCHES: <3 short questions people are likely to have asked on Quora, separated by |>
QUORA_ANSWER: <120-250 words that directly and fully answer the first question. SKIP if the topic is
only breaking news that will not matter in a month.>
"""


class SocialError(RuntimeError):
    pass


# ---------- Drafting ----------

def parse_drafts(text: str) -> dict:
    parts = re.split(rf"^({'|'.join(FIELDS)}):[ \t]*", text, flags=re.M)
    raw = {parts[i]: parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}
    missing = [f for f in FIELDS if not raw.get(f)]
    if missing:
        raise SocialError(f"Model output is missing {', '.join(missing)}")
    val = {k: None if re.match(r"SKIP\b", v) else v for k, v in raw.items()}
    drafts: dict = {}
    if val["LINKEDIN_POST"]:
        drafts["linkedin"] = val["LINKEDIN_POST"][:2800]
    if val["PIN_TITLE"] and val["PIN_DESCRIPTION"]:
        drafts["pinterest"] = {"title": val["PIN_TITLE"][:100], "description": val["PIN_DESCRIPTION"][:500]}
    if val["QUORA_ANSWER"] and val["QUORA_SEARCHES"]:
        searches = [q.strip() for q in val["QUORA_SEARCHES"].split("|") if q.strip()][:3]
        drafts["quora"] = {"searches": searches, "answer": val["QUORA_ANSWER"]}
    return drafts


def write_drafts(post: Post, cfg: dict, client: anthropic.Anthropic | None = None) -> dict:
    client = client or anthropic.Anthropic()
    prompt = f"ARTICLE TITLE: {post.meta['title']}\n\n{post.body_md}\n\n{FORMAT}"
    with client.beta.messages.stream(
        model=cfg["writer"].get("model", "claude-opus-5-5"),
        max_tokens=8000,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": prompt}],
        thinking={"type": "adaptive"},
        output_config={"effort": cfg["social"].get("effort", "low")},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    ) as stream:
        response = stream.get_final_message()
    if response.stop_reason == "refusal":
        return {}
    return parse_drafts("".join(b.text for b in response.content if b.type == "text"))


# ---------- Review issue ----------

def _block(name: str, text: str) -> str:
    text = text.replace("```", "'''")
    return f"<!-- {name}:start -->\n```text\n{text}\n```\n<!-- {name}:end -->"


def read_block(body: str, name: str) -> str:
    """Return a draft from an issue body, including any edits made on GitHub."""
    m = re.search(rf"<!-- {name}:start -->(.*?)<!-- {name}:end -->", body.replace("\r\n", "\n"), re.S)
    if not m:
        raise SocialError(f"Could not find the {name} draft in this issue")
    text = re.sub(r"^\s*```\w*\n|\n?```\s*$", "", m.group(1)).strip()
    if not text:
        raise SocialError(f"The {name} draft is empty")
    return text


def issue_body(post: Post, cfg: dict) -> str:
    drafts, url = post.meta["social"], f"{cfg['site']['base_url']}/posts/{post.slug}/"
    out = [f"<!-- slug:{post.slug} -->", f"Article: {url}", "",
           "Check each draft against the article. To change one, edit this issue. Close it when you are done."]
    if drafts.get("linkedin"):
        out += ["", "## LinkedIn", "",
                f"**To publish:** add the label `{APPROVE_LABEL}`. The article link is attached for you.", "",
                _block("linkedin", drafts["linkedin"]), "",
                f"No LinkedIn token yet? Copy the text, then [open LinkedIn with the link](https://www.linkedin.com/sharing/share-offsite/?{urlencode({'url': url})})."]
    if drafts.get("pinterest"):
        pin = drafts["pinterest"]
        save = urlencode({"url": url, "media": f"{url}pin.png", "description": f"{pin['title']}. {pin['description']}"}, quote_via=quote)
        out += ["", "## Pinterest", "",
                f"**To publish:** [save this Pin](https://www.pinterest.com/pin/create/button/?{save}) and choose a board. "
                "Skip this if you connected `pins.xml` to Pinterest, because it is posted for you.", "",
                f"**{pin['title']}**", "", pin["description"]]
    if drafts.get("quora"):
        q = drafts["quora"]
        links = [f"- [{s}](https://www.quora.com/search?{urlencode({'q': s}, quote_via=quote)})" for s in q["searches"]]
        disclosure = f"I run {cfg['site']['name']}, where I put together a longer version with sources: {url}"
        out += ["", "## Quora", "",
                "**To publish:** open a search, pick a question this really answers, and paste the text. "
                "Put it in your own words first, and never paste the same answer twice.", "",
                *links, "", _block("quora", f"{q['answer']}\n\n{disclosure}")]
    return "\n".join(out) + "\n"


class GitHub:
    def __init__(self, token: str, repo: str):
        if not token or not repo:
            raise SocialError("GITHUB_TOKEN and GITHUB_REPOSITORY must be set")
        self.repo = repo
        self.headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}

    def call(self, method: str, path: str, ok: tuple = (), **body):
        r = requests.request(method, f"https://api.github.com/repos/{self.repo}/{path}",
                             headers=self.headers, json=body or None, timeout=30)
        if r.status_code >= 400 and r.status_code not in ok:
            raise SocialError(f"GitHub {method} {path}: {r.status_code} {r.text[:200]}")
        return r.json() if r.content else {}

    def ensure_labels(self) -> None:
        for name, (color, description) in LABELS.items():
            self.call("POST", "labels", ok=(422,), name=name, color=color, description=description)  # 422 = exists

    def open_issue(self, title: str, body: str) -> int:
        number = self.call("POST", "issues", title=title, body=body, labels=[REVIEW_LABEL])["number"]
        # Assigning the owner makes GitHub notify them. Organisations can't be assigned, so ignore errors.
        self.call("POST", f"issues/{number}/assignees", ok=(403, 404, 422), assignees=[self.repo.split("/")[0]])
        return number


# ---------- LinkedIn ----------

def linkedin_publish(token: str, text: str, url: str, title: str, description: str) -> str:
    """Create a public link post on the token owner's profile. Returns the post URN."""
    if not token:
        raise SocialError("LINKEDIN_ACCESS_TOKEN is not set")
    if len(text) > LINKEDIN_MAX:
        raise SocialError(f"The post is {len(text)} characters, LinkedIn allows {LINKEDIN_MAX}")
    headers = {"Authorization": f"Bearer {token}", "X-Restli-Protocol-Version": "2.0.0"}

    def check(r):
        if r.status_code == 401:
            raise SocialError("LinkedIn rejected the token. It has probably expired, so create a new one (see SOCIAL-GUIDE.md)")
        if r.status_code >= 400:
            raise SocialError(f"LinkedIn error {r.status_code}: {r.text[:300]}")
        return r

    me = check(requests.get("https://api.linkedin.com/v2/userinfo", headers=headers, timeout=30)).json()
    payload = {
        "author": f"urn:li:person:{me['sub']}",
        "lifecycleState": "PUBLISHED",
        "specificContent": {"com.linkedin.ugc.ShareContent": {
            "shareCommentary": {"text": text},
            "shareMediaCategory": "ARTICLE",
            "media": [{"status": "READY", "originalUrl": url, "title": {"text": title[:200]},
                       "description": {"text": description[:250]}}],
        }},
        "visibility": {"com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"},
    }
    # Not retried on failure: a retry after a timeout could publish the same post twice.
    r = check(requests.post("https://api.linkedin.com/v2/ugcPosts", headers=headers, json=payload, timeout=60))
    return r.headers.get("X-RestLi-Id") or r.json().get("id", "")


def publish_from_issue(number: int, posts: list[Post], cfg: dict, gh: GitHub) -> str | None:
    """Publish the reviewed LinkedIn draft in an issue. Returns the post URN, or None if already posted."""
    issue = gh.call("GET", f"issues/{number}")
    # Anyone can open an issue on a public repo; only trust the ones this project created.
    if issue["user"]["login"] != "github-actions[bot]":
        raise SocialError("This issue was not created by the blog, so it will not be published")
    if DONE_LABEL in {label["name"] for label in issue["labels"]}:
        return None
    try:
        m = re.search(r"<!-- slug:(\S+) -->", issue["body"] or "")
        post = next((p for p in posts if m and p.slug == m.group(1)), None)
        if not post:
            raise SocialError("The article for this issue no longer exists")
        urn = linkedin_publish(os.environ.get("LINKEDIN_ACCESS_TOKEN", ""), read_block(issue["body"], "linkedin"),
                               f"{cfg['site']['base_url']}/posts/{post.slug}/", post.meta["title"], post.meta["description"])
    except (SocialError, requests.RequestException) as e:
        # Take the label off so adding it again retries.
        gh.call("DELETE", f"issues/{number}/labels/{APPROVE_LABEL}", ok=(404,))
        unsure = " Check your LinkedIn profile before trying again." if isinstance(e, requests.RequestException) else ""
        reason = str(e) if isinstance(e, SocialError) else f"connection problem ({type(e).__name__})."
        gh.call("POST", f"issues/{number}/comments",
                body=f"LinkedIn post not confirmed: {reason}{unsure}\n\nAdd the `{APPROVE_LABEL}` label again to retry.")
        raise SocialError(reason) from e
    gh.call("POST", f"issues/{number}/labels", labels=[DONE_LABEL])
    gh.call("POST", f"issues/{number}/comments", body=f"Published on LinkedIn: https://www.linkedin.com/feed/update/{urn}/")
    return urn
