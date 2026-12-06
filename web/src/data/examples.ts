import type { Scenario } from "../api/types";

/**
 * Named example assessments for development and the ILLUSTRATIVE demo. They fill the open
 * SOURCE_REQUIRED gaps with explicit, labelled user assumptions. They are not sourced values.
 */
export interface ExampleAssessment {
  id: string;
  label: string;
  description: string;
  segment: string;
  subcategory: string;
  variantIds: string[];
  scenario: Partial<Scenario>;
}

export const EXAMPLES: ExampleAssessment[] = [
  {
    id: "nexon-pair",
    label: "Nexon petrol vs Nexon.ev",
    description: "Tier A pair over 150,000 km. The three open gaps are filled with labelled user assumptions.",
    segment: "CAR",
    subcategory: "CAR_COMPACT_SUV",
    variantIds: ["var-nexon-petrol-12t-mt", "var-nexon-ev-45"],
    scenario: {
      overrides: { k_rw: 0.85, kerb_weight_kg: 1250, refrigerant_charge: 500 },
      user_assumptions: ["k_rw", "kerb_weight_kg", "refrigerant_charge"],
    },
  },
];
