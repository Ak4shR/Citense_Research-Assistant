"""Library: add papers (upload / arXiv / paste) and manage the corpus."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from ui import empty_state, get_app, page, stretch

page("Library", "📁", subtitle="Upload PDFs, import papers from arXiv and manage what Citense can cite.", eyebrow="Workspace")
app = get_app()

tab_up, tab_arxiv, tab_text, tab_manage = st.tabs(["Upload", "arXiv", "Paste text", "Manage"])

# ------------------------------------------------------------------ upload
with tab_up:
    st.markdown("Upload research papers as **PDF**, **.txt** or **.md**. Duplicates are detected automatically.")
    files = st.file_uploader("Papers", type=["pdf", "txt", "md"], accept_multiple_files=True)
    tags = st.text_input("Tags (comma separated, optional)", key="upload_tags")
    if st.button("Add to library", type="primary", disabled=not files):
        tag_list = [t.strip() for t in tags.split(",") if t.strip()]
        bar = st.progress(0.0)
        added, skipped, failed = [], [], []
        for i, f in enumerate(files or []):
            bar.progress(i / len(files), text=f"Processing {f.name}")
            try:
                doc, new = app.ingest_bytes(f.getvalue(), f.name, tags=tag_list, refresh=False)
                (added if new else skipped).append(doc.title)
            except Exception as e:  # show every failure, keep going
                failed.append(f"{f.name}: {e}")
        bar.progress(1.0, text="Building index…")
        app.retriever.refresh()
        bar.empty()
        if added:
            st.success(f"Added {len(added)} paper(s): " + "; ".join(added))
        if skipped:
            st.info(f"Already in library: {'; '.join(skipped)}")
        for f in failed:
            st.error(f)

# ------------------------------------------------------------------ arXiv
with tab_arxiv:
    st.markdown("Search arXiv and import papers directly (PDFs are downloaded and indexed).")
    c1, c2 = st.columns([4, 1])
    q = c1.text_input("Query", placeholder='e.g. retrieval augmented generation citation  ·  ti:"hybrid retrieval"')
    n = c2.number_input("Max results", 1, 50, 8)
    if st.button("Search arXiv", disabled=not q):
        try:
            with st.spinner("Searching arXiv…"):
                st.session_state["arxiv_results"] = app.search_arxiv(q, int(n))
        except Exception as e:
            st.error(f"arXiv search failed: {e}")
    results = st.session_state.get("arxiv_results", [])
    if results:
        chosen = []
        for i, p in enumerate(results):
            with st.container(border=True):
                pick = st.checkbox(f"**{p.title}**", key=f"ax_{p.arxiv_id}")
                st.caption(f"{', '.join(p.authors[:4])}{' et al.' if len(p.authors) > 4 else ''} · {p.year} · "
                           f"[{p.arxiv_id}]({p.abs_url}) · {', '.join(p.categories[:3])}")
                st.markdown(f"<span class='muted'>{p.summary[:400]}…</span>", unsafe_allow_html=True)
                if pick:
                    chosen.append(p)
        if st.button(f"Import {len(chosen)} selected", type="primary", disabled=not chosen):
            bar = st.progress(0.0)
            for i, p in enumerate(chosen):
                bar.progress(i / len(chosen), text=f"Downloading {p.arxiv_id}")
                try:
                    doc, new = app.ingest_arxiv(p, refresh=False)
                    st.write(("added " if new else "exists ") + doc.title)
                except Exception as e:
                    st.error(f"{p.arxiv_id}: {e}")
            app.retriever.refresh()
            bar.empty()

# ------------------------------------------------------------------ paste text
with tab_text:
    title = st.text_input("Title")
    year = st.number_input("Year", 1900, 2100, 2024)
    body = st.text_area("Text (markdown headings like '## Results' improve section detection)", height=260)
    if st.button("Add text", disabled=not (title and len(body.split()) > 20)):
        doc, new = app.ingest_text(body, title=title, year=int(year))
        st.success(f"Added: {doc.title}" if new else "This text is already in the library.")

# ------------------------------------------------------------------ manage
with tab_manage:
    docs = app.documents()
    if not docs:
        empty_state("No papers yet", "Upload PDFs or import from arXiv above to get started.", icon="library_add")
        if st.button("Load demo library"):
            app.ingest_samples()
            st.rerun()
    else:
        df = pd.DataFrame([{"title": d.title, "year": d.year, "authors": ", ".join(d.authors[:3]),
                            "chunks": d.n_chunks, "pages": d.n_pages, "source": d.source,
                            "tags": ", ".join(d.tags), "added": d.added_at[:10], "id": d.doc_id} for d in docs])
        st.dataframe(df, hide_index=True, **stretch(st.dataframe))
        labels = {d.doc_id: f"{d.title[:80]} ({d.year or 'n.d.'})" for d in docs}
        sel = st.selectbox("Select a paper", list(labels), format_func=lambda k: labels[k])
        if sel:
            doc = app.db.get_document(sel)
            c1, c2, c3 = st.columns(3)
            with c1:
                if doc and doc.abstract:
                    with st.popover("Abstract"):
                        st.write(doc.abstract)
            with c2:
                fp = app.db.get_file_path(sel)
                if fp:
                    try:
                        with open(fp, "rb") as fh:
                            st.download_button("Download PDF", fh.read(), file_name=f"{sel}.pdf",
                                               mime="application/pdf")
                    except OSError:
                        st.caption("PDF file missing")
            with c3:
                if st.button("Delete paper", type="secondary"):
                    st.session_state["confirm_delete"] = sel
            if st.session_state.get("confirm_delete") == sel:
                st.warning("Delete this paper, its chunks and extracted data? This cannot be undone.")
                if st.button("Yes, delete permanently", type="primary"):
                    app.delete_document(sel)
                    st.session_state.pop("confirm_delete", None)
                    st.rerun()
            with st.expander("View chunks"):
                for c in app.db.list_chunks(sel):
                    st.markdown(f"**#{c.index}** · p.{c.page} · _{c.section or '—'}_ · {len(c.text.split())} words")
                    st.text(c.text[:1200])
        st.divider()
        st.markdown("**Re-index library** – re-chunk and re-embed all papers using the current Settings "
                    "(needed after changing chunk size or the embedding model).")
        if st.button("Re-index library"):
            bar = st.progress(0.0)
            n_chunks = app.reindex(lambda f, label: bar.progress(min(f, 1.0), text=label[:60]))
            bar.empty()
            st.success(f"Re-indexed {n_chunks} chunks.")
