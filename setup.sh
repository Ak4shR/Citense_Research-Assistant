#!/usr/bin/env bash
# Citense one-shot setup for macOS (Apple Silicon or Intel) and Linux.
#   Usage:  bash setup.sh [ollama-model]      default model: llama3.1:8b  (use llama3.2:3b on 8 GB machines)
set -euo pipefail
cd "$(dirname "$0")"
MODEL="${1:-llama3.1:8b}"
say() { printf "\n\033[1;34m==> %s\033[0m\n" "$*"; }

say "Finding Python 3.10+"
PY=""
for c in python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(sys.version_info < (3,10))'; then PY="$(command -v $c)"; break; fi
done
if [ -z "$PY" ]; then
  echo "Python 3.10+ not found. On macOS: brew install python@3.12  (or https://www.python.org/downloads/)"; exit 1
fi
echo "Using $PY ($("$PY" --version))"

say "Creating virtual environment (.venv) and installing packages"
[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/python -m pip install --upgrade pip wheel
.venv/bin/python -m pip install -r requirements.txt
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

say "Installing Ollama and pulling $MODEL"
if ! command -v ollama >/dev/null; then
  if [ "$(uname)" = "Darwin" ] && command -v brew >/dev/null; then
    brew install ollama
  elif [ "$(uname)" = "Linux" ]; then
    curl -fsSL https://ollama.com/install.sh | sh
  else
    echo "Install Ollama from https://ollama.com/download, then re-run this script."
  fi
fi
if command -v ollama >/dev/null; then
  if ! curl -sf http://localhost:11434/api/tags >/dev/null; then
    (ollama serve >/tmp/ollama.log 2>&1 &) ; sleep 3
  fi
  ollama pull "$MODEL" || echo "Could not pull $MODEL - Citense runs in extractive mode until a model is available."
  grep -q '^CITENSE_LLM_MODEL=' .env && sed -i.bak "s|^CITENSE_LLM_MODEL=.*|CITENSE_LLM_MODEL=$MODEL|" .env && rm -f .env.bak || echo "CITENSE_LLM_MODEL=$MODEL" >> .env
fi

say "Running the test suite"
.venv/bin/python -m pytest -q || echo "Some tests failed - see output above."

say "Indexing the sample library and checking health"
.venv/bin/python -m citense samples
.venv/bin/python -m citense doctor

say "Done. Start the app with:  bash run.sh"
