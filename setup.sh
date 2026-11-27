#!/usr/bin/env bash
# Citense one-shot setup for macOS (Apple Silicon or Intel) and Linux.
#   Usage:  bash setup.sh                       cloud LLM (Llama 3.3 70B on Cloudflare Workers AI, free)
#           LOCAL_LLM=1 bash setup.sh [model]   local LLM via Ollama instead (default llama3.1:8b)
set -euo pipefail
cd "$(dirname "$0")"
MODEL="${1:-llama3.1:8b}"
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

if [ "${LOCAL_LLM:-0}" = "1" ]; then
  say "Installing Ollama and pulling $MODEL (local LLM mode)"
  if ! command -v ollama >/dev/null; then
    if [ "$(uname)" = "Darwin" ] && command -v brew >/dev/null; then brew install ollama
    elif [ "$(uname)" = "Linux" ]; then curl -fsSL https://ollama.com/install.sh | sh
    else echo "Install Ollama from https://ollama.com/download, then re-run with LOCAL_LLM=1."; fi
  fi
  if command -v ollama >/dev/null; then
    curl -sf http://localhost:11434/api/tags >/dev/null || { (ollama serve >/tmp/ollama.log 2>&1 &) ; sleep 3; }
    ollama pull "$MODEL" || echo "Could not pull $MODEL."
    .venv/bin/python - "$MODEL" <<'PY'
import sys
from citense.envfile import update_env
update_env(".env", {"CITENSE_LLM_PROVIDER": "ollama", "CITENSE_LLM_MODEL": sys.argv[1],
                    "CITENSE_LLM_BASE_URL": "http://localhost:11434"}, set_process_env=False)
PY
  fi
else
  say "Cloud LLM: Llama 3.3 70B on Cloudflare Workers AI (free daily quota)"
  if grep -qE '^CITENSE_LLM_API_KEY=.+' .env 2>/dev/null; then
    echo "AI service already configured in .env"
  elif [ -t 0 ]; then
    echo "Connect the AI service now (you can also do this later with: .venv/bin/citense configure)"
    .venv/bin/citense configure || echo "Skipped - run .venv/bin/citense configure later."
  else
    echo "Run .venv/bin/citense configure to connect the AI service."
  fi
fi

say "Running the test suite"
.venv/bin/python -m pytest -q || echo "Some tests failed - see output above."

say "Indexing the sample library and checking health"
.venv/bin/python -m citense samples
.venv/bin/python -m citense doctor

say "Done. Start the app with:  bash run.sh"
