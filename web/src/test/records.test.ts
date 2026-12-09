import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import seed from "../data/seedRecords.generated.json";

// seedRecords.generated.json ships in the public web bundle.
// licences.yaml entries start with "- code:"; read each entry's redistribution flag.
const closedCodes = (yaml: string) =>
  new Set(
    yaml
      .split(/^- code:/m)
      .slice(1)
      .filter((entry) => /^\s*may_redistribute_values:\s*false\b/m.test(entry))
      .map((entry) => entry.split("\n")[0].trim()),
  );

const closed = closedCodes(readFileSync(join(__dirname, "../../../data/records/licences.yaml"), "utf8"));

describe("seed records bundle", () => {
  it("knows which licences forbid redistributing values", () => {
    // Parser check on a fixed sample, so it does not depend on the current licence decisions
    // (since 8 Dec 2026 every licence in licences.yaml is open for isolated values).
    const sample = closedCodes(
      "- code: OPEN-ONE\n  may_redistribute_values: true\n\n- code: CLOSED-ONE\n  may_redistribute_values: false\n",
    );
    expect(sample.has("CLOSED-ONE")).toBe(true);
    expect(sample.has("OPEN-ONE")).toBe(false);
    expect(closed.has("TATA-ANNUAL-REPORT")).toBe(false);
    expect(closed.has("GOI-PUBLICATION")).toBe(false);
  });

  it("carries no value, range, locator, notes or transformation note from a licence that forbids redistributing values", () => {
    for (const r of seed.records) {
      if (!r.source.licence || !closed.has(r.source.licence)) continue;
      expect(r.withheld, r.code).toBeTruthy();
      expect([r.value, r.range, r.source.locator, r.notes, r.transformation_note], r.code).toEqual([null, null, null, null, null]);
      expect(r.alternatives, r.code).toEqual([]);
    }
  });
});
