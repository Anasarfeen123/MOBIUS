# AI-assisted extraction (should-have)

Owner: Track 5 (Siddharth).

Google Gemini can propose a value, unit, boundary and page locator from a preserved source document. A Track 1 curator checks each proposal against the primary source before the record can be marked **VERIFIED**. The lifecycle calculation engine is rule-based.

## Workflow

```bash
python -I tools/extraction/extract.py data/sources/<file>.pdf --out data/records/proposed/
```

Output is a draft record in the [record format](../../data/records/README.md) with `verification: unverified` and `extraction: {method: ai, model: ..., prompt_sha256: ...}`.

## Benchmark

Against a human-labelled set, report separately for **tables**, **prose** and **scanned pages**:

| Metric | Definition |
|---|---|
| Exact value match | Proposed value equals the labelled value |
| Unit accuracy | Proposed unit equals the labelled unit |
| Boundary classification | Proposed boundary tag equals the label |
| Locator accuracy | Page/table locator points at the labelled location |
| False-acceptance rate | Wrong proposals that passed a single reviewer |

The 12 December 2026 benchmark covered nine items across two public Gazette PDFs. The sample covered tables and prose. Scanned-page accuracy and false acceptance remain unmeasured. [Benchmark results](benchmark/results/README.md)
