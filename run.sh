#!/usr/bin/env bash
# Start Citense (makes sure Ollama is serving first).
set -euo pipefail
cd "$(dirname "$0")"
if command -v ollama >/dev/null && ! curl -sf http://localhost:11434/api/tags >/dev/null; then
  (ollama serve >/tmp/ollama.log 2>&1 &) ; sleep 2
fi
exec .venv/bin/streamlit run app/Home.py "$@"
