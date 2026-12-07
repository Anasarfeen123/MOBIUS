import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import seed from "../data/seedRecords.generated.json";

// seedRecords.generated.json ships in the public web bundle.
// licences.yaml entries start with "- code:"; read each entry's redistribution flag.
const closed = new Set(
  readFileSync(join(__dirname, "../../../data/records/licences.yaml"), "utf8")
    .split(/^- code:/m)
    .slice(1)
    .filter((entry) => /^\s*may_redistribute_values:\s*false\b/m.test(entry))
    .map((entry) => entry.split("\n")[0].trim()),
);

describe("seed records bundle", () => {
  it("knows which licences forbid redistributing values", () => {
    // Tata's reports and manuals are open since the 7 Dec team decision (data/records/licences.yaml).
    expect(closed.has("TATA-ANNUAL-REPORT")).toBe(false);
    expect(closed.has("TATA-OWNERS-MANUAL")).toBe(false);
    expect(closed.has("GOI-PUBLICATION")).toBe(true);
    expect(closed.has("IPCC-GUIDELINES")).toBe(true);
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
