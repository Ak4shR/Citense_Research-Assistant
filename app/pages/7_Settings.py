"""Settings: models, retrieval, chunking, guardrails."""
from __future__ import annotations

import streamlit as st

from citense.config import Settings
from ui import get_app, health_table, page

page("Settings", "⚙️")
app = get_app()
st.title("⚙️ Settings")
s = app.settings

PRESETS = {
    "Ollama (local Llama 3)": ("ollama", "llama3.1:8b", "http://localhost:11434"),
    "Groq (hosted Llama 3, API key)": ("openai_compatible", "llama-3.1-8b-instant", "https://api.groq.com/openai/v1"),
    "LM Studio (local)": ("openai_compatible", "local-model", "http://localhost:1234/v1"),
    "OpenAI-compatible (custom)": ("openai_compatible", s.llm_model, s.llm_base_url),
    "No LLM (extractive answers)": ("extractive", "none", ""),
}

st.subheader("🧠 Language model")
current = next((k for k, v in PRESETS.items() if v[0] == s.llm_provider and v[2] == s.llm_base_url),
                   "OpenAI-compatible (custom)" if s.llm_provider == "openai_compatible" else
                   "No LLM (extractive answers)" if s.llm_provider == "extractive" else "Ollama (local Llama 3)")
preset = st.selectbox("Provider preset", list(PRESETS), index=list(PRESETS).index(current))
p_provider, p_model, p_url = PRESETS[preset]
same = preset == current

with st.form("settings"):
    c1, c2 = st.columns(2)
    model = c1.text_input("Model", value=s.llm_model if same else p_model, key=f"model_{preset}",
                          help="Ollama: llama3.1:8b (quality) or llama3.2:3b (faster). Groq: llama-3.1-8b-instant")
    base_url = c2.text_input("Base URL", value=s.llm_base_url if same else p_url, key=f"url_{preset}")
    api_key = st.text_input("API key (OpenAI-compatible only; kept in memory, use .env to persist)",
                            value=s.llm_api_key, type="password")
    c1, c2, c3 = st.columns(3)
    temperature = c1.slider("Temperature", 0.0, 1.0, float(s.temperature), 0.05)
    max_tokens = c2.number_input("Max answer tokens", 64, 8192, s.max_tokens, 64)
    timeout = c3.number_input("Request timeout (s)", 5, 1200, s.request_timeout)

    st.subheader("🔎 Retrieval")
    c1, c2 = st.columns(2)
    embedding = c1.text_input("Embedding model", s.embedding_model,
                              help="sentence-transformers id, e.g. BAAI/bge-small-en-v1.5, BAAI/bge-base-en-v1.5, "
                                   "or 'hashing' for the offline fallback. Changing it re-embeds the library.")
    reranker = c2.text_input("Reranker model", s.reranker_model,
                             help="cross-encoder id, 'lexical' (no download) or 'none'")
    c1, c2, c3, c4 = st.columns(4)
    mode = c1.selectbox("Default mode", ["hybrid", "dense", "bm25"], index=["hybrid", "dense", "bm25"].index(s.retrieval_mode))
    top_k = c2.number_input("Top-k context chunks", 1, 30, s.top_k)
    candidates = c3.number_input("Candidates per retriever", 5, 200, s.candidates_per_retriever)
    rerank_n = c4.number_input("Rerank top-N", 1, 200, s.rerank_top_n)
    c1, c2, c3, c4 = st.columns(4)
    use_rr = c1.toggle("Use reranker", s.use_reranker)
    rrf_k = c2.number_input("RRF k", 1, 1000, s.rrf_k)
    dw = c3.number_input("Dense weight", 0.0, 5.0, float(s.dense_weight), 0.1)
    bw = c4.number_input("BM25 weight", 0.0, 5.0, float(s.bm25_weight), 0.1)

    st.subheader("🔁 Query transformation & generation")
    c1, c2, c3, c4 = st.columns(4)
    use_rw = c1.toggle("Query rewriting", s.use_query_rewriting)
    n_rw = c2.number_input("Rewrites", 1, 6, s.n_query_rewrites)
    use_hyde = c3.toggle("HyDE", s.use_hyde)
    use_lc = c4.toggle("LangChain chain", s.use_langchain, help="Generate through a LangChain LCEL chain.")

    st.subheader("✂️ Chunking")
    c1, c2, c3 = st.columns(3)
    chunk_size = c1.number_input("Chunk size (words)", 50, 2000, s.chunk_size, 10)
    overlap = c2.number_input("Overlap (words)", 0, 500, s.chunk_overlap, 5)
    drop_refs = c3.toggle("Skip References section", s.drop_references)

    st.subheader("🛡️ Hallucination guardrails & tracing")
    c1, c2, c3 = st.columns(3)
    min_faith = c1.slider("Flag answers below faithfulness", 0.0, 1.0, float(s.min_faithfulness), 0.05)
    support = c2.slider("Lexical support threshold", 0.0, 1.0, float(s.support_threshold), 0.05)
    entail = c3.slider("NLI entailment threshold", 0.0, 1.0, float(s.entailment_threshold), 0.05)
    c1, c2, c3, c4 = st.columns(4)
    nli_model = c1.text_input("NLI model", s.nli_model, help="cross-encoder NLI model id, 'lexical' or 'none'")
    strict = c2.toggle("Strict mode", s.strict_mode, help="Remove unverified sentences instead of only flagging them.")
    min_rr = c3.number_input("Refuse below rerank score", 0.0, 1.0, float(s.min_rerank_score), 0.01)
    tracing = c4.toggle("Write traces", s.enable_tracing)

    submitted = st.form_submit_button("💾 Save settings", type="primary")

