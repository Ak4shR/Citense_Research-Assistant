"""Test evaluation logic without downloading papers or calling providers."""
import hashlib
import json

import numpy as np
import pytest

from evals import download
from evals.metrics import CONCEPTS, consistency, dataset, relevant, score
from evals.summary import estimate


def test_question_inventory():
    cases, extra = dataset()
    assert len(cases) == 55
    assert len({q for _, q, _ in cases.values()}) == 55
    assert {kind for kind, q, _ in cases.values()} == {"easy", "hard", "multi", "vague", "unanswerable"}
    gold = [t for kind, _, targets in cases.values() if kind != "multi" for t in targets]
    assert len(gold) == len(CONCEPTS) == 40
    assert {t["paper"] for t in gold} == set(download.PAPERS)
    for row in gold:
        assert row["section"] and row["answer"] and int(row["page"]) >= 1
        assert 0 < len(row["snippet"]) < 65 and CONCEPTS[row["id"]]
    assert all(2 <= len(v) <= 4 and k in cases for k, v in extra["paraphrases"].items())
    assert len(extra["turns"]) == 15
    labels = json.loads((download.ROOT / "routes.json").read_text())
    assert len(labels) == 6 and sum(map(len, labels.values())) >= 30


def test_bad_cache_is_rejected_offline(tmp_path, monkeypatch):
    monkeypatch.setattr(download, "CORPUS", tmp_path)
    data = b"%PDF-original"
    meta = dict(id="fixture", sha256=hashlib.sha256(data).hexdigest())
    monkeypatch.setattr(download, "PAPERS", {"fixture": meta})
    path = tmp_path / "fixture.pdf"
    path.write_bytes(data)
    download.download()
    path.write_bytes(data + b"altered")
    with pytest.raises(ValueError, match="Unexpected PDF"):
        download.download()


def test_download_does_not_save_unverified_content(tmp_path, monkeypatch):
    monkeypatch.setattr(download, "CORPUS", tmp_path)
    monkeypatch.setattr(download, "PAPERS", {"fixture": dict(id="fixture", sha256="wrong")})
    monkeypatch.setattr(download.time, "sleep", lambda _: None)
    response = download.requests.Response()
    response.status_code = 200
    response._content = b"%PDF-other"
    monkeypatch.setattr(download.requests.Session, "get", lambda *a, **kw: response)
    with pytest.raises(ValueError):
        download.download()
    assert not list(tmp_path.iterdir())


def test_correctness_requires_all_papers_and_citations_are_independent():
    targets = dataset()[0]["M1"][2]
    chunks = {"a": dict(paper="dpr", page=7, text="We used HNSW index on CPU."),
              "b": dict(paper="colbert", page=6, text="Our method uses an IVFPQ index.")}
    answer = dict(status="ok", answer="- We used HNSW index on CPU. [1][2]\n- Missing evidence.",
                  citations=[dict(marker=1, chunk_id="a"), dict(marker=2, chunk_id="b")])
    partial = score(answer, targets, [chunks["a"]], chunks)
    assert partial["citations"] == [1, 2] and partial["claims"] == [1, 2]
    assert partial["correct"] == 0 and partial["recall5"] == 0.5 and partial["mrr"] == 1
    answer["answer"] = "- We used HNSW index on CPU. [1]\n- Our method uses an IVFPQ index. [2]"
    complete = score(answer, targets, list(chunks.values()), chunks)
    assert complete["correct"] == 1 and complete["citations"] == [2, 2]


def test_refusal_and_failures_are_distinct():
    refusal = dict(status="insufficient_evidence", answer="", citations=[])
    assert score(refusal, [], [], {})["correct_refusal"] == 1
    with pytest.raises(RuntimeError):
        score(dict(refusal, status="error"), [], [], {})


def test_stable_failure_is_not_successful_consistency():
    rows = [dict(recall5=x, correct=0) for x in (1, 1, 0)]
    assert consistency(rows) == {"retrieval_consistency": 1/3, "answer_consistency": 0}


def test_section_filter_and_intervals():
    assert relevant("Key results", 8, "Main Results", [8])
    assert not relevant("Key results", 8, "Related work", [8])
    assert not relevant("Key results", 7, "Main Results", [8])
    assert estimate([(0, 1)] * 10, np.random.default_rng(1))["high"] > 0


@pytest.mark.parametrize(("name", "regression"), [("Correct refusal", 9/10), ("Over-refusal", 3/45)])
def test_quote_refusal_gates_protect_both_directions(name, regression):
    from evals.regression import FLOORS, check
    metrics = {key: {"value": value} for key, value in FLOORS.items()}
    metrics.update({"Paper questions sent away": {"value": 0}, "Correct refusal": {"value": 1},
                    "Over-refusal": {"value": 2/45}})
    result = {"summary": {"metrics": metrics}, "blockers": dict.fromkeys("C1 C2 C3 H1 H2 H3 C4".split(), True)}
    check(result)
    metrics[name]["value"] = regression
    with pytest.raises(SystemExit, match=name):
        check(result)
