#!/usr/bin/env python3
"""Load test for Citense.

Two modes:

* ``service`` (default, offline): simulates many concurrent visitors against the real application logic -
  per-visitor sessions, hybrid search, fact-checking, rate limits, job gate and caches - in one process, with a
  simulated hosted LLM (configurable latency). This measures what one server can sustain.

      python scripts/loadtest.py --users 200 --duration 60 --llm-latency 1.5

* ``http``: hammers a running deployment's HTTP endpoints (health check and page shell) with N concurrent
  connections, to test the host's front door and that the app stays up under a burst.

      python scripts/loadtest.py --mode http --url https://your-app.streamlit.app --users 100 --duration 30

Streamlit serves each visitor over a WebSocket session, so real-browser concurrency beyond this is best measured
with Playwright or Locust against a staging copy (see docs/LOAD_TESTING.md).
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
import tempfile
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

QUESTIONS = [
    "Does cross-encoder reranking improve faithfulness?",
    "How does HyRAG combine dense and sparse retrieval?",
    "Which dataset is used for biomedical question answering?",
    "What are the limitations of reranking?",
    "How much latency does reranking add?",
    "When is BM25 more robust than dense retrieval?",
    "What is the accuracy on PubMedQA?",
    "How are citations verified?",
]


def pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    values = sorted(values)
    k = min(len(values) - 1, max(0, int(round(p / 100 * (len(values) - 1)))))
    return values[k]


class SimulatedLLM:
    """Stands in for a hosted model: fixed latency + jitter, bounded provider concurrency, cited answers."""

    is_extractive = False

    def __init__(self, latency: float, provider_slots: int = 8):
        self.latency = latency
        self.name = f"simulated/{latency}s"
        self._slots = threading.BoundedSemaphore(provider_slots)
        self.calls = 0
        self._lock = threading.Lock()

    def _wait(self) -> None:
        with self._slots:
            time.sleep(max(0.0, random.gauss(self.latency, self.latency * 0.2)))
        with self._lock:
            self.calls += 1

    def generate(self, messages, **kw) -> str:
        self._wait()
        return "Cross-encoder reranking raises answer faithfulness [1]."

    def stream(self, messages, **kw):
        self._wait()
        yield from ["Cross-encoder reranking ", "raises answer ", "faithfulness [1]."]

    def health(self):
        return True, "ok"


def run_service(args) -> dict:
    from citense.config import Settings
    from citense.limits import LimitError
    from citense.service import Citense

    ws = Path(tempfile.mkdtemp(prefix="citense-load-"))
    settings = Settings(workspace=ws, embedding_model=args.embedding, reranker_model=args.reranker,
                        nli_model=args.nli, enable_tracing=False, use_query_rewriting=False, use_hyde=False)
    llm = SimulatedLLM(args.llm_latency, args.provider_slots)
    app = Citense(settings, llm=llm)
    app.ingest_samples()
    docs = [d.doc_id for d in app.documents()]
    print(f"Library: {len(docs)} papers, {len(app.retriever.chunks)} chunks · {args.users} visitors · "
          f"{args.duration}s · simulated LLM {args.llm_latency}s", flush=True)

    lat: dict[str, list[float]] = defaultdict(list)
    outcomes: Counter = Counter()
    stop = time.time() + args.duration
    lock = threading.Lock()

    def visitor(i: int) -> None:
        view = app.for_session(f"load-visitor-{i:06d}")
        rnd = random.Random(i)
        while time.time() < stop:
            action = rnd.choices(["ask", "ask_repeat", "browse", "report", "upload"],
                                 weights=[args.w_ask, args.w_repeat, args.w_browse, args.w_report, args.w_upload])[0]
            t0 = time.perf_counter()
            try:
                if action == "ask":
                    q = f"{rnd.choice(QUESTIONS)} (variant {rnd.randint(0, 10_000)})"
                    ans = view.ask(q, log_history=False)
                    kind = "error" if ans.status == "error" else "ok"
                elif action == "ask_repeat":
                    view.ask(rnd.choice(QUESTIONS), log_history=False)
                    kind = "ok"
                elif action == "browse":
                    view.documents()
                    view.stats()
                    kind = "ok"
                elif action == "report":
                    view.paper_report(rnd.choice(docs))
                    kind = "ok"
                else:
                    view.ingest_text(f"## Results\nVisitor {i} model reaches {rnd.randint(10, 99)}.5 accuracy on a "
                                     f"private benchmark in every run we made. " * 3, title=f"Upload {i}-{rnd.random()}")
                    kind = "ok"
            except LimitError as e:
                kind = "rate_limited" if "limit of" in str(e) else "busy"
            except Exception as e:  # anything else is a real failure
                kind = "error"
                if args.verbose:
                    print(f"[{action}] {type(e).__name__}: {e}", flush=True)
            ms = (time.perf_counter() - t0) * 1000
            with lock:
                lat[action].append(ms)
                outcomes[(action, kind)] += 1
            time.sleep(rnd.uniform(*args.think))

    t_start = time.time()
    with ThreadPoolExecutor(args.users) as pool:
        list(pool.map(visitor, range(args.users)))
    elapsed = time.time() - t_start

    report = {"mode": "service", "visitors": args.users, "seconds": round(elapsed, 1), "llm_calls": llm.calls,
              "guard": app.guard.stats(), "actions": {}}
    total_ok = total = 0
    print(f"\n{'action':<12}{'count':>8}{'ok':>8}{'limited':>9}{'busy':>7}{'errors':>8}{'p50 ms':>9}{'p95 ms':>9}"
          f"{'p99 ms':>9}")
    for action in sorted(lat):
        n = len(lat[action])
        ok = outcomes[(action, "ok")]
        row = {"count": n, "ok": ok, "rate_limited": outcomes[(action, "rate_limited")],
               "busy": outcomes[(action, "busy")], "errors": outcomes[(action, "error")],
               "p50_ms": round(pct(lat[action], 50), 1), "p95_ms": round(pct(lat[action], 95), 1),
               "p99_ms": round(pct(lat[action], 99), 1)}
        report["actions"][action] = row
        total += n
        total_ok += ok
        print(f"{action:<12}{n:>8}{ok:>8}{row['rate_limited']:>9}{row['busy']:>7}{row['errors']:>8}"
              f"{row['p50_ms']:>9}{row['p95_ms']:>9}{row['p99_ms']:>9}")
    report["throughput_per_s"] = round(total / elapsed, 2)
    report["errors"] = sum(r["errors"] for r in report["actions"].values())
    print(f"\nThroughput: {report['throughput_per_s']} actions/s · simulated LLM calls: {llm.calls} · "
          f"errors: {report['errors']} · guard: {report['guard']}")
    return report


def run_http(args) -> dict:
    import requests

    from urllib.parse import urlsplit
    target = urlsplit(args.url)
    if target.scheme != "http" or target.hostname not in ("127.0.0.1", "localhost", "::1") or target.username:
        raise ValueError("HTTP load tests require a loopback server.")
    base = args.url.rstrip("/")
    paths = ["/_stcore/health", "/"]
    lat: list[float] = []
    codes: Counter = Counter()
    lock = threading.Lock()
    stop = time.time() + args.duration

    def worker(i: int) -> None:
        s = requests.Session()
        while time.time() < stop:
            path = paths[i % len(paths)] if args.mixed else paths[0]
            t0 = time.perf_counter()
            try:
                r = s.get(base + path, timeout=30, allow_redirects=False)
                code = r.status_code
            except Exception as e:
                code = type(e).__name__
            with lock:
                lat.append((time.perf_counter() - t0) * 1000)
                codes[code] += 1

    t0 = time.time()
    threads = [threading.Thread(target=worker, args=(i,)) for i in range(args.users)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.time() - t0
    ok = codes.get(200, 0)
    report = {"mode": "http", "url": base, "connections": args.users, "seconds": round(elapsed, 1),
              "requests": len(lat), "rps": round(len(lat) / elapsed, 1), "ok": ok, "codes": dict(codes),
              "p50_ms": round(pct(lat, 50), 1), "p95_ms": round(pct(lat, 95), 1), "p99_ms": round(pct(lat, 99), 1),
              "mean_ms": round(statistics.fmean(lat), 1) if lat else 0.0}
    print(json.dumps(report, indent=2))
    return report


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--mode", choices=["service", "http"], default="service")
    p.add_argument("--users", type=int, default=50, help="concurrent visitors / connections")
    p.add_argument("--duration", type=float, default=30, help="seconds")
    p.add_argument("--url", default="http://localhost:8501", help="http mode: loopback URL")
    p.add_argument("--mixed", action="store_true", help="http mode: also fetch the page shell")
    p.add_argument("--llm-latency", type=float, default=1.5, help="service mode: simulated LLM seconds per call")
    p.add_argument("--provider-slots", type=int, default=8, help="service mode: concurrent calls the provider allows")
    p.add_argument("--think", type=float, nargs=2, default=(0.5, 2.0), help="pause between a visitor's actions")
    p.add_argument("--embedding", default="hashing", help="hashing (offline) or a sentence-transformers model")
    p.add_argument("--reranker", default="lexical")
    p.add_argument("--nli", default="lexical")
    p.add_argument("--w-ask", type=float, default=3)
    p.add_argument("--w-repeat", type=float, default=3)
    p.add_argument("--w-browse", type=float, default=4)
    p.add_argument("--w-report", type=float, default=1)
    p.add_argument("--w-upload", type=float, default=0.3)
    p.add_argument("--json", help="write the report to this file")
    p.add_argument("--verbose", action="store_true")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    report = run_service(args) if args.mode == "service" else run_http(args)
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=2))
    return 1 if report.get("errors") else 0


if __name__ == "__main__":
    raise SystemExit(main())