if submitted:
    try:
        new = Settings(
            workspace=s.workspace, llm_provider=p_provider, llm_model=model, llm_base_url=base_url, llm_api_key=api_key,
            temperature=temperature, max_tokens=int(max_tokens), request_timeout=int(timeout),
            embedding_model=embedding.strip(), reranker_model=reranker.strip(), retrieval_mode=mode, top_k=int(top_k),
            candidates_per_retriever=int(candidates), rerank_top_n=int(rerank_n), use_reranker=use_rr,
            rrf_k=int(rrf_k), dense_weight=dw, bm25_weight=bw, chunk_size=int(chunk_size),
            chunk_overlap=int(overlap), drop_references=drop_refs, min_faithfulness=min_faith,
            support_threshold=support, enable_tracing=tracing, langsmith_project=s.langsmith_project,
            min_relevance=s.min_relevance, use_query_rewriting=use_rw, n_query_rewrites=int(n_rw), use_hyde=use_hyde,
            use_langchain=use_lc, nli_model=nli_model.strip() or "lexical", entailment_threshold=entail,
            strict_mode=strict, min_rerank_score=float(min_rr),
        )
        with st.spinner("Applying settings (models may need to load)…"):
            changed = app.apply_settings(new)
        st.success("Saved. " + (f"Rebuilt: {', '.join(changed)}" if changed else "No component changes."))
    except Exception as e:
        st.error(f"Invalid settings: {e}")

st.divider()
c1, c2 = st.columns(2)
with c1:
    st.subheader("Status")
    health_table(app)
    if st.button("Test LLM connection"):
        ok, msg = app.llm.health()
        (st.success if ok else st.error)(msg)
with c2:
    st.subheader("Maintenance")
    st.caption(f"Workspace folder: `{app.settings.workspace}`")
    if st.button("Clear question history"):
        with app.db.connect() as con:
            con.execute("DELETE FROM qa_history")
        st.success("History cleared.")
    if st.button("Reload app (clear caches)"):
        st.cache_resource.clear()
        st.rerun()
