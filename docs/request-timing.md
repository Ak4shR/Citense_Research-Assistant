# API timing

Every handled HTTP response has a server-generated X-Request-ID. Search the platform logs for this ID to correlate a user report. The application emits one JSON timing record per request. Client-supplied identifiers are ignored.

Group by route template and status. Count stream_error separately because SSE may send a successful HTTP header before the operation fails. Incomplete streams are marked incomplete. Use response_ms for the last body send, headers_ms for time to headers, and total_ms for the entire ASGI call including any in-process background work. These are server-side durations. They exclude browser transfer, queueing before the function starts and rendering.

Successful Ask responses include stages_ms with available routing, rewrite, retrieval, generation and verification measurements. Missing stages are unknown, not zero. No prompt, answer, PDF, caller ID, token, IP, request path or query string is required. These guarantees apply to this timing record only. Platform access logs are configured separately.

For endpoint percentiles use a representative window of ordinary traffic, separate cached and generated work where supported, and report sample counts. Do not send load against production to populate this series.

## Ask latency

Pipe one sanitized JSON object per line into `python -m scripts.ask_percentiles`. Keep only route template, status, first_request, numeric timings and stream outcome flags. Split first-request records from warm traffic before computing percentiles. The command includes completed paper responses with local verification, including refusals. For builds with shortcut paths, separate prepared (reviewed demo hit) and author_lookup (direct caveat match) records from ordinary answers. Prepared work is included in route time. Count errors separately. Missing measurements stay absent.

- checked_ms measures time to the first checked token event queued for streaming. Browser buffering and rendering are separate. generate_first measures the first nonempty private model fragment inside generate.
- query_transform includes rewrite and hyde. retrieve_search includes the numbered RPCs when available with the concurrent search change. Do not add those durations together. judge measures the hosted verdict stage including fallback handling. verify measures subsequent local checks. save measures the final writes. Earlier builds omitted the judge from verify and dropped cloud search and embedding timings.
- first_request flags the first HTTP request in the process. It excludes platform queueing and module imports. Use host observations for actual cold start. Never infer that overhead from first_request alone.

Reproduce the serial sensitivity check with `python -m scripts.ask_benchmark`. It uses local fixtures with 25 ms per generation call, 15 ms per search and two private fragments delayed by 15 and 25 ms. The scripted provider opts into overlapping planning when that optimization is installed. It neither queries nor models production traffic.
