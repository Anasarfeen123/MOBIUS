import { describe, expect, it } from "vitest";
import { validate } from "../pages/cockpit/params";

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
