"""Post to Threads with the official Threads API (graph.threads.net)."""
from __future__ import annotations

import time

import requests

API = "https://graph.threads.net/v1.0"
MAX_CHARS = 500


class ThreadsError(RuntimeError):
    pass


class ThreadsClient:
    def __init__(self, access_token: str, user_id: str = "me", timeout: int = 30):
        if not access_token:
            raise ThreadsError("THREADS_ACCESS_TOKEN is not set")
        self.token = access_token
        self.user_id = user_id or "me"
        self.timeout = timeout

    def _post(self, path: str, params: dict) -> dict:
        r = requests.post(f"{API}/{path}", data={**params, "access_token": self.token}, timeout=self.timeout)
        data = r.json() if r.content else {}
        if r.status_code >= 400 or "error" in data:
            raise ThreadsError(f"{path}: {data.get('error', r.text)}")
        return data

    def publish_text(self, text: str, link: str | None = None, reply_to: str | None = None, topic_tag: str | None = None) -> str:
        params = {"media_type": "TEXT", "text": text[:MAX_CHARS]}
        if link:
            params["link_attachment"] = link
        if reply_to:
            params["reply_to_id"] = reply_to
        if topic_tag:
            params["topic_tag"] = topic_tag
        try:
            container = self._post(f"{self.user_id}/threads", params)["id"]
        except ThreadsError:
            if "topic_tag" not in params:
                raise
            params.pop("topic_tag")  # retry without the tag if the API rejects it
            container = self._post(f"{self.user_id}/threads", params)["id"]
        # Meta recommends a short wait before publishing a container.
        last: Exception | None = None
        for attempt in range(5):
            time.sleep(5 + attempt * 5)
            try:
                return self._post(f"{self.user_id}/threads_publish", {"creation_id": container})["id"]
            except ThreadsError as e:
                last = e
        raise last

    def permalink(self, media_id: str) -> str | None:
        r = requests.get(f"{API}/{media_id}", params={"fields": "permalink", "access_token": self.token}, timeout=self.timeout)
        return r.json().get("permalink") if r.ok else None


def refresh_long_lived_token(token: str) -> dict:
    """Long-lived tokens last 60 days; refresh at least every ~50 days."""
    r = requests.get(
        "https://graph.threads.net/refresh_access_token",
        params={"grant_type": "th_refresh_token", "access_token": token},
        timeout=30,
    )
    data = r.json()
    if r.status_code >= 400 or "access_token" not in data:
        raise ThreadsError(f"refresh failed: {data}")
    return data


def compose(post_text: str, url: str, mode: str) -> tuple[str, str | None, str | None]:
    """Return (main_text, link_attachment, reply_text)."""
    post_text = post_text.strip()
    if mode == "attach":
        return post_text[:MAX_CHARS], url, None
    main = post_text[:MAX_CHARS]
    reply = f"Full story, with sources: {url}"
    return main, None, reply
