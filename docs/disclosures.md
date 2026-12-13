# Disclosures (competition rules 4–6)

**AI tools.** The team used Claude and OpenAI Codex to assist with development, testing, source research, source audits and documentation. The calculation engine is rule-based.

**AI-assisted extraction.** The extraction tool can use Google Gemini to propose a value, unit, system boundary and page locator from a preserved source. A Track 1 curator checks each proposed value against the primary source before the record can be marked **VERIFIED**. The 12 December 2026 benchmark covered nine items across two public Gazette PDFs. Scanned pages and false acceptance remain unmeasured. [Benchmark results](../tools/extraction/benchmark/results/README.md)

**AI-extracted data.** Open India Emission Factors is described by its author as AI-extracted. Every value used is checked against its primary source.

**Software.** openLCA, olca-ipc, olca-schema, PostgreSQL, FastAPI, React, Vite, Docker. See [`../NOTICE`](../NOTICE).

**Track 3 AI assistance (5 December 2026).** Codex assisted with local code changes, document text extraction, source-file inventory, tests and this status report. It did not independently verify extracted research numbers or complete the curator source review required before a record is marked verified. No production vehicle values were added in this session.

**Synthetic data.** The Track 3 API and numerical tests include a clearly labelled synthetic vehicle and synthetic contributions in a disposable test database. These are test fixtures, not production results. Estimated production compositions, when added, must be labelled ESTIMATED.
