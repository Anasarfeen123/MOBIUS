// Contract examples for Track 3: every proposed /api/v1 response, generated from the
// ILLUSTRATIVE source and written to docs/api-examples/. If a type changes, update with
// `npx vitest run -u` and review the diff with Track 3.
import { describe, expect, it } from "vitest";
import { MockSource } from "../data/mockSource";
import { EXAMPLES } from "../data/examples";
import { DEFAULT_SCENARIO } from "../context/AssessmentContext";

const DIR = "../../../docs/api-examples";
const stable = (v: unknown) =>
  JSON.stringify(
    v,
    (k, x) => (k === "created_at" || k === "finished_at" ? (x ? "2026-12-01T00:00:00.000Z" : x) : typeof x === "number" ? Math.round(x * 1e6) / 1e6 : x),
    2,
  ) + "\n";

describe("API contract examples", () => {
  it("generates one example per proposed resource", async () => {
    const src = new MockSource(0);
    const scenario = { ...DEFAULT_SCENARIO, ...EXAMPLES[0].scenario };
    const [ice, ev] = EXAMPLES[0].variantIds;
    const runs = await Promise.all([ice, ev].map((id) => src.createRun({ variant_id: id, scenario })));
    for (const r of runs) {
      for (let i = 0; i < 100 && (await src.run(r.id)).status !== "succeeded"; i++) await new Promise((res) => setTimeout(res, 5));
    }
    const ids = runs.map((r) => r.id) as [string, string];
    const out: Record<string, unknown> = {
      "variants.json": await src.variants(),
      "parameters.json": await src.parameters(),
      "coverage.json": await src.coverage(ice),
      "run-create.request.json": { variant_id: ev, scenario },
      "run.json": await src.run(ids[1]),
      "run-result.json": await src.result(ids[1]),
      "comparison.json": await src.compare(ids),
      "tornado.json": await src.tornado(ids),
      "error-source-required.json": {
        error: { code: "SOURCE_REQUIRED", message: "3 input(s) still need a source or an explicit assumption.", details: {} },
      },
    };
    for (const [name, value] of Object.entries(out)) await expect(stable(value)).toMatchFileSnapshot(`${DIR}/${name}`);
  });

  it("refuses a run while gaps remain", async () => {
    const src = new MockSource(0);
    await expect(src.createRun({ variant_id: "var-nexon-petrol-12t-mt", scenario: DEFAULT_SCENARIO })).rejects.toMatchObject({ code: "SOURCE_REQUIRED" });
  });
});
