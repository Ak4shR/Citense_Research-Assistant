"""Rule-based study extraction - works with no LLM at all.

It recognises common datasets / methods / metrics and pulls quantitative results from
(a) sentences such as "HyRAG reaches 48.2 EM on Natural Questions" and
(b) markdown-style pipe tables. It is deliberately conservative: precision over recall.
"""
from __future__ import annotations

import re
from typing import Optional

from ..ingest.text_utils import split_sentences
from ..schemas import PaperExtraction, ResultRecord, normalize_metric

KNOWN_DATASETS = {
    "Natural Questions": [r"natural questions", r"\bNQ\b"],
    "TriviaQA": [r"trivia\s?qa"],
    "HotpotQA": [r"hotpot\s?qa"],
    "MS MARCO": [r"ms\s?marco"],
    "SQuAD": [r"\bsquad\b"],
    "BEIR": [r"\bbeir\b"],
    "FEVER": [r"\bfever\b"],
    "PubMedQA": [r"pubmed\s?qa"],
    "BioASQ": [r"bioasq"],
    "SciFact": [r"sci\s?fact"],
    "TREC-COVID": [r"trec[- ]covid"],
    "QASPER": [r"qasper"],
    "MMLU": [r"\bmmlu\b"],
    "GSM8K": [r"gsm8k"],
    "ImageNet": [r"imagenet"],
    "CIFAR-10": [r"cifar[- ]?10\b"],
    "CIFAR-100": [r"cifar[- ]?100"],
    "MIMIC-III": [r"mimic[- ]?iii"],
    "2WikiMultiHopQA": [r"2wiki"],
    "MuSiQue": [r"musique"],
    "ASQA": [r"\basqa\b"],
    "ELI5": [r"\beli5\b"],
}

KNOWN_METHODS = [
    "BM25", "DPR", "ColBERT", "ColBERTv2", "Contriever", "SPLADE", "ANCE", "E5", "BGE", "GTR", "TF-IDF",
    "RAG", "FiD", "REALM", "RETRO", "Atlas", "Self-RAG", "HyDE", "RAPTOR", "GraphRAG", "CRAG",
    "BERT", "RoBERTa", "T5", "GPT-3", "GPT-3.5", "GPT-4", "GPT-4o", "Llama 2", "Llama 3", "Llama-3", "Mistral",
    "Mixtral", "Claude", "Gemini", "monoT5", "MiniLM", "ResNet-50", "ViT", "XGBoost",
    "logistic regression", "random forest",
]

_METRIC_WORDS = (
    r"accuracy|acc\.?|f1(?:[- ]score)?|exact[- ]match|\bEM\b|recall@\d+|precision@\d+|ndcg@\d+|ndcg|mrr@\d+|\bMRR\b|"
    r"hit@\d+|bleu|rouge-?l|faithfulness|auroc|\bAUC\b|precision|recall"
)
_METRIC_RE = re.compile(rf"(?P<metric>{_METRIC_WORDS})", re.I)
_NUM_RE = re.compile(r"(?<![\w.@])(?P<num>\d{1,3}(?:\.\d+)?)\s?(?P<pct>%|points?|pp)?(?![\w@])")
_SAMPLE_RE = re.compile(
    r"(?:\bn\s*=\s*(?P<n1>\d[\d,]*))|(?<![\w@.])(?P<n2>\d[\d,]{1,9})\s+(?:(?!(?:on|of|in|the|and|for|to)\b)[a-z\-]+\s+){0,2}?(?:participants|patients|subjects|"
    r"volunteers|respondents|trials|questions|queries|answers|samples|examples|cases|images|annotated (?:pairs|examples))\b",
    re.I)
_PROPOSE_RE = re.compile(r"\b(?:we (?:propose|introduce|present)|called|named|dubbed)\s+(?:a |an |the )?(?:\w+\s){0,4}?"
                         r"(?P<name>[A-Z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*)\b")


def find_datasets(text: str) -> list[str]:
    found = []
    for name, pats in KNOWN_DATASETS.items():
        if any(re.search(p, text, re.I) for p in pats):
            found.append(name)
    return found


