# BenchFuzz paper v0.4 (IEEE conference format)

- `main.tex` - the paper (IEEEtran, two columns). Every number is a macro from `generated/results.tex`; every results table is
  `generated/tab_*.tex`; figures are `figures/fig_*.pdf` (PNG previews alongside).
- `comparison_report.md` - the same numbers in plain text, with the literature values and their sources.

Build: `pdflatex main.tex` twice (or `latexmk -pdf main.tex`, or upload this folder to Overleaf). No BibTeX run is needed
(the bibliography is inline). Packages: IEEEtran, graphicx, booktabs, tabularx, multirow, amsmath/amssymb, xcolor, url, tikz,
hyperref - all in TeX Live and MiKTeX.

Regenerate `generated/` and `figures/` from the evaluation logs: `python tools/compare_literature.py` in the repository.
