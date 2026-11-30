"""Command-line interface.

Examples::

    citense configure                    # connect the AI service (one-time, saved to .env)
    citense doctor                       # check which components are available
    citense samples                      # load the bundled demo corpus
    citense ingest path/to/papers/       # add PDFs / .txt / .md (folders are scanned)
    citense arxiv "hybrid retrieval reranking" --max 3 --download
    citense ask "Does reranking improve faithfulness?"
    citense extract --all
    citense compare --metric "exact match"
    citense eval --answers
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from .config import load_settings


def _app(args):
    from .service import Citense

    overrides = {}
    if getattr(args, "provider", None):
        overrides["llm_provider"] = args.provider
    if getattr(args, "model", None):
        overrides["llm_model"] = args.model
    if getattr(args, "embedding", None):
        overrides["embedding_model"] = args.embedding
    if getattr(args, "no_rerank", False):
        overrides["use_reranker"] = False
    settings = load_settings(args.workspace, **overrides)
    return Citense(settings)


def _progress(frac: float, label: str = "") -> None:
    bar = "#" * int(frac * 30)
    sys.stderr.write(f"\r[{bar:<30}] {frac * 100:5.1f}% {label[:40]:<40}")
    if frac >= 1:
        sys.stderr.write("\n")
    sys.stderr.flush()


def cmd_doctor(args) -> int:
    app = _app(args)
    print(f"Workspace: {app.settings.workspace}")
    for name, (ok, msg) in app.health().items():
        print(f"  [{'OK ' if ok else '-- '}] {name:<13} {msg}")
    print(f"  Library: {app.db.stats()}")
    return 0


def cmd_warm(args) -> int:
    """Pre-generate reports (and comparisons of every pair) for the shared library, so a public deployment's demo
    is instant for visitors and spends no AI quota per visit. Safe to re-run: finished results are skipped."""
    from itertools import combinations

    app = _app(args)
    if args.samples and not app.db.count_documents([""]):
        app.ingest_samples()
    docs = app.db.list_documents([""])
    if not docs:
        print("The shared library is empty. Add papers first (citense samples).")
        return 1
    failed = 0
    for i, d in enumerate(docs, 1):
        cached = app.cached_report(d.doc_id) is not None
        print(f"[{i}/{len(docs)}] report {'(cached) ' if cached else ''}{d.title[:70]}", flush=True)
        if cached and not args.refresh:
            continue
        try:
            app.paper_report(d.doc_id, refresh=args.refresh)
        except Exception as e:
            failed += 1
            print(f"    failed: {e}")
    if args.pairs:
        pairs = list(combinations([d.doc_id for d in docs], 2))[: args.pairs]
        for i, pair in enumerate(pairs, 1):
            print(f"[{i}/{len(pairs)}] comparison {' vs '.join(p[:8] for p in pair)}", flush=True)
            try:
                app.compare_papers(list(pair), refresh=args.refresh)
            except Exception as e:
                failed += 1
                print(f"    failed: {e}")
    print("Done." + (f" {failed} failed." if failed else ""))
    return 1 if failed else 0


def cmd_samples(args) -> int:
    app = _app(args)
    rep = app.ingest_samples(_progress)
    print(f"added={len(rep['added'])} skipped={len(rep['skipped'])} failed={len(rep['failed'])}")
    for f in rep["failed"]:
        print("  failed:", f)
    return 0 if not rep["failed"] else 1


def cmd_ingest(args) -> int:
    app = _app(args)
    files: list[Path] = []
    for p in map(Path, args.paths):
        if p.is_dir():
            pattern = "**/*" if args.recursive else "*"
            files += [f for f in p.glob(pattern) if f.suffix.lower() in {".pdf", ".txt", ".md"}]
        elif p.exists():
            files.append(p)
        else:
            print(f"not found: {p}", file=sys.stderr)
    if not files:
        print("No supported files found.")
        return 1
    rep = app.ingest_many(files, _progress)
    print(json.dumps(rep, indent=2))
    return 0


def cmd_arxiv(args) -> int:
    app = _app(args)
    papers = app.search_arxiv(args.query, args.max)
    for i, p in enumerate(papers, 1):
        print(f"{i:>2}. [{p.arxiv_id}] {p.title} ({p.year})")
    if args.download:
        for p in papers:
            doc, new = app.ingest_arxiv(p, refresh=False)
            print(("added   " if new else "exists  ") + doc.title)
        app.retriever.refresh()
    return 0


def cmd_list(args) -> int:
    app = _app(args)
    for d in app.documents():
        print(f"{d.doc_id}  {d.year or '----'}  {d.n_chunks:>4} chunks  {d.title[:80]}")
    return 0


def cmd_delete(args) -> int:
    app = _app(args)
    ok = app.delete_document(args.doc_id)
    print("deleted" if ok else "not found")
    return 0 if ok else 1


def cmd_ask(args) -> int:
    app = _app(args)
    ans = app.ask(args.question)
    if args.json:
        print(ans.model_dump_json(indent=2, exclude={"contexts"}))
        return 0
    print(f"\n{ans.answer}\n")
    print(f"status={ans.status}  faithfulness={ans.faithfulness:.2f}  coverage={ans.citation_coverage:.2f}  "
          f"model={ans.model}")
    for c in ans.citations:
        print(f"  [{c.marker}] {c.title} ({c.year or 'n.d.'}), p.{c.page} {('- ' + c.section) if c.section else ''}")
    for w in ans.warnings:
        print(f"  ! {w}")
    return 0


def cmd_review(args) -> int:
    app = _app(args)
    review = app.literature_review(args.topic, max_sections=args.sections, max_rounds=args.rounds,
                                   progress=lambda label, f: _progress(f, label))
    if args.out:
        Path(args.out).write_text(review.report_markdown, encoding="utf-8")
        print(f"Saved -> {args.out}")
    print(review.report_markdown)
    print(f"faithfulness={review.overall_faithfulness:.2f} papers={review.papers_cited} rounds={review.rounds} "
          f"backend={review.backend}")
    for st in review.steps:
        print(f"  {st.agent:<13} {st.action:<9} {st.ms:>8.0f} ms  {st.detail[:90]}")
    return 0


def cmd_insights(args) -> int:
    from .analysis.insights import compute_insights

    app = _app(args)
    ins = compute_insights(app, n_topics=args.topics)
    print(f"Papers: {ins.n_papers}  topics: {len(ins.topics)}  clusters: {ins.n_clusters} "
          f"(silhouette {ins.silhouette:.2f})")
    for t in ins.topics:
        print(f"  Topic {t.topic_id + 1}: {', '.join(t.terms[:8])}  ({t.n_papers} papers)")
    if not ins.keyword_trends.empty:
        print("\nRising terms:", ", ".join(ins.rising_terms[:8]))
    return 0


def cmd_extract(args) -> int:
    app = _app(args)
    if args.all:
        exs = app.extract_all(only_missing=not args.force, use_llm=not args.no_llm, progress=_progress)
    else:
        exs = [app.extract(args.doc_id, use_llm=not args.no_llm)]
    for ex in exs:
        print(f"- {ex.title[:70]}: {len(ex.results)} results ({ex.extractor})")
    return 0


def cmd_compare(args) -> int:
    from .analysis.compare import leaderboard
    from .analysis.stats import describe_by, trend_test

    app = _app(args)
    df = app.results_df()
    if df.empty:
        print("No extracted results yet. Run: citense extract --all")
        return 1
    metrics = df["metric"].value_counts()
    metric = args.metric or metrics.index[0]
    print(f"Metrics available: {dict(metrics)}\n\n== Leaderboard: {metric} ==")
    print(leaderboard(df, metric).to_string())
    print(f"\n== By method ==\n{describe_by(df, 'method', metric).to_string(index=False)}")
    tr = trend_test(df, metric)
    if tr:
        print(f"\n== Trend ==\n{tr.interpretation}")
    return 0


def cmd_eval(args) -> int:
    from .evaluation.runner import default_ablation, evaluate_answers, evaluate_retrieval, load_eval_set, save_report
    from .rag.pipeline import retrieval_config_from
    from .service import SAMPLE_DIR

    app = _app(args)
    path = Path(args.set) if args.set else SAMPLE_DIR / "eval_set.jsonl"
    examples = load_eval_set(path)
    summary, per_q = evaluate_retrieval(app.retriever, examples, default_ablation(retrieval_config_from(app.settings)),
                                        k=args.k)
    print(f"Retrieval ablation on {len(examples)} questions ({path.name}):\n{summary.to_string(index=False)}")
    payload = {"retrieval_summary": summary, "retrieval_per_question": per_q}
    if args.hallucination:
        from .evaluation.runner import evaluate_hallucination

        hs, hq = evaluate_hallucination(app.pipeline, examples)
        print("\nHallucination benchmark:\n" + hs.to_string(index=False))
        payload.update({"hallucination_summary": hs, "hallucination_rows": hq})
    if args.answers:
        s, df = evaluate_answers(app.pipeline, examples, app.embedder)
        print("\nAnswer quality:", json.dumps(s, indent=2))
        payload.update({"answer_summary": s, "answers": df})
    out = save_report(app.settings.eval_dir, "cli-eval", payload)
    print(f"\nSaved report -> {out}")
    return 0


# ----------------------------------------------------------------------------- configure
SERVICES = {
    # name: (label, model, base url, needs account id, where to get credentials, role)
    # role "primary" sets the main provider; role "fallback" adds a fail-over key without touching the primary.
    "cloudflare": ("Cloudflare Workers AI - Llama 3.3 70B (free daily quota)", "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
                   "https://api.cloudflare.com/client/v4/accounts/{ACCOUNT_ID}/ai/v1", True,
                   "dash.cloudflare.com -> AI -> Workers AI -> 'Use REST API' (Account ID + API token)", "primary"),
    "groq": ("Groq - fallback (free plan)", "openai/gpt-oss-120b", "https://api.groq.com/openai/v1", False,
             "https://console.groq.com/keys", "fallback"),
    "gemini": ("Google Gemini - fallback (free tier)", "gemini-3.8-flash",
               "https://generativelanguage.googleapis.com/v1beta/openai", False,
               "https://aistudio.google.com/apikey", "fallback"),
    "openrouter": ("OpenRouter (primary)", "google/gemma-4-31b-it:free", "https://openrouter.ai/api/v1", False,
                   "https://openrouter.ai/keys", "primary"),
    "none": ("No AI service (answers are quoted evidence)", "none", "", False, "", "primary"),
}
FALLBACK_ENV = {"groq": ("CITENSE_GROQ_API_KEY", "CITENSE_GROQ_MODEL"),
                "gemini": ("CITENSE_GEMINI_API_KEY", "CITENSE_GEMINI_MODEL")}


def default_env_path() -> Path:
    return Path(__file__).resolve().parent.parent / ".env"


def cmd_configure(args) -> int:
    """Connect an AI service; credentials are written to the project's .env (git-ignored).
    Run it again with --service groq / gemini to add free fail-over providers."""
    import getpass

    from .envfile import update_env
    from .llm.clients import OpenAICompatibleClient

    interactive = sys.stdin.isatty() and not args.yes
    service = args.service
    if not service:
        if interactive:
            names = list(SERVICES)
            print("Which AI service do you want to connect?")
            for i, n in enumerate(names, 1):
                print(f"  {i}. {SERVICES[n][0]}")
            choice = input("Choose [1]: ").strip() or "1"
            service = names[int(choice) - 1] if choice.isdigit() and 1 <= int(choice) <= len(names) else choice
        else:
            service = "cloudflare"
    if service not in SERVICES:
        print(f"Unknown service '{service}'. Choose one of: {', '.join(SERVICES)}", file=sys.stderr)
        return 2
    label, model, url, needs_account, where, role = SERVICES[service]
    model = args.model_id or model
    if service == "none":
        env = {"CITENSE_LLM_PROVIDER": "extractive"}
    else:
        account, token = args.account_id or "", args.token or ""
        if where and interactive and (not token or (needs_account and not account)):
            print(f"\nGet your credentials at: {where}")
        if needs_account and not account and interactive:
            account = input("Account ID: ").strip()
        if not token and interactive:
            token = getpass.getpass("API key (input hidden): ").strip()
        if (needs_account and not account) or not token:
            print("Missing credentials: pass --token" + (" and --account-id" if needs_account else "") +
                  " or run interactively.", file=sys.stderr)
            return 2
        if role == "fallback":
            key_var, model_var = FALLBACK_ENV[service]
            env = {key_var: token, model_var: model}
        else:
            env = {"CITENSE_LLM_PROVIDER": "openai_compatible", "CITENSE_LLM_MODEL": model,
                   "CITENSE_LLM_BASE_URL": url, "CITENSE_LLM_API_KEY": token}
            if needs_account:
                env["CITENSE_LLM_ACCOUNT_ID"] = account
    path = Path(args.env_file) if args.env_file else default_env_path()
    update_env(path, env, set_process_env=False)
    print(f"Saved {label} settings to {path}")
    if service == "none" or args.no_test:
        return 0
    endpoint = url.replace("{ACCOUNT_ID}", account)
    ok, msg = OpenAICompatibleClient(model, endpoint, token).health()
    print(("Connection OK: " if ok else "Connection test failed: ") + msg)
    if ok:
        print("Restart the app (bash run.sh) to use it.")
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="citense", description="Citense research copilot CLI")
    p.add_argument("--workspace", help="workspace folder (default: ./workspace)")
    p.add_argument("--provider", choices=["openai_compatible", "extractive"])
    p.add_argument("--model", help="LLM model id, e.g. @cf/meta/llama-3.3-70b-instruct-fp8-fast")
    p.add_argument("--embedding", help="embedding model, e.g. BAAI/bge-small-en-v1.5 or hashing")
    p.add_argument("--no-rerank", action="store_true")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("configure", help="connect the AI service (saved to .env)")
    s.add_argument("--service", choices=list(SERVICES), help="AI service (default: cloudflare; groq/gemini add fail-over keys)")
    s.add_argument("--account-id", dest="account_id", help="Cloudflare account ID")
    s.add_argument("--token", help="API token / key (prompted securely if omitted)")
    s.add_argument("--model-id", dest="model_id", help="override the model id")
    s.add_argument("--env-file", dest="env_file", help="path of the .env file (default: project .env)")
    s.add_argument("--no-test", dest="no_test", action="store_true", help="skip the connection test")
    s.add_argument("-y", "--yes", action="store_true", help="non-interactive")
    s.set_defaults(fn=cmd_configure)
    sub.add_parser("doctor", help="check installation").set_defaults(fn=cmd_doctor)
    sub.add_parser("samples", help="ingest bundled demo papers").set_defaults(fn=cmd_samples)
    s = sub.add_parser("warm", help="pre-generate reports/comparisons for the shared library (before going public)")
    s.add_argument("--pairs", type=int, default=0, help="also compare up to N pairs of papers")
    s.add_argument("--refresh", action="store_true", help="regenerate even if saved")
    s.add_argument("--samples", action="store_true", help="load the demo library first if it is empty")
    s.set_defaults(fn=cmd_warm)
    s = sub.add_parser("ingest", help="ingest files or folders")
    s.add_argument("paths", nargs="+")
    s.add_argument("-r", "--recursive", action="store_true")
    s.set_defaults(fn=cmd_ingest)
    s = sub.add_parser("arxiv", help="search (and optionally download) arXiv papers")
    s.add_argument("query")
    s.add_argument("--max", type=int, default=5)
    s.add_argument("--download", action="store_true")
    s.set_defaults(fn=cmd_arxiv)
    sub.add_parser("list", help="list documents").set_defaults(fn=cmd_list)
    s = sub.add_parser("delete", help="delete a document")
    s.add_argument("doc_id")
    s.set_defaults(fn=cmd_delete)
    s = sub.add_parser("ask", help="ask a question")
    s.add_argument("question")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_ask)
    s = sub.add_parser("review", help="multi-agent cited literature review on a topic")
    s.add_argument("topic")
    s.add_argument("--sections", type=int, default=4)
    s.add_argument("--rounds", type=int, default=2, help="max fact-check/retry rounds")
    s.add_argument("--out", help="save the markdown report to this file")
    s.set_defaults(fn=cmd_review)
    s = sub.add_parser("insights", help="topic modelling, clustering and trends over the library")
    s.add_argument("--topics", type=int, default=0, help="number of topics (0 = choose automatically)")
    s.set_defaults(fn=cmd_insights)
    s = sub.add_parser("extract", help="extract structured study data")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--all", action="store_true")
    g.add_argument("--doc-id", dest="doc_id")
    s.add_argument("--force", action="store_true", help="re-extract already extracted papers")
    s.add_argument("--no-llm", action="store_true", help="rule-based extraction only")
    s.set_defaults(fn=cmd_extract)
    s = sub.add_parser("compare", help="print leaderboard + stats")
    s.add_argument("--metric")
    s.set_defaults(fn=cmd_compare)
    s = sub.add_parser("eval", help="run evaluation")
    s.add_argument("--set", help="eval set (.jsonl/.json); default: bundled sample set")
    s.add_argument("--k", type=int, default=5)
    s.add_argument("--answers", action="store_true", help="also evaluate end-to-end answers")
    s.add_argument("--hallucination", action="store_true",
                   help="compare LLM-only vs RAG vs RAG+verification (needs a generative LLM)")
    s.set_defaults(fn=cmd_eval)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(levelname)s %(message)s")
    return int(args.fn(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
