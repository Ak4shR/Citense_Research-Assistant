#!/usr/bin/env bash
# Start Citense (starts Ollama first only when the local-LLM mode is configured).
set -euo pipefail
cd "$(dirname "$0")"
if grep -q '^CITENSE_LLM_PROVIDER=ollama' .env 2>/dev/null && command -v ollama >/dev/null \
   && ! curl -sf http://localhost:11434/api/tags >/dev/null; then
  (ollama serve >/tmp/ollama.log 2>&1 &) ; sleep 2
fi
exec .venv/bin/streamlit run app/Home.py "$@"
