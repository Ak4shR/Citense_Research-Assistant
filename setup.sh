#!/usr/bin/env bash
# Citense one-shot setup for macOS (Apple Silicon or Intel) and Linux.
#   Usage:  bash setup.sh      hosted LLM (Llama 3.3 70B on Cloudflare Workers AI, free tier; Groq/Gemini fallbacks)
set -euo pipefail
cd "$(dirname "$0")"
say() { printf "\n\033[1;34m==> %s\033[0m\n" "$*"; }

say "Finding Python 3.10+"
PY=""
for c in python3.12 python3.11 python3.10 python3.13 python3; do
  if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(sys.version_info < (3,10))'; then PY="$(command -v $c)"; break; fi
done
if [ -z "$PY" ]; then
  echo "Python 3.10+ not found. On macOS: brew install python@3.12  (or https://www.python.org/downloads/)"; exit 1
fi
echo "Using $PY ($("$PY" --version))"

say "Creating virtual environment (.venv) and installing packages"
[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/python -m pip install --upgrade pip wheel
.venv/bin/python -m pip install -r app/requirements.txt
.venv/bin/python -m pip install -e . --no-deps
[ -f .env ] || cp .env.example .env

say "Downloading retrieval + verification models from Hugging Face (~300 MB, cached)"
.venv/bin/python - <<'PY' || echo "Model download failed - Citense will fall back to lighter components; re-run setup later."
from sentence_transformers import CrossEncoder, SentenceTransformer
SentenceTransformer("BAAI/bge-small-en-v1.5")
CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
CrossEncoder("cross-encoder/nli-deberta-v3-xsmall")
print("models ready")
PY

say "Cloud LLM: Llama 3.3 70B on Cloudflare Workers AI (free daily quota)"
if grep -qE '^CITENSE_LLM_API_KEY=.+' .env 2>/dev/null; then
  echo "AI service already configured in .env"
elif [ -t 0 ]; then
  echo "Connect the AI service now (you can also do this later with: .venv/bin/citense configure)"
  .venv/bin/citense configure || echo "Skipped - run .venv/bin/citense configure later."
else
  echo "Run .venv/bin/citense configure to connect the AI service."
fi
echo "Optional free fail-over providers: .venv/bin/citense configure --service groq  (or --service gemini)"

say "Running the test suite"
.venv/bin/python -m pytest -q || echo "Some tests failed - see output above."

say "Indexing the sample library and checking health"
.venv/bin/python -m citense samples
.venv/bin/python -m citense doctor

say "Done. Start the app with:  bash run.sh"
