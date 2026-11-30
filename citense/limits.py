"""Fair-use protection for a public deployment: per-visitor rate limits, a cap on concurrent heavy jobs, and a
small time-bounded cache for answers that every visitor can share.

A free host has one small container and free AI quotas. Without limits, a burst of visitors (or one script) would
exhaust the daily AI quota and memory for everyone. With them, extra work waits briefly and then gets a clear
"busy, try again in N seconds" message instead of crashing the app.
"""
from __future__ import annotations

import os
import threading
import time
from collections import OrderedDict, deque
from contextlib import contextmanager
from typing import Any, Hashable, Iterator, Optional


class LimitError(RuntimeError):
    """A friendly, user-facing refusal (rate limit or server busy). ``retry_after`` is in seconds."""

    def __init__(self, message: str, retry_after: float = 0.0):
        super().__init__(message)
        self.retry_after = retry_after


def _env_int(name: str, default: int) -> int:
    try:
        return max(0, int(os.environ.get(name, default)))
    except ValueError:
        return default


# kind -> (allowed per window, window seconds). 0 = unlimited.
DEFAULT_RATES = {
    "question": (_env_int("CITENSE_QUESTIONS_PER_HOUR", 40), 3600),
    "job": (_env_int("CITENSE_JOBS_PER_HOUR", 12), 3600),  # reports, comparisons, reviews
    "import": (_env_int("CITENSE_IMPORTS_PER_HOUR", 30), 3600),  # arXiv downloads
}
KIND_LABEL = {"question": "questions", "job": "reports, comparisons and reviews", "import": "arXiv imports"}


class RateLimiter:
    """Sliding-window limiter per (visitor, kind). Thread-safe; memory is bounded by pruning idle visitors."""

    def __init__(self, rates: Optional[dict[str, tuple[int, int]]] = None, max_keys: int = 20000):
        self.rates = dict(rates or DEFAULT_RATES)
        self._hits: dict[tuple[str, str], deque] = {}
        self._lock = threading.Lock()
        self.max_keys = max_keys

    def check(self, who: str, kind: str, now: Optional[float] = None) -> None:
        """Record one use or raise :class:`LimitError` if the visitor is over the limit."""
        limit, window = self.rates.get(kind, (0, 1))
        if not limit or not who:
            return
        now = time.time() if now is None else now
        with self._lock:
            q = self._hits.setdefault((who, kind), deque())
            while q and q[0] <= now - window:
                q.popleft()
            if len(q) >= limit:
                wait = q[0] + window - now
                raise LimitError(f"You've reached the limit of {limit} {KIND_LABEL.get(kind, kind)} per hour on this "
                                 f"public demo. Please try again in {_human(wait)}.", wait)
            q.append(now)
            if len(self._hits) > self.max_keys:
                self._prune(now)

    def _prune(self, now: float) -> None:
        longest = max(w for _, w in self.rates.values())
        for key in [k for k, q in self._hits.items() if not q or q[-1] <= now - longest]:
            del self._hits[key]

    def remaining(self, who: str, kind: str, now: Optional[float] = None) -> Optional[int]:
        limit, window = self.rates.get(kind, (0, 1))
        if not limit:
            return None
        now = time.time() if now is None else now
        with self._lock:
            q = self._hits.get((who, kind), deque())
            return max(0, limit - sum(1 for t in q if t > now - window))


class JobGate:
    """Caps how many heavy jobs run at once. Others wait up to ``wait_s`` for a slot, then get a busy message."""

    def __init__(self, slots: int, wait_s: float = 45.0, label: str = "jobs", max_waiting: int = 0):
        self.max_waiting = max_waiting  # 0 = unbounded queue; otherwise overflow is told "busy" immediately
        self.slots = max(1, slots)
        self._sem = threading.BoundedSemaphore(self.slots)
        self.wait_s = wait_s
        self.label = label
        self._lock = threading.Lock()
        self.running = 0
        self.waiting = 0
        self.rejected = 0

    @contextmanager
    def slot(self) -> Iterator[None]:
        with self._lock:
            if self.max_waiting and self.waiting >= self.max_waiting and self.running >= self.slots:
                self.rejected += 1
                raise LimitError("Citense is very busy right now - lots of people are asking at once. Please try "
                                 "again in a minute.", 60)
            self.waiting += 1
        got = self._sem.acquire(timeout=self.wait_s)
        with self._lock:
            self.waiting -= 1
            if got:
                self.running += 1
            else:
                self.rejected += 1
        if not got:
            raise LimitError("Citense is busy with other people's requests right now. Please try again in a "
                             "minute.", 60)
        try:
            yield
        finally:
            with self._lock:
                self.running -= 1
            self._sem.release()


class TTLCache:
    """Small thread-safe LRU cache with expiry (answers and comparisons shared by every visitor)."""

    def __init__(self, max_items: int = 256, ttl_s: float = 6 * 3600):
        self.max_items, self.ttl_s = max_items, ttl_s
        self._data: OrderedDict[Hashable, tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()
        self.hits = self.misses = 0

    def get(self, key: Hashable) -> Any:
        with self._lock:
            item = self._data.get(key)
            if item is None or item[0] < time.time():
                if item is not None:
                    del self._data[key]
                self.misses += 1
                return None
            self._data.move_to_end(key)
            self.hits += 1
            return item[1]

    def put(self, key: Hashable, value: Any) -> None:
        with self._lock:
            self._data[key] = (time.time() + self.ttl_s, value)
            self._data.move_to_end(key)
            while len(self._data) > self.max_items:
                self._data.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()

    def __len__(self) -> int:
        return len(self._data)


def _human(seconds: float) -> str:
    seconds = max(1, int(seconds))
    if seconds < 90:
        return f"{seconds} seconds"
    return f"{round(seconds / 60)} minutes"


class SingleFlight:
    """Concurrent requests for the same expensive result (e.g. the same paper's report) wait for one run instead of
    each starting their own."""

    def __init__(self):
        self._locks: dict[Hashable, list] = {}
        self._lock = threading.Lock()

    @contextmanager
    def __call__(self, key: Hashable) -> Iterator[None]:
        with self._lock:
            entry = self._locks.setdefault(key, [threading.Lock(), 0])
            entry[1] += 1
        try:
            with entry[0]:
                yield
        finally:
            with self._lock:
                entry[1] -= 1
                if entry[1] == 0:
                    self._locks.pop(key, None)

    def __len__(self) -> int:
        return len(self._locks)


class Guard:
    """Everything a public deployment needs in one object, shared by all visitor views of the app."""

    def __init__(self):
        self.rates = RateLimiter()
        self.jobs = JobGate(_env_int("CITENSE_MAX_CONCURRENT_JOBS", 2), wait_s=60, label="jobs", max_waiting=8)
        self.questions = JobGate(_env_int("CITENSE_MAX_CONCURRENT_QUESTIONS", 6), wait_s=20, label="questions",
                                 max_waiting=24)
        self.answers = TTLCache(max_items=512, ttl_s=6 * 3600)
        self.flight = SingleFlight()

    def stats(self) -> dict[str, Any]:
        return {"jobs_running": self.jobs.running, "jobs_waiting": self.jobs.waiting, "jobs_rejected":
                self.jobs.rejected, "questions_running": self.questions.running, "questions_waiting":
                self.questions.waiting, "answer_cache": len(self.answers), "cache_hits": self.answers.hits}
