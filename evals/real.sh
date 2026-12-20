#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
case " $* " in
  *" --replay "*) exec env -i PATH="$PWD/.venv/bin:$PATH" HOME="$PWD/.venv" PYTHON_DOTENV_DISABLED=1 \
    CLOUDFLARE_ACCOUNT_ID=00000000000000000000000000000000 CLOUDFLARE_API_TOKEN=replay python -m evals.real "$@" ;;
esac
exec env -i PATH="$PWD/.venv/bin:$PATH" HOME="$PWD/.venv" PYTHON_DOTENV_DISABLED=1 \
  node --env-file=.env.eval -e '
    const result = require("node:child_process").spawnSync("python", ["-m", "evals.real", ...process.argv.slice(1)], {
      stdio: "inherit",
      env: Object.fromEntries(["PATH","HOME","PYTHON_DOTENV_DISABLED","CLOUDFLARE_ACCOUNT_ID","CLOUDFLARE_API_TOKEN"]
        .map(k => [k, process.env[k]]))
    });
    process.exit(result.status ?? 2);
  ' -- "$@"
