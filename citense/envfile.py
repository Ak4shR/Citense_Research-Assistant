"""Minimal, safe .env updater: changes or appends KEY=value lines and keeps everything else."""
from __future__ import annotations

import os
import re
from pathlib import Path

_KEY = re.compile(r"^[A-Z][A-Z0-9_]*$")


def _quote(value: str) -> str:
    if value == "" or re.search(r"[\s#\"'$\\]", value):
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return value


def update_env(path: str | Path, values: dict[str, str], set_process_env: bool = True) -> Path:
    """Write ``values`` into the .env file at ``path`` (created if missing). Keys must be UPPER_CASE.
    Active assignments of the same key are replaced in place (duplicates removed); commented lines are never
    touched; keys not present are appended."""
    path = Path(path)
    for k in values:
        if not _KEY.match(k):
            raise ValueError(f"Invalid environment variable name: {k!r}")
        if "\n" in str(values[k]) or "\r" in str(values[k]):
            raise ValueError(f"Value for {k} must be a single line")
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    done: set[str] = set()
    out: list[str] = []
    for line in lines:
        m = re.match(r"^\s*([A-Z][A-Z0-9_]*)\s*=", line)  # active assignments only; comments are kept as-is
        if m and m.group(1) in values:
            key = m.group(1)
            if key in done:
                continue  # drop duplicate active assignments
            out.append(f"{key}={_quote(str(values[key]))}")
            done.add(key)
        else:
            out.append(line)
    for k, v in values.items():
        if k not in done:
            out.append(f"{k}={_quote(str(v))}")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    try:
        path.chmod(0o600)  # the file can hold an API key
    except OSError:
        pass
    if set_process_env:
        os.environ.update({k: str(v) for k, v in values.items()})
    return path
