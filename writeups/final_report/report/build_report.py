"""Build the final report: report.md -> report.tex -> report.pdf (appendix included).

Run from the repository root:

    uv run --group report python writeups/final_report/report/build_report.py

report.md is the only file to edit. This script converts it with pandoc (pypandoc-binary) and
iclr_pandoc.latex using natbib citations from references.bib, builds report.pdf with latexmk in a
temporary directory (no LaTeX byproducts are left in this folder), and prints the page on which
the main text ends (the 8-page limit excludes references, statements and appendix) and the total.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pypandoc

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
TEX_HEADER = "% GENERATED FILE -- DO NOT EDIT. Edit report.md and run build_report.py.\n"
SUPPORT = ["references.bib", "iclr2025_conference.sty", "iclr2025_conference.bst"]


def page_of(aux: str, label: str) -> int:
    match = re.search(r"\\newlabel\{" + re.escape(label) + r"\}\{\{[^}]*\}\{(\d+)\}", aux)
    if not match:
        raise RuntimeError(f"label {label!r} not found in the aux file")
    return int(match.group(1))


def main() -> int:
    tex = pypandoc.convert_file(
        str(HERE / "report.md"),
        "latex",
        format="markdown",
        extra_args=["--standalone", f"--template={HERE / 'iclr_pandoc.latex'}", "--natbib",
                    "--top-level-division=section", "--wrap=preserve", "--columns=200"],
    )
    (HERE / "report.tex").write_text(TEX_HEADER + tex, encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="final_report_") as build_dir:
        for name in ["report.tex", *SUPPORT]:
            shutil.copy2(HERE / name, Path(build_dir) / name)
        if (HERE / "figures").exists():
            shutil.copytree(HERE / "figures", Path(build_dir) / "figures")
        proc = subprocess.run(["latexmk", "-pdf", "-interaction=nonstopmode", "-halt-on-error", "report.tex"],
                              cwd=build_dir, capture_output=True, text=True)
        if proc.returncode != 0:
            sys.stdout.write(proc.stdout[-4000:])
            raise SystemExit("latexmk failed")
        aux = (Path(build_dir) / "report.aux").read_text(encoding="utf-8")
        shutil.copy2(Path(build_dir) / "report.pdf", HERE / "report.pdf")
    main_end, refs, total = page_of(aux, "mainend"), page_of(aux, "referencesend"), page_of(aux, "reportlastpage")
    print(f"report.pdf: main text ends on page {main_end} (limit 8); references end page {refs}; total {total} pages")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
