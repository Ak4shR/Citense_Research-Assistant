# API timing

Every handled HTTP response has a server-generated X-Request-ID. Search the platform logs for this ID to correlate a user report. The application emits one JSON timing record per request. Client-supplied identifiers are ignored.

Group by route template and status. Count stream_error separately because SSE may send a successful HTTP header before the operation fails. Incomplete streams are marked incomplete. Use response_ms for the last body send, headers_ms for time to headers, and total_ms for the entire ASGI call including any in-process background work. These are server-side durations. They exclude browser transfer, queueing before the function starts and rendering.

Successful Ask responses include stages_ms with available routing, rewrite, retrieval, generation and verification measurements. Missing stages are unknown, not zero. No prompt, answer, PDF, caller ID, token, IP, request path or query string is required. These guarantees apply to this timing record only. Platform access logs are configured separately.

For endpoint percentiles use a representative window of ordinary traffic, separate cached and generated work where supported, and report sample counts. Do not send load against production to populate this series.
