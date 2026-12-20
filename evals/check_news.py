"""Verify the public demo anchors with python -m evals.check_news DIR [--download]."""
import argparse
import csv
import re
import hashlib
import json
import unicodedata
from pathlib import Path
from urllib.request import urlopen

from pypdf import PdfReader

EDITION = Path(__file__).resolve().parents[1] / "web/src/components/news/edition.json"


def check(folder, download=False):
    edition = json.loads(EDITION.read_text(encoding="utf8"))
    for paper in edition["papers"]:
        ref = paper["id"]
        if not re.fullmatch(r"\d{4}\.[a-z-]+\.\d+", ref):
            raise ValueError("Invalid ACL identifier")
        path = folder / f"{ref}.pdf"
        if download and not path.exists():
            folder.mkdir(exist_ok=True, parents=True)
            with urlopen(f"https://aclanthology.org/{ref}.pdf", timeout=30) as response:
                data = response.read(20_000_000)
            if hashlib.sha256(data).hexdigest() != paper["sha256"]:
                raise ValueError(f"Unexpected PDF for {ref}")
            path.write_bytes(data)
        if hashlib.sha256(path.read_bytes()).hexdigest() != paper["sha256"]:
            raise ValueError(f"Checksum mismatch for {ref}")
        pdf = PdfReader(path)
        checks = [(1, paper["anchor"]), (paper["page"], paper["row"])]
        if paper["cites"]:
            checks.append((paper["linkPage"], paper["linkText"]))
        if paper["name"] == "PGA":
            checks.extend((7, text) for text in [*edition["controls"], edition["setting"]])
        for n, text in checks:
            source = pdf.pages[n - 1].extract_text().replace("-\n", "")
            if text not in " ".join(unicodedata.normalize("NFKC", source).split()):
                raise ValueError((ref, n, text))
        print(ref, len(checks), "anchors checked")


def evaluate(folder):
    """Offline diagnostic. Require the reference number, correct document and PDF page."""
    from unittest.mock import patch
    from . import runner

    papers = json.loads(EDITION.read_text(encoding="utf8"))["papers"]
    metadata = {p["id"]: p for p in papers}
    with patch.object(runner, "CORPUS", folder), patch.object(runner, "PAPERS", metadata):
        session = runner.Session()
    ids = {p["name"]: session.ids[p["id"]] for p in papers}
    with Path(__file__).with_name("news.psv").open(encoding="utf8") as f:
        for case in csv.DictReader(f, delimiter="|"):
            names = case["paper"].split(",")
            scope = next((p["id"] for p in papers if p["name"] == case["paper"]), None)
            answer, _, _ = session.ask(case["question"], scope)
            if not case["answer"]:
                print(case["id"], "refused", answer["status"] == "insufficient_evidence")
                continue
            targets = list(zip(names, case["page"].split(","), case["answer"].split(","), strict=True))
            retrieved = all(any(
                session.chunks[c["chunk_id"]]["paper_id"] == ids[name]
                and value in session.chunks[c["chunk_id"]]["text"] for c in answer["contexts"]
            ) for name, _, value in targets)
            correct = all(value in answer["answer"] and any(
                c["doc_id"] == ids[name] and c["page"] == int(page) and value in c["snippet"]
                for c in answer["citations"]
            ) for name, page, value in targets)
            print(case["id"], "numeric context", retrieved, "cited numeric match", correct)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--evaluate", action="store_true")
    args = parser.parse_args()
    check(args.folder, args.download)
    if args.evaluate:
        evaluate(args.folder)
