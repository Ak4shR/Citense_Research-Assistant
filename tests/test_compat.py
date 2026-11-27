"""Guards against syntax that only newer Pythons accept (CI runs 3.10-3.12)."""
from __future__ import annotations

import io
import sys
import tokenize
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FILES = sorted(p for p in ROOT.rglob("*.py") if ".venv" not in p.parts and "build" not in p.parts)


@pytest.mark.parametrize("path", FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_every_file_compiles(path):
    # Also covers files no test imports (Streamlit pages, scripts) on whichever interpreter runs the suite.
    compile(path.read_text(encoding="utf-8"), str(path), "exec")


@pytest.mark.skipif(sys.version_info < (3, 12), reason="PEP 701 f-string tokens exist from 3.12")
@pytest.mark.parametrize("path", FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_fstrings_are_valid_before_python_312(path):
    """Backslashes or the same quote character inside f-string {expressions} break Python 3.10/3.11."""
    problems = []
    stack: list[str] = []  # quote char of each open f-string
    toks = tokenize.generate_tokens(io.StringIO(path.read_text(encoding="utf-8")).readline)
    for tok in toks:
        if tok.type == tokenize.FSTRING_START:
            stack.append(tok.string.lstrip("rRbBfFuU")[0])
        elif tok.type == tokenize.FSTRING_END:
            stack.pop()
        elif stack and tok.type != tokenize.FSTRING_MIDDLE:
            if "\\" in tok.string:
                problems.append(f"line {tok.start[0]}: backslash inside an f-string expression")
            if tok.type == tokenize.STRING and tok.string.lstrip("rRbBuU")[:1] == stack[-1]:
                problems.append(f"line {tok.start[0]}: f-string reuses its own quote character inside {{}}")
    assert not problems, f"{path.name}: " + "; ".join(problems)
