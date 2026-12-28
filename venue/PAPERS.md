# Conference papers from the BenchFuzz study (drafts, December 2026)

The long report (`report_v0.4/main.tex`, on Zenodo) stays the complete record. The research is split into three
conference papers. Each has its own results, so no two papers share a contribution. All three share
`generated/` (macros written by the code repository's tools).

| file | paper | main contribution | candidate venues (check the dates) |
|---|---|---|---|
| `venue.tex` | A. Every Miss Explained | benchmark audit (13 published conditionals can never be activated), per-bug miss diagnosis, remedies, account of all 60 published bugs | USENIX Security '27 (Encarsia's venue; cycle around late January 2027), ACM CCS 2027 |
| `sink.tex` | B. Read the Sink, Not the Name | diagnosis by sink; PMP, mstatus, breakpoint, compressed-instruction and flag-isolated FP, straddling-fetch and TSR generators (57 survivors killed, compares and min/max and stacked branches included); the cone continued to the outputs the SoC reads proves 30 BOOM survivors unkillable; BOOM divider ignores static rounding modes, and the filter that drops its divisions hid 7 divider survivors (12 of 16 killed with dynamic-mode division); LLM-from-diff negative baseline | ICCAD 2027 (deadline around April), DAC 2028 |
| `timing.tex` | C. What an ISA Oracle Cannot See | timing oracle against the bug-free RTL; timing-only (25 Rocket) and counter-only (BOOM) mutants; where masked effects stop | ITC 2027, DATE 2028, VTS 2028 |

Rules for keeping them apart:
- A uses the timing oracle only for the three published misses. The survivor study is in C.
- A mentions sinks in one sentence; the method and its results are in B.
- B cites C for the survivor population. C cites B for the BOOM FP survivors.

Before submission:
- Confirm each deadline, page limit and anonymity rule on the official call for papers.
- Anonymise (author block, self-citations in third person).
- Move to the venue's template.
- Expand B and C to the venue's page limit: related work, a figure each, and the per-mutant tables from
  `results/v0.9/{pmpx,fcvx,timing}`.

Build locally: `tectonic -X compile <file>.tex` from this folder (replace `fontenc` with `fontspec` if T1 fonts are missing).
None of these files is named `main.tex`, so they do not trigger the Zenodo workflow.
