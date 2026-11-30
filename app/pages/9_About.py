"""About & Privacy: what Citense is, how answers are checked, what happens to your data, and fair-use limits."""
from __future__ import annotations

import streamlit as st

from ui import REPO_URL, _ttl_text, get_app, page, panel, public_mode

page("About & Privacy", "ℹ️", eyebrow="More",
     subtitle="What Citense does, how it checks its answers, and what happens to the papers you add.")
app = get_app()

c1, c2 = st.columns(2, gap="large")
with c1:
    panel("What Citense Is", (
        "Citense is a research assistant for academic papers. It writes structured reports on a paper, compares "
        "several papers side by side, answers questions and drafts literature reviews. Every statement cites the "
        "page it came from."), "auto_stories")
    panel("How Answers Are Checked", (
        "<ul><li>Answers are written only from passages found in your papers.</li>"
        "<li>A fact-checker tests every sentence against the passage it cites: numbers must appear in that "
        "passage, quotes must match word for word, and a language-inference model must find the claim supported "
        "and not contradicted.</li>"
        "<li>Unsupported statements are removed or highlighted, and wrong citations are corrected.</li>"
        "<li>If your papers don't cover a question, Citense says so instead of guessing.</li></ul>"),
        "shield")
    panel("AI Models", (
        "Citense uses hosted models only: Llama 3.3 70B on Cloudflare Workers AI, with Groq and Google Gemini as "
        "fallbacks when one is busy. Search, reranking and fact-checking use small open models that run on the "
        "server itself."), "sparkles")
with c2:
    if public_mode():
        data = (f"<ul><li>Papers you upload are private to your session: other visitors can't see, search or "
                f"download them.</li><li>They are deleted automatically, with their reports and your question "
                f"history, after {_ttl_text(app).replace('for ', '')}. You can delete them sooner in Settings."
                f"</li><li>The demo library is shared and read-only.</li>"
                f"<li>To answer a question, the relevant passages and your question are sent to the AI provider "
                f"(Cloudflare, Groq or Google). Don't upload confidential documents to this public demo.</li>"
                f"<li>No accounts, no tracking cookies and no analytics.</li></ul>")
    else:
        data = ("<ul><li>Your library and history stay in your own database.</li>"
                "<li>To answer a question, the relevant passages and your question are sent to the AI provider you "
                "configured.</li><li>No analytics are collected.</li></ul>")
    panel("Your Data", data, "lock")
    if public_mode():
        rates = app.guard.rates.rates
        panel("Fair Use", (
            "This free public demo shares a small server and free AI quotas between everyone, so each visitor "
            f"can ask up to {rates['question'][0]} questions and run up to {rates['job'][0]} reports, comparisons "
            "or reviews per hour. Answers to the same question on the demo library are reused, which is why they "
            "can appear instantly. Run Citense on your own machine for unlimited use."), "target")
    panel("Open Source", (
        f'Citense is open source. Read the code, report an issue or run your own copy: '
        f'<a href="{REPO_URL}" target="_blank" rel="noopener">{REPO_URL.split("//")[1]}</a>.'), "code")
