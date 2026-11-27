#!/usr/bin/env bash
# Start the Citense web app.
set -euo pipefail
cd "$(dirname "$0")"
exec .venv/bin/streamlit run app/Home.py "$@"
