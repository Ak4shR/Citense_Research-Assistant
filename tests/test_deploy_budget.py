import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(not shutil.which("sh") or os.name == "nt", reason="Vercel runs POSIX sh")
@pytest.mark.parametrize("file,expected", [
    ("api/index.py", (1, 0)), ("citense/cloud/service.py", (1, 0)),
    ("requirements-integrations.txt", (1, 0)), ("vercel.json", (1, 0)),
    ("web/src/app/page.tsx", (0, 1)), ("web/package-lock.json", (0, 1)),
    ("web/vercel.json", (0, 1)), ("tests/test_api.py", (0, 0)),
    ("web/e2e/app.spec.ts", (0, 0)), ("web/tests/unit/api.ts", (0, 0)),
    ("web/src/chat.test.tsx", (0, 0)), ("web/README.md", (0, 0)),
    ("docs/API.md", (0, 0)), ("web/playwright.config.ts", (0, 0)),
])
def test_build_scope(tmp_path, file, expected):
    def git(*args):
        return subprocess.check_output(["git", "-c", "user.name=fixture", "-c", "user.email=test@example.invalid",
                                        "-c", "commit.gpgsign=false", *args], cwd=tmp_path, text=True).strip()
    git("init", "-q")
    git("commit", "--allow-empty", "-qm", "base")
    sha = git("rev-parse", "HEAD")
    (tmp_path / "web").mkdir()
    path = tmp_path / file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("fixture")
    git("add", ".")
    git("commit", "-qm", "change")
    git("commit", "--allow-empty", "-qm", "unrelated follow-up")
    for directory, code in zip([".", "web"], expected):
        command = json.loads((ROOT / directory / "vercel.json").read_text())["ignoreCommand"]
        for base, wanted in [(sha, code), ("missing", 1), ("", 1)]:
            run = subprocess.run(["sh", "-c", command], cwd=tmp_path / directory,
                                 env=dict(os.environ, VERCEL_GIT_PREVIOUS_SHA=base))
            assert run.returncode == wanted