def _dataset_mentions(sentence: str) -> list[tuple[int, str]]:
    out = []
    for name, pats in KNOWN_DATASETS.items():
        for p in pats:
            for m in re.finditer(p, sentence, re.I):
                out.append((m.start(), name))
    return sorted(out)


def proposed_method_name(title: str, text: str) -> Optional[str]:
    m = re.match(r"^\s*([A-Z][A-Za-z0-9\-]{1,30})\s*:", title)
    if m:
        return m.group(1)
    m = _PROPOSE_RE.search(text[:6000])
    if m and m.group("name").lower() not in {"a", "an", "the", "we", "this", "our"} and len(m.group("name")) > 1:
        return m.group("name")
    return None


def _method_mentions(sentence: str, extra: list[str]) -> list[tuple[int, str]]:
    out = []
    names = sorted(set(KNOWN_METHODS + extra), key=len, reverse=True)
    taken: list[tuple[int, int]] = []
    for name in names:
        for m in re.finditer(rf"(?<![\w-]){re.escape(name)}(?![\w-])", sentence, re.I if " " in name else 0):
            if any(a <= m.start() < b for a, b in taken):
                continue
            taken.append((m.start(), m.end()))
            out.append((m.start(), name))
    for m in re.finditer(r"\b(?:our (?:method|model|approach|system))\b", sentence, re.I):
        out.append((m.start(), extra[0] if extra else "Proposed method"))
    return sorted(out)


def _nearest(mentions: list[tuple[int, str]], pos: int, prefer_before: bool = True) -> Optional[str]:
    if not mentions:
        return None
    before = [m for m in mentions if m[0] <= pos]
    if prefer_before and before:
        return before[-1][1]
    return min(mentions, key=lambda m: abs(m[0] - pos))[1]


def results_from_sentences(text: str, method_hint: Optional[str]) -> list[ResultRecord]:
    records: list[ResultRecord] = []
    extra = [method_hint] if method_hint else []
    prose = "\n".join(ln for ln in text.splitlines() if ln.count("|") < 2)  # tables handled separately
    for sent in split_sentences(prose):
        if not _METRIC_RE.search(sent) or len(sent) > 600:
            continue
        datasets = _dataset_mentions(sent)
        methods = _method_mentions(sent, extra)
        if not datasets or not methods:
            continue
        metrics = [(m.start(), m.group("metric")) for m in _METRIC_RE.finditer(sent)]
        for nm in _NUM_RE.finditer(sent):
            if nm.group("pct") in ("point", "points", "pp"):
                continue  # improvements ("+3.1 points") are deltas, not results
            pre = sent[max(0, nm.start() - 3):nm.start()]
            if "+" in pre or "±" in pre or "by" in sent[max(0, nm.start() - 4):nm.start()]:
                continue
            pos = nm.start()
            metric = _nearest(metrics, pos + 25, prefer_before=False)  # "48.2 EM" or "EM of 48.2"
            if metric is None:
                continue
            # metric must be close to the number
            if min(abs(p - pos) for p, _ in metrics) > 40:
                continue
            method = _nearest(methods, pos)
            # "... compared with 41.5 EM for DPR": a method right *after* the number wins
            for mpos, mname in methods:
                seg = sent[nm.end():mpos]
                if mpos > nm.end() and len(seg) <= 24 and re.search(r"\b(?:for|by|from)\s+(?:the\s+)?$", seg):
                    method = mname
                    break
            dataset = _nearest(datasets, pos, prefer_before=False)
            try:
                records.append(ResultRecord(method=method, dataset=dataset, metric=metric,
                                            value=float(nm.group("num")), evidence=sent[:600], verified=True))
            except ValueError:
                continue
    return records


