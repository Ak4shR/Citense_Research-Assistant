"""Read sanitized JSONL request records on stdin. Only print numeric aggregates."""
import json
import math
import statistics
import sys
from collections import defaultdict

from citense.cloud.timing import STAGES


def summarize(lines):
    samples = defaultdict(list)
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if not isinstance(r, dict) or r.get("route") != "/v1/ask" or r.get("status") != 200:
            continue
        if r.get("stream_error") or r.get("incomplete"):
            continue
        stages = r.get("stages_ms")
        if not isinstance(stages, dict) or not {"verify", "prepared"}.intersection(stages):
            continue
        for key in STAGES | {"checked_ms", "response_ms", "total_ms", "headers_ms", "dispatch_ms", "worker_ms", "worker_queue_ms",
                             "queue_ms", "send_ms", "db_ms", "db_wait_ms", "first_verified_ms"}:
            v = (stages if key in STAGES else r).get(key)
            if type(v) in (float, int) and 0 <= v < 1e9:
                samples[key].append(v)
    for key, values in sorted(samples.items()):
        values.sort()
        n = len(values)
        yield key, n, round(statistics.median(values), 2), values[math.ceil(.95 * n) - 1]


if __name__ == "__main__":
    print("metric n p50_ms p95_ms")
    for row in summarize(sys.stdin):
        print(*row)
