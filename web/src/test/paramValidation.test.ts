import { describe, expect, it } from "vitest";
import { rangeError, validate } from "../pages/cockpit/params";

// Each rule mirrors api/app/schemas.py: a value the API would refuse must be caught in the field.
describe("parameter validation matches the API's rules", () => {
  it("refuses an empty or non-numeric field", () => {
    expect(validate(NaN, "km/kWh", "eta_batt")).toBe("Enter a number.");
  });

  it("keeps the real-world ratio and charging efficiency within (0, 1]", () => {
    expect(validate(1.2, "ratio", "k_rw")).toMatch(/at most 1/);
    expect(validate(1, "ratio", "k_rw")).toBeNull();
    expect(validate(0.88, "fraction", "eta_chg")).toBeNull();
  });

  it("keeps T&D losses below 1", () => {
    expect(validate(1, "fraction", "lambda_td")).toMatch(/below 1/);
    expect(validate(0.18, "fraction", "lambda_td")).toBeNull();
  });

  it("still applies the unit bounds", () => {
    expect(validate(25, "km/kWh", "eta_batt")).toMatch(/between/);
    expect(validate(6.5, "km/kWh", "eta_batt")).toBeNull();
  });
});

describe("sourced range", () => {
  const p = { code: "eta_batt", low: 5.5, high: 7.5, unit: "km/kWh" };
  it("refuses an adjusted value outside the sourced range, as the calculation does", () => {
    expect(rangeError(p, 8)).toMatch(/within the sourced range/);
    expect(rangeError(p, 6.5)).toBeNull();
  });
  it("leaves lifetime alone: it is a scenario setting", () => {
    expect(rangeError({ ...p, code: "lifetime_km", low: 100_000, high: 200_000 }, 300_000)).toBeNull();
  });
});
