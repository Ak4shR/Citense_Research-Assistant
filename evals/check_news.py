"""Verify the public demo anchors with python -m evals.check_news DIR [--download]."""
import argparse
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    check(args.folder, args.download)
