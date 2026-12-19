"""Meter public benchmark requests only. Cache model responses, never headers or URLs."""
import hashlib
import json
import math
import sqlite3
import threading
import time
from datetime import datetime, timezone

import requests

from .download import ROOT


class Pause(BaseException):
    """Escape application fallback handlers so outages never become measured refusals."""


def stream_cost(body):
    frames = [json.loads(line[6:]) for line in body.splitlines() if line.startswith(b"data: {")]
    final = frames[-1]["usage"]
    if final["prompt_tokens"] <= 0 or final["completion_tokens"] <= 0:
        raise Pause("Incomplete usage")
    return float(final["neurons"])


class Meter:
    def __init__(self, directory=ROOT / ".meter", limit=5000, replay=False):
        self.replay = replay
        directory.mkdir(exist_ok=True, mode=0o700)
        self.db = sqlite3.connect(directory / "usage.sqlite", check_same_thread=False)
        self.db.execute("create table if not exists calls (day text, role text, cost real, ms real, digest text, body blob)")
        self.limit = min(limit, 5000)
        self.lock = threading.Lock()
        self.events = []
        self.send = requests.Session.send
        self.last = 0
        self.stopped = False

    @property
    def day(self):
        return datetime.now(timezone.utc).date().isoformat()

    @property
    def spent(self):
        return self.db.execute("select coalesce(sum(cost),0) from calls where day=?", (self.day,)).fetchone()[0]

    def request(self, session, request, **kwargs):
        if not request.url.startswith("https://api.cloudflare.com/client/v4/accounts/") or request.method != "POST":
            raise Pause("Unexpected destination")
        payload = json.loads(request.body)
        model = payload.get("model") or request.url.split("/ai/run/")[-1]
        role = ("embedding" if "text" in payload else "rerank" if "contexts" in payload else
                "answer" if payload.get("stream") else "judge" if "fact-checker" in payload["messages"][0]["content"]
                else "generate")
        digest = hashlib.sha256(model.encode() + request.body).hexdigest()
        with self.lock:
            row = self.db.execute("select body,ms,cost from calls where digest=? and body is not null",
                                  (digest,)).fetchone()
            if not row:
                if self.replay:
                    raise Pause("Uncached " + role + " request")
                if self.stopped or self.spent + 500 > self.limit:
                    raise Pause("Daily evaluation budget reached")
                time.sleep(max(0, self.last + 1.1 - time.monotonic()))
                self.last = time.monotonic()
                # Reserve first so a crash or unmetered response cannot silently consume the daily allocation.
                with self.db:
                    self.db.execute("begin immediate")
                    if self.spent + 500 > self.limit:
                        raise Pause("Daily evaluation budget reached")
                    key = self.db.execute("insert into calls values(?,?,500,0,?,null)",
                                          (self.day, role, digest)).lastrowid
                try:
                    kwargs.update(allow_redirects=False, stream=False)
                    res = self.send(session, request, **kwargs)
                    if res.status_code != 200:
                        code = None
                        if res.status_code == 429:
                            try:
                                errors = res.json().get("errors", [])
                                if errors and type(errors[0].get("code")) is int:
                                    code = errors[0]["code"]
                            except (ValueError, AttributeError, TypeError):
                                pass
                            # Requests rejected before inference consume no model tokens.
                            with self.db:
                                self.db.execute("update calls set cost=0 where rowid=?", (key,))
                        raise Pause(f"Provider paused at HTTP {res.status_code}, code {code}")
                    if "cf-ai-neurons" in res.headers:
                        cost = float(res.headers["cf-ai-neurons"])
                    elif payload.get("stream"):
                        cost = stream_cost(res.content)
                    else:
                        raise Pause("Missing usage header")
                    if not math.isfinite(cost) or cost < 0:
                        raise ValueError
                    body = res.content
                    if payload.get("stream"):
                        if b"[DONE]" not in body:
                            raise Pause("Partial model stream")
                    elif res.json().get("success") is False:
                        raise Pause("Provider returned an error")
                except (Exception, Pause) as exc:
                    self.stopped = True
                    if isinstance(exc, Pause):
                        raise
                    raise Pause("Transport or metering failure: " + type(exc).__name__) from None
                ms = round(1000 * (time.monotonic() - self.last), 2)
                with self.db:
                    self.db.execute("update calls set cost=?,ms=?,body=? where rowid=?", (cost, ms, body, key))
            else:
                body, ms, cost = row
            self.events.append(dict(role=role, ms=ms, neurons=cost, replay=bool(row)))
            response = requests.Response()
            response.status_code = 200
            response._content = body
            response._content_consumed = True
            response.encoding = "utf-8"
            return response
