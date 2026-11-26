"""Render the markdown sample papers in data/sample/papers into PDFs (data/sample/pdfs).

Useful for trying the PDF upload flow. Requires reportlab:  pip install reportlab
Usage:  python scripts/make_sample_pdfs.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parent.parent


def md_to_pdf(md_path: Path, out_path: Path) -> None:
    styles = getSampleStyleSheet()
    story = []
    lines = md_path.read_text(encoding="utf-8").splitlines()
    table: list[list[str]] = []

    def flush_table() -> None:
        if table:
            t = Table(table, hAlign="LEFT")
            t.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 8), ("GRID", (0, 0), (-1, -1), 0.3, "#999999")]))
            story.extend([t, Spacer(1, 6)])
            table.clear()

    for line in lines:
        s = line.strip()
        if s.count("|") >= 2:
            if not re.match(r"^\|?\s*-{3}", s):
                table.append([c.strip() for c in s.strip("|").split("|")])
            continue
        flush_table()
        if not s or s == "---":
            continue
        esc = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        if s.startswith("# "):
            story.append(Paragraph(esc[2:], styles["Title"]))
        elif s.startswith("## "):
            if s[3:].lower().startswith("4") or s[3:].lower().startswith("5"):
                story.append(PageBreak())  # multi-page PDFs exercise page tracking
            story.append(Paragraph(esc[3:], styles["Heading2"]))
        else:
            story.append(Paragraph(esc, styles["BodyText"]))
            story.append(Spacer(1, 4))
    flush_table()
    title = lines[0].lstrip("# ").strip() if lines else md_path.stem
    doc = SimpleDocTemplate(str(out_path), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, title=title)
    doc.build(story)


def main() -> int:
    src = ROOT / "data" / "sample" / "papers"
    out = ROOT / "data" / "sample" / "pdfs"
    out.mkdir(parents=True, exist_ok=True)
    for md in sorted(src.glob("*.md")):
        md_to_pdf(md, out / f"{md.stem}.pdf")
        print("wrote", out / f"{md.stem}.pdf")
    return 0


if __name__ == "__main__":
    sys.exit(main())
