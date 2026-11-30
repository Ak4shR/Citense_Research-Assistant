"""Library: add papers (upload / arXiv / paste) and manage the corpus."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from ui import _ttl_text, demo_mode, empty_state, get_app, page, public_mode, stretch

page("Library", "📁", subtitle="Upload PDFs, import papers from arXiv and manage what Citense can cite.", eyebrow="Workspace")
app = get_app()

MAX_UPLOADS = 15  # per visitor in public mode
MAX_MB = 25


def room_left() -> int:
    return MAX_UPLOADS - len(app.my_documents()) if public_mode() else 10_000


if public_mode():
    st.caption(f"Papers you add are private to you and kept {_ttl_text(app)}. Up to {MAX_UPLOADS} papers, "
               f"{MAX_MB} MB each.")

tab_up, tab_link, tab_arxiv, tab_text, tab_manage = st.tabs(
    ["Upload PDFs", "Add by Link", "Search arXiv", "Paste Text", "Your Papers"])

# ------------------------------------------------------------------ upload
with tab_up:
    st.markdown("Upload research papers as **PDF**, **.txt** or **.md**. Duplicates are detected automatically.")
    files = st.file_uploader("Papers", type=["pdf", "txt", "md"], accept_multiple_files=True)
    tags = st.text_input("Tags (comma separated, optional)", key="upload_tags")
    if st.button("Add to Library", type="primary", disabled=not files):
        tag_list = [t.strip() for t in tags.split(",") if t.strip()]
        bar = st.progress(0.0)
        added, skipped, failed = [], [], []
        for i, f in enumerate(files or []):
            bar.progress(i / len(files), text=f"Processing {f.name}")
            if len(f.getvalue()) > MAX_MB * 1024 * 1024:
                failed.append(f"{f.name}: larger than {MAX_MB} MB")
                continue
            if room_left() <= 0:
                failed.append(f"{f.name}: library limit of {MAX_UPLOADS} papers reached - delete a paper first")
                continue
            try:
                doc, new = app.ingest_bytes(f.getvalue(), f.name, tags=tag_list, refresh=False)
                (added if new else skipped).append(doc.title)
            except Exception as e:  # show every failure, keep going
                failed.append(f"{f.name}: {e}")
        bar.progress(1.0, text="Making papers searchable…")
        app.retriever.refresh()
        bar.empty()
        if added:
            st.success(f"Added {len(added)} paper(s): " + "; ".join(added))
        if skipped:
            st.info(f"Already in your library: {'; '.join(skipped)}")
        for f in failed:
            st.error(f)

# ------------------------------------------------------------------ arXiv
with tab_link:
    st.markdown("Paste one or more arXiv links or ids. Abstract pages, PDF links, `arXiv:` ids and arXiv DOIs all "
                "work, separated by spaces, commas or new lines.")
    links = st.text_area("arXiv Links or IDs", height=110, key="arxiv_links",
                         placeholder="https://arxiv.org/abs/1706.03762\nhttps://arxiv.org/pdf/2005.11401\narXiv:2310.11511")
    from citense.ingest.arxiv_client import parse_arxiv_refs

    refs = parse_arxiv_refs(links or "")
    if links and not refs:
        st.caption("No arXiv ids found. Example: https://arxiv.org/abs/1706.03762 or 1706.03762.")
    elif refs:
        st.caption(f"Found {len(refs)} paper{'s' * (len(refs) != 1)}: " + ", ".join(refs[:10]) +
                   (" (first 10 will be added)" if len(refs) > 10 else ""))
    if st.button("Add Papers", type="primary", disabled=not refs, key="add_links"):
        if room_left() < min(len(refs), 10):
            st.error(f"That would exceed the library limit of {MAX_UPLOADS} papers. Delete a paper or add fewer.")
        else:
            bar = st.progress(0.0, text="Contacting arXiv…")
            try:
                rows = app.import_arxiv_links(links, limit=10,
                                              progress=lambda label, f: bar.progress(min(max(f, 0.0), 1.0), text=label))
            except Exception as e:  # rate limit or network
                rows = []
                st.warning(str(e))
            bar.empty()
            labels_ = {"added": "Added", "exists": "Already in library", "not_found": "Not found", "failed": "Failed"}
            for r in rows:
                line = f"**{labels_[r['status']]}** · arXiv:{r['ref']}" + (f" · {r['title']}" if r["title"] else "")
                if r["error"] and r["status"] in ("failed", "not_found"):
                    st.error(f"{line} · {r['error']}")
                elif r["status"] == "added":
                    st.success(line)
                else:
                    st.info(line)
            if any(r["status"] == "added" for r in rows):
                st.page_link("pages/8_Paper_report.py", label="Open a Paper Report", icon=":material/summarize:")

with tab_arxiv:
    st.markdown("Search arXiv and import papers directly (PDFs are downloaded and indexed).")
    c1, c2 = st.columns([4, 1])
    q = c1.text_input("Query", placeholder='e.g. retrieval augmented generation citation  ·  ti:"hybrid retrieval"')
    n = c2.number_input("Max Results", 1, 50, 8)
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
        if st.button(f"Import {len(chosen)} Selected", type="primary", disabled=not chosen):
            bar = st.progress(0.0)
            for i, p in enumerate(chosen):
                bar.progress(i / len(chosen), text=f"Downloading {p.arxiv_id}")
                if room_left() <= 0:
                    st.error(f"Library limit of {MAX_UPLOADS} papers reached.")
                    break
                try:
                    doc, new = app.ingest_arxiv(p, refresh=False)
                    st.write(("Added: " if new else "Already in library: ") + doc.title)
                except Exception as e:
                    st.error(f"{p.arxiv_id}: {e}")
            app.retriever.sync()
            bar.empty()

# ------------------------------------------------------------------ paste text
with tab_text:
    title = st.text_input("Title")
    year = st.number_input("Year", 1900, 2100, 2024)
    body = st.text_area("Text", height=260, help="Headings such as '## Results' help Citense cite the right section.")
    if st.button("Add Text", disabled=not (title and len(body.split()) > 20)):
        if room_left() <= 0:
            st.error(f"Library limit of {MAX_UPLOADS} papers reached.")
        else:
            try:
                doc, new = app.ingest_text(body, title=title, year=int(year))
                st.success(f"Added: {doc.title}" if new else "This text is already in your library.")
            except Exception as e:
                st.error(f"Could not add this text: {e}")

# ------------------------------------------------------------------ manage
with tab_manage:
    docs = app.documents()
    if not docs:
        empty_state("No papers yet", "Upload PDFs or import from arXiv above to get started.", icon="library_add")
        if not public_mode() and st.button("Load Demo Library"):
            app.ingest_samples()
            st.rerun()
    else:
        mine = {d.doc_id for d in app.my_documents()} if public_mode() else {d.doc_id for d in docs}
        SOURCES = {"upload": "Upload", "arxiv": "arXiv", "sample": "Demo library", "text": "Pasted text"}
        rows = [{"Title": d.title, "Year": d.year, "Authors": ", ".join(d.authors[:3]),
                 "Pages": d.n_pages, "Source": SOURCES.get(d.source, d.source.title()), "Tags": ", ".join(d.tags),
                 "Added": d.added_at[:10]} for d in docs]
        if public_mode():
            for r, d in zip(rows, docs):
                r["Owner"] = "You" if d.doc_id in mine else "Shared"
        df = pd.DataFrame(rows)
        st.dataframe(df, hide_index=True, **stretch(st.dataframe))
        labels = {d.doc_id: f"{d.title[:80]} ({d.year or 'n.d.'})" for d in docs}
        sel = st.selectbox("Select a Paper", list(labels), format_func=lambda k: labels[k])
        if sel:
            doc = app.db.get_document(sel)
            c1, c2, c3 = st.columns(3)
            with c1:
                if doc and doc.abstract:
                    with st.popover("Abstract"):
                        st.write(doc.abstract)
            with c2:
                stored = app.get_file(sel)
                if stored:
                    st.download_button("Download PDF", stored[1], file_name=stored[0], mime="application/pdf")
            with c3:
                if sel in mine and app.can_modify(sel) and st.button("Delete Paper", type="secondary"):
                    st.session_state["confirm_delete"] = sel
            if st.session_state.get("confirm_delete") == sel:
                st.warning("Delete this paper and everything extracted from it? This cannot be undone.")
                if st.button("Yes, Delete Permanently", type="primary"):
                    app.delete_document(sel)
                    st.session_state.pop("confirm_delete", None)
                    st.rerun()
            with st.expander("View Text"):
                for c in app.db.list_chunks(sel):
                    st.markdown(f"**#{c.index}** · p.{c.page} · _{c.section or '—'}_ · {len(c.text.split())} words")
                    st.text(c.text[:1200])
        if not demo_mode():
            st.divider()
            st.markdown("**Rebuild Search Index** · use this if search results seem out of date.")
        if not demo_mode() and st.button("Rebuild Search Index"):
            bar = st.progress(0.0)
            n_chunks = app.reindex(lambda f, label: bar.progress(min(f, 1.0), text=label[:60]))
            bar.empty()
            st.success("Search index rebuilt.")
