"""Fetch the public Citense demo corpus once. Never send documents to a model."""
import hashlib
import json
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
CORPUS = ROOT / "corpus"
PAPERS = json.loads((ROOT / "papers.json").read_text())


def verify(data, paper):
    if not data.startswith(b"%PDF-") or hashlib.sha256(data).hexdigest() != paper["sha256"]:
        raise ValueError(f"Unexpected PDF for {paper['id']}. Review the source before changing the pin.")


def download():
    CORPUS.mkdir(exist_ok=True)
    with requests.Session() as session:
        session.trust_env = False
        for name, paper in PAPERS.items():
            path = CORPUS / f"{name}.pdf"
            if path.exists():
                verify(path.read_bytes(), paper)
                continue
            for attempt in range(3):
                time.sleep(3 * (2 ** attempt))
                try:
                    response = session.get(f"https://arxiv.org/pdf/{paper['id']}", timeout=(10, 60))
                    if response.status_code not in (429, 502, 503, 504):
                        break
                except requests.RequestException:
                    if attempt == 2:
                        raise
            response.raise_for_status()
            verify(response.content, paper)
            path.write_bytes(response.content)
            print("Verified", name, flush=True)


if __name__ == "__main__":
    download()
