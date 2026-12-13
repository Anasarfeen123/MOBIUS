# Extraction benchmark results (smoke test)

Run on 12 Dec 2026 on the two public Gazette PDFs (ELV Rules 2025, Battery Waste Management Rules 2022). 9 gold items (6 table cells, 3 prose). The other files in this folder are score.py output, unedited.

- gemini-3.5-flash-2026-12-12.md: tools/extraction/extract.py, Gemini backend, default model gemini-3.5-flash.
- rules-baseline-2026-12-12.md: the no-key --mode rules baseline (run with the previous revision of extract.py; the later change only affects the quote check).

Limits: n=9, so intervals are wide. False-acceptance and scanned pages are not evaluated (no reviewer decisions, no scanned gold items). There is no OCR. Boundary has little discriminating power because every gold item is end_of_life. Confidence "high" means the quote is on the cited page and contains the value, not that the rule is still in force: the recovery-90% proposal is "high" although rule 10(4) was omitted by S.O. 4669(E).