def results_from_tables(text: str) -> list[ResultRecord]:
    """Parse markdown pipe tables whose header looks like ``Method | NQ EM | HotpotQA F1``."""
    records: list[ResultRecord] = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        if lines[i].count("|") >= 2 and i + 1 < len(lines) and re.match(r"^\s*\|?\s*:?-{3,}", lines[i + 1]):
            header = [h.strip() for h in lines[i].strip().strip("|").split("|")]
            j = i + 2
            while j < len(lines) and lines[j].count("|") >= 2:
                cells = [c.strip() for c in lines[j].strip().strip("|").split("|")]
                if len(cells) == len(header):
                    method = re.sub(r"[*_`]", "", cells[0]).strip()
                    for h, cell in zip(header[1:], cells[1:]):
                        num = re.search(r"-?\d+(?:\.\d+)?", cell.replace(",", ""))
                        ds = _dataset_mentions(h)
                        met = _METRIC_RE.search(h)
                        if num and met and method:
                            try:
                                records.append(ResultRecord(
                                    method=method, dataset=ds[0][1] if ds else re.sub(_METRIC_WORDS, "", h, flags=re.I).strip(" ()") or "unspecified",
                                    metric=met.group("metric"), value=float(num.group()),
                                    evidence=lines[j].strip()[:600], verified=True))
                            except ValueError:
                                pass
                j += 1
            i = j
        else:
            i += 1
    return records


def _section(text: str, names: tuple[str, ...]) -> str:
    """Return the body of the first section whose heading matches one of ``names`` (regexes)."""
    from ..ingest.chunker import detect_heading

    pat = re.compile(rf"^(?:\d+(?:\.\d+)*\.?\s*)?(?:{'|'.join(names)})\b", re.I)
    out: list[str] = []
    capturing = False
    for line in text.splitlines():
        h = detect_heading(line)
        if h is not None:
            if capturing:
                break
            capturing = bool(pat.match(h.strip()))
            continue
        if capturing:
            out.append(line)
    return "\n".join(out).strip()


def heuristic_extract(doc_id: str, title: str, text: str, year: Optional[int] = None) -> PaperExtraction:
    method = proposed_method_name(title, text)
    abstract = _section(text, ("abstract",)) or text[:1500]
    sents = split_sentences(abstract)
    objective = next((s for s in sents if re.search(r"\b(we (propose|present|introduce|study|investigate|examine)|this (paper|work|study))\b", s, re.I)),
                     sents[0] if sents else "")
    findings_src = abstract + "\n" + _section(text, ("conclusions?", "results and discussion", "discussion"))
    findings = [s for s in split_sentences(findings_src)
                if re.search(r"\b(show|find|found|demonstrat|improv|outperform|achiev|reduc|increas)", s, re.I)][:5]
    lim_src = _section(text, ("limitations", "threats to validity"))
    limitations = split_sentences(lim_src)[:4] if lim_src else [
        s for s in split_sentences(text) if re.search(r"\blimitation", s, re.I)][:3]
    sample = None
    m = _SAMPLE_RE.search(text)
    if m:
        sample = int((m.group("n1") or m.group("n2")).replace(",", ""))

    table_results = results_from_tables(text)
    # tables are the most reliable source: a sentence result with the same (dataset, metric, value)
    # as a table cell is the same observation, possibly with a less precise method name
    table_keys = {(r.dataset.lower(), r.metric, round(r.value, 3)) for r in table_results}
    sentence_results = [r for r in results_from_sentences(text, method)
                        if (r.dataset.lower(), r.metric, round(r.value, 3)) not in table_keys]
    results = table_results + sentence_results
    # de-duplicate (method, dataset, metric, value)
    seen, uniq = set(), []
    for r in results:
        key = (r.method.lower(), r.dataset.lower(), r.metric, round(r.value, 3))
        if key not in seen:
            seen.add(key)
            uniq.append(r)

    methods = list(dict.fromkeys(([method] if method else []) + [r.method for r in uniq]))
    datasets = list(dict.fromkeys(find_datasets(text) + [r.dataset for r in uniq]))
    return PaperExtraction(
        doc_id=doc_id, title=title, year=year, objective=objective[:1000], methods=methods[:12],
        datasets=datasets[:12], sample_size=sample, key_findings=findings, limitations=limitations,
        results=uniq[:60], extractor="heuristic",
    )


def normalize_dataset(name: str) -> str:
    for canon, pats in KNOWN_DATASETS.items():
        if any(re.fullmatch(p.replace(r"\b", ""), name.strip(), re.I) for p in pats) or name.strip().lower() == canon.lower():
            return canon
    return name.strip()


__all__ = ["heuristic_extract", "find_datasets", "results_from_sentences", "results_from_tables",
           "proposed_method_name", "normalize_dataset", "normalize_metric"]
