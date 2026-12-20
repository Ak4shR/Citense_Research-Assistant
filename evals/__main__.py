"""Run with python -m evals. Exit 1 if a required case fails."""
import json
import os
import subprocess
import sys

from .download import ROOT, PAPERS, download


def main():
    # No inherited service configuration or automatic dotenv discovery.
    os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    sys.modules["dotenv"] = None
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    os.environ["LANGSMITH_TRACING"] = "false"
    from .runner import run
    from .summary import markdown, summarize

    download()
    result = run()
    result["summary"] = summarize(result)
    result["revision"] = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    result["papers"] = PAPERS
    output = ROOT / "results"
    output.mkdir(exist_ok=True)
    (output / "results.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    report = markdown(result)
    (output / "results.md").write_text(report)
    print(report)
    required = {"C1", "C2", "C3", "H1", "H2", "H3", "C4"}
    return int(not all(result["blockers"].get(case) is True for case in required))


if __name__ == "__main__":
    sys.exit(main())
