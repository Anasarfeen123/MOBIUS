// DEMO FIXTURE. Fixed text for the correction / version-comparison demo (Track 5).
// Nothing here is read from, or written to, the database or the API. The entries are modelled on
// corrections the project has reviewed. They are not live dataset records and carry no real record codes.

export interface DemoState {
  value: string;
  status: string;
  source: string;
  locator: string;
}

export interface DemoRecord {
  code: string;
  label: string;
  kind: string;
  reason: string;
  before: DemoState;
  after: DemoState;
}

export const DEMO_FIELDS: readonly (readonly [keyof DemoState, string])[] = [
  ["value", "Value"],
  ["status", "Status"],
  ["source", "Source"],
  ["locator", "Locator"],
];

export const DEMO_RECORDS: DemoRecord[] = [
  {
    code: "demo-bwm-ev-recovery",
    label: "Battery recovery target, electric vehicles, from 2026-27",
    kind: "Withdrawn after an amendment",
    reason:
      "The amendment omitted the rule that held this table, so the record no longer describes a rule in force. " +
      "The earlier value stays in the earlier version: a published version never changes.",
    before: {
      value: "90 % of battery dry weight",
      status: "Verified",
      source: "Battery Waste Management Rules, 2022 (original text)",
      locator: "Rule 10(4) table, Electric Vehicle row; PDF page 6",
    },
    after: {
      value: "No value (withdrawn)",
      status: "Withdrawn",
      source: "S.O. 4669(E), October 2023",
      locator: "Item 6(c): sub-rules (4) and (5) of rule 10 omitted; printed page 9",
    },
  },
  {
    code: "demo-elv-steel-2025-26",
    label: "Steel scrap use, non-transport vehicles, FY 2025-26",
    kind: "Unit form normalised",
    reason:
      "The rules print a percent and the project stores shares as fractions. The two forms are the same fact. " +
      "A wrong scale, such as 8 stored as a fraction, would be an error.",
    before: {
      value: "8 %",
      status: "Verified",
      source: "ELV Rules, 2025 (Schedule)",
      locator: "Table (i), row 2025-26; PDF page 30",
    },
    after: {
      value: "0.08 (fraction)",
      status: "Verified",
      source: "ELV Rules, 2025 (Schedule)",
      locator: "Table (i), row 2025-26; PDF page 30",
    },
  },
  {
    code: "demo-bwm-ev-recycled-content-2030-31",
    label: "Recycled content, electric vehicle batteries, from 2030-31",
    kind: "Citation updated, value unchanged",
    reason:
      "A later amendment substituted the table and the electric-vehicle row still reads 20 % for 2030-31. " +
      "The number stays the same and the record now cites the table in force.",
    before: {
      value: "20 % of dry weight",
      status: "Verified",
      source: "Battery Waste Management Rules, 2022 (original text)",
      locator: "Rule 4(14) table, Electric Vehicle row, 2030-31; PDF page 4",
    },
    after: {
      value: "20 % of dry weight",
      status: "Verified",
      source: "S.O. 2374(E), June 2024 (substituted Rule 4(14) table)",
      locator: "Rule 4(14) table, Electric Vehicle row, 2030-31",
    },
  },
];

/** The fields whose text differs between the two demo versions. */
export function changedFields(record: DemoRecord) {
  return DEMO_FIELDS.filter(([key]) => record.before[key] !== record.after[key]);
}
