// Fixtures for the ILLUSTRATIVE data source.
//
// Parameter values below are the Round 1 methodology's documented inputs (docs/methodology.md
// §2.2, §7.1–7.2), each with its cited source. None is VERIFIED in this fixture; verification is a curator's
// primary-source read (team decision, 4 Dec). Values marked source_required are real open gaps from the methodology.
import type {
  Coverage,
  Pair,
  ParameterDef,
  Powertrain,
  QualityFields,
  Segment,
  SourceRef,
  Variant,
} from "../api/types";
import seed from "./seedRecords.generated.json" with { type: "json" };

export const DATASET_VERSION = "seed-v0.1 (draft)";

const q = (p: Partial<QualityFields>): QualityFields => ({
  source_type: "government",
  verification: "unverified",
  origin: "india",
  transformation: "none",
  estimation_basis: "measured",
  publication_status: "draft",
  ...p,
});

export const SOURCES: Record<string, SourceRef> = {
  cea_v22: {
    id: "src-cea-v22",
    citation_key: "cea-co2-v22",
    title: "CO2 Baseline Database for the Indian Power Sector, User Guide",
    publisher: "Central Electricity Authority",
    edition: "Version 22.0",
    locator: "Appendix C, Table B (FY 2025-26, incl. imports)",
    licence_code: "GOI-PUBLICATION",
  },
  cea_v20: {
    id: "src-cea-v20",
    citation_key: "cea-co2-v20",
    title: "CO2 Baseline Database for the Indian Power Sector, User Guide",
    publisher: "Central Electricity Authority",
    edition: "Version 20.0",
    locator: "Appendix C, Table B (FY 2023-24, incl. imports)",
    licence_code: "GOI-PUBLICATION",
  },
  cea_gr: {
    id: "src-cea-gr-2025",
    citation_key: "cea-general-review-2025",
    title: "All India Electricity Statistics, General Review 2025",
    publisher: "Central Electricity Authority",
    locator: "T&D losses, FY 2023-24",
    licence_code: "GOI-PUBLICATION",
  },
  autocar: {
    id: "src-autocar-nexon-ev-45",
    citation_key: "thakur-2024-autocar",
    title: "Tata Nexon EV 45 real world range tested, explained",
    publisher: "Autocar India",
    edition: "18 November 2024",
    locator: "City and highway efficiency results",
    licence_code: "CITED-FACT",
  },
  tata_manual: {
    id: "src-tata-nexon-ev-manual",
    citation_key: "tata-2025-nexon-ev-manual",
    title: "Nexon.ev Owner's Manual",
    publisher: "Tata Motors",
    edition: "July 2025 revision",
    locator: "Technical Specifications, printed pp. 279–282",
    licence_code: "CITED-FACT",
  },
  tata_petrol: {
    id: "src-tata-nexon-petrol-spec",
    citation_key: "tata-nexon-petrol-spec",
    title: "Nexon petrol specification sheet / listing",
    publisher: "Tata Motors; Autocar India",
    locator: "Claimed fuel economy (to confirm)",
    licence_code: "CITED-FACT",
  },
  ipcc_2006: {
    id: "src-ipcc-2006-v2",
    citation_key: "ipcc-2006-v2-ch1",
    title: "2006 IPCC Guidelines for National Greenhouse Gas Inventories, Vol. 2: Energy",
    publisher: "IPCC",
    locator: "Motor gasoline: 69.3 kg CO2/GJ; NCV 44.3 MJ/kg",
    licence_code: "CITED-VALUE",
  },
  icct_2021: {
    id: "src-icct-bieker-2021",
    citation_key: "icct-bieker-2021-global-lca",
    title: "A global comparison of the life-cycle greenhouse gas emissions of combustion engine and electric passenger cars",
    publisher: "International Council on Clean Transportation (ICCT)",
    edition: "White paper, July 2021",
    locator: "India appendix, additional charging losses of 15%; PDF page 76",
    licence_code: "ICCT-PUBLICATION",
  },
  bpcl_is2796: {
    id: "src-bpcl-is2796-2017",
    citation_key: "bpcl-ms-is2796-2017",
    title: "MS IS 2796: 2017 Requirements",
    publisher: "Bharat Petroleum Corporation Limited (BPCL)",
    locator: "Sl. No. 3, Density @ 15°C, 720–775 kg/m³; page 1",
    licence_code: "OMC-PRODUCT-SPEC",
  },
  teri_2026: {
    id: "src-teri-2026-lca-rating",
    citation_key: "teri-2026-lca-rating",
    title: "Life Cycle Assessment Based Rating Framework for Four-Wheeler Passenger Vehicles",
    publisher: "The Energy and Resources Institute (TERI)",
    edition: "2026",
    locator: "Maintenance assumptions: lifetime of 150,000 km or 15 years; PDF page 59",
    licence_code: "TERI-PUBLICATION",
  },
  kim_2016: {
    id: "src-kim-2016",
    citation_key: "kim-2016-est",
    title: "Cradle-to-gate emissions from a commercial electric vehicle Li-ion battery",
    publisher: "Environmental Science & Technology 50(14)",
    locator: "24 kWh commercial pack, 140 kg CO2e/kWh",
    licence_code: "CITED-VALUE",
  },
  niti_ethanol: {
    id: "src-niti-ethanol-roadmap-2021",
    citation_key: "niti-ethanol-roadmap-2021",
    title: "Roadmap for Ethanol Blending in India 2020-25 (Report of the Expert Committee)",
    publisher: "NITI Aayog",
    edition: "2021",
    locator: "Section on vehicle compatibility, sentence beginning 'When using E20'; PDF page 12",
    licence_code: "GOI-PUBLICATION",
  },
  mopng: {
    id: "src-mopng-so860",
    citation_key: "gazette-so-860e-2026",
    title: "Notification S.O. 860(E): ethanol-blended petrol up to E20",
    publisher: "Ministry of Petroleum and Natural Gas",
    edition: "17 February 2026",
    locator: "E20, minimum RON 95, from 1 April 2026",
    licence_code: "GOI-PUBLICATION",
  },
};

/** Source URLs come from Track 1's registry (data/records/sources.yaml), never typed here. */
const REGISTRY = new Map(seed.sources.map((s) => [s.citation_key, s]));
for (const s of Object.values(SOURCES)) s.url = REGISTRY.get(s.citation_key)?.url ?? null;

/** Fixture sources that have no entry in sources.yaml yet (Track 1 to add). */
export const UNREGISTERED_SOURCES = Object.values(SOURCES)
  .filter((s) => !REGISTRY.has(s.citation_key))
  .map((s) => s.citation_key)
  .sort();

export const SEGMENTS: Segment[] = [
  {
    code: "2W",
    name: "Two-wheelers",
    regulatory_codes: ["L1", "L2"],
    tier: "B",
    subcategories: [
      { code: "2W_SCOOTER", name: "Scooter", functional_unit: "vehicle_km" },
      { code: "2W_MOTORCYCLE", name: "Motorcycle", functional_unit: "vehicle_km" },
    ],
  },
  {
    code: "3W",
    name: "Three-wheelers",
    regulatory_codes: ["L5"],
    tier: "C",
    subcategories: [
      { code: "3W_PASSENGER", name: "Passenger auto (L5M)", functional_unit: "passenger_km" },
      { code: "3W_ERICKSHAW", name: "E-rickshaw", functional_unit: "passenger_km" },
    ],
  },
  {
    code: "CAR",
    name: "Passenger cars",
    regulatory_codes: ["M1"],
    tier: "A",
    subcategories: [
      { code: "CAR_HATCHBACK", name: "Hatchback", functional_unit: "vehicle_km" },
      { code: "CAR_COMPACT_SUV", name: "Compact SUV", functional_unit: "vehicle_km" },
      { code: "CAR_SEDAN", name: "Sedan", functional_unit: "vehicle_km" },
    ],
  },
  {
    code: "BUS",
    name: "Buses",
    regulatory_codes: ["M2", "M3"],
    tier: "C",
    subcategories: [{ code: "BUS_CITY", name: "City bus", functional_unit: "passenger_km" }],
  },
  {
    code: "LGV",
    name: "Light goods",
    regulatory_codes: ["N1"],
    tier: "C",
    subcategories: [{ code: "LGV_VAN", name: "Small goods van", functional_unit: "tonne_km" }],
  },
  {
    code: "MHGV",
    name: "Medium & heavy goods",
    regulatory_codes: ["N2", "N3"],
    tier: "C",
    subcategories: [{ code: "MHGV_RIGID", name: "Rigid truck", functional_unit: "tonne_km" }],
  },
];

export const POWERTRAINS: Powertrain[] = [
  ["ICE_PETROL", "ICE petrol"],
  ["ICE_DIESEL", "ICE diesel"],
  ["CNG", "CNG"],
  ["LPG", "LPG"],
  ["FFV", "Ethanol flex-fuel"],
  ["HEV", "Hybrid (mild or full)"],
  ["PHEV", "Plug-in hybrid"],
  ["BEV", "Battery electric"],
  ["FCEV", "Fuel cell (hydrogen)"],
].map(([code, name]) => ({ code, name }));

/**
 * Required use-phase parameters by segment, from the Round 1 abstract §5.3 (category profiles).
 * Every Tier B/C pair also lacks sourced emission data, a composition template and a pinned variant.
 * The API serves these from category_profile.required_parameters once that table is seeded.
 */
const SEGMENT_INPUTS: Record<string, string[]> = {
  "2W": ["Lifetime km", "Real-world economy", "Charging efficiency"],
  "3W": ["High daily distance", "Occupancy or payload"],
  CAR: ["Lifetime by use profile", "Real-world adjustment"],
  BUS: ["Load factor", "Route duty cycle", "Depot charging losses"],
  LGV: ["Payload", "Utilisation", "Empty running"],
  MHGV: ["GVW class", "Payload", "Empty running", "Highway share"],
};
const PENDING_COMMON = ["Sourced emission data", "Composition template", "Pinned variant"];
const segmentOf = (sub: string) => sub.split("_")[0];

const BASE_PAIRS: Pair[] = [
  { subcategory_code: "CAR_COMPACT_SUV", powertrain_code: "ICE_PETROL", tier: "A", status: "planned_mvp" },
  { subcategory_code: "CAR_COMPACT_SUV", powertrain_code: "BEV", tier: "A", status: "planned_mvp" },
  { subcategory_code: "2W_SCOOTER", powertrain_code: "ICE_PETROL", tier: "B", status: "stretch_goal" },
  { subcategory_code: "2W_SCOOTER", powertrain_code: "BEV", tier: "B", status: "stretch_goal" },
  ...(
    [
      ["CAR_HATCHBACK", ["ICE_PETROL", "CNG", "BEV"]],
      ["CAR_COMPACT_SUV", ["ICE_DIESEL", "CNG", "HEV", "PHEV"]],
      ["CAR_SEDAN", ["ICE_PETROL", "HEV", "BEV"]],
      ["2W_MOTORCYCLE", ["ICE_PETROL", "FFV", "BEV"]],
      ["3W_PASSENGER", ["CNG", "LPG", "BEV"]],
      ["3W_ERICKSHAW", ["BEV"]],
      ["BUS_CITY", ["ICE_DIESEL", "CNG", "BEV", "FCEV"]],
      ["LGV_VAN", ["ICE_DIESEL", "CNG", "BEV"]],
      ["MHGV_RIGID", ["ICE_DIESEL", "CNG", "BEV", "FCEV"]],
    ] as [string, string[]][]
  ).flatMap(([sub, pts]) =>
    pts.map((pt): Pair => ({ subcategory_code: sub, powertrain_code: pt, tier: "C", status: "data_pending" })),
  ),
];

export const PAIRS: Pair[] = BASE_PAIRS.map((p) =>
  p.tier === "A" ? p : { ...p, required_inputs: [...PENDING_COMMON, ...(SEGMENT_INPUTS[segmentOf(p.subcategory_code)] ?? [])] },
);

export const VARIANTS: Variant[] = [
  {
    id: "var-nexon-petrol-12t-mt",
    subcategory_code: "CAR_COMPACT_SUV",
    powertrain_code: "ICE_PETROL",
    sub_type: "E20 reference blend",
    make: "Tata",
    model: "Nexon",
    variant: "1.2 L turbo petrol, manual",
    model_year: null,
    kerb_weight_kg: null, // to confirm: listings disagree
    functional_unit: "vehicle_km",
    dataset_version: DATASET_VERSION,
  },
  {
    id: "var-nexon-ev-45",
    subcategory_code: "CAR_COMPACT_SUV",
    powertrain_code: "BEV",
    sub_type: "LFP",
    make: "Tata",
    model: "Nexon.ev",
    variant: "45 kWh (Option I), PMSM 106 kW, FWD",
    model_year: 2025,
    kerb_weight_kg: 1585,
    functional_unit: "vehicle_km",
    dataset_version: DATASET_VERSION,
  },
];

export const PARAMETERS: ParameterDef[] = [
  {
    code: "lifetime_km",
    label: "Lifetime distance",
    unit: "km",
    base: 150_000,
    low: 150_000,
    high: 200_000,
    step: 5_000,
    applies_to: [],
    status: "sourced",
    why: "Lifetime distance is one of the strongest drivers of per-km results; taxi use differs sharply from private use.",
    source: SOURCES.teri_2026,
    quality: q({ source_type: "industry", verification: "verified", estimation_basis: "estimated" }),
    note: "Team decision (Track 1 record lifetime_km): 150,000 km over 15 years; sensitivity cases up to 200,000 km.",
  },
  {
    code: "grid_ef",
    label: "Grid emission factor",
    unit: "kg CO2/kWh",
    base: 0.675,
    low: 0.675,
    high: 0.727,
    step: 0.001,
    applies_to: ["BEV"],
    status: "sourced",
    why: "The grid factor is where published India studies diverge most. CEA covers CO2 at generation only, so the base case compares combustion CO2 on both sides.",
    source: SOURCES.cea_v22,
    quality: q({ verification: "verified" }),
    note: "High bound: CEA V20.0 value for FY 2023-24 (0.727). Grid factors are stored by version, fiscal year and import basis (C-001).",
  },
  {
    code: "lambda_td",
    label: "T&D losses",
    unit: "fraction",
    base: 0.1763,
    low: null,
    high: null,
    step: 0.0001,
    applies_to: ["BEV"],
    status: "sourced",
    why: "Electricity lost between generation and the wall socket must still be generated.",
    source: SOURCES.cea_gr,
    quality: q({ verification: "verified" }),
    note: "FY 2023-24; grid factor is FY 2025-26, so a one-to-two-year gap is shown on the result.",
  },
  {
    code: "eta_batt",
    label: "EV battery-side efficiency",
    unit: "km/kWh",
    base: 7.785,
    low: 7.67,
    high: 7.9,
    step: 0.01,
    applies_to: ["BEV"],
    status: "sourced",
    why: "Distance per kWh drawn from the battery. A real-world road test, so the real-world ratio is 1.",
    source: SOURCES.autocar,
    quality: q({ source_type: "industry", estimation_basis: "measured" }),
    note: "Base is the midpoint of 7.67 (highway) and 7.9 (city).",
  },
  {
    code: "eta_chg",
    label: "Charging efficiency",
    unit: "fraction",
    base: 0.87,
    low: 0.8,
    high: 0.95,
    step: 0.005,
    applies_to: ["BEV"],
    status: "sourced",
    why: "Wall-side energy = battery-side energy ÷ charging efficiency. It is sourced separately from the road test.",
    source: SOURCES.icct_2021,
    quality: q({ source_type: "industry", verification: "verified", transformation: "derived", estimation_basis: "estimated" }),
    note: "Team decision (Track 1 record charging_efficiency): 15% charging losses, so 1 ÷ 1.15 ≈ 0.87.",
  },
  {
    code: "fe_test",
    label: "Petrol test-cycle fuel economy",
    unit: "km/L",
    base: 17.44,
    low: 13,
    high: 17.44,
    step: 0.01,
    applies_to: ["ICE_PETROL"],
    status: "sourced",
    why: "Litres burned per km drive the petrol use stage.",
    source: SOURCES.tata_petrol,
    quality: q({ source_type: "manufacturer" }),
    note: "Claimed figure; test standard still to confirm. Low bound: owner-reported real-world economy.",
  },
  {
    code: "k_rw",
    label: "Real-world-to-test ratio (petrol)",
    unit: "ratio",
    base: null,
    low: null,
    high: null,
    step: 0.01,
    applies_to: ["ICE_PETROL"],
    status: "source_required",
    why: "Applied once to test-cycle economy. It must come from paired test and real-world data for the same model.",
    source: null,
    quality: null,
  },
  {
    code: "density",
    label: "Petrol density",
    unit: "kg/L",
    base: 0.7475,
    low: 0.72,
    high: 0.775,
    step: 0.0005,
    applies_to: ["ICE_PETROL"],
    status: "sourced",
    why: "Tailpipe CO2 is derived: EF × NCV × density × petrol share.",
    source: SOURCES.bpcl_is2796,
    quality: q({ source_type: "industry", verification: "verified", transformation: "derived", estimation_basis: "estimated" }),
    note: "Team decision (Track 1 record petrol_density): 747.5 kg/m³, the midpoint of the IS 2796 range 720–775.",
  },
  {
    code: "ef_fuel",
    label: "Petrol CO2 emission factor",
    unit: "kg CO2/GJ",
    base: 69.3,
    low: 67.5,
    high: 73,
    step: 0.1,
    applies_to: ["ICE_PETROL"],
    status: "sourced",
    why: "IPCC default carbon content of motor gasoline.",
    source: SOURCES.ipcc_2006,
    quality: q({ source_type: "government", verification: "verified", origin: "foreign_or_generic", transformation: "none" }),
  },
  {
    code: "ncv",
    label: "Petrol net calorific value",
    unit: "MJ/kg",
    base: 44.3,
    low: 42.5,
    high: 44.8,
    step: 0.1,
    applies_to: ["ICE_PETROL"],
    status: "sourced",
    why: "Energy content per kg of the petrol component.",
    source: SOURCES.ipcc_2006,
    quality: q({ source_type: "government", verification: "verified", origin: "foreign_or_generic", transformation: "none" }),
  },
  {
    code: "e20_fe_penalty_e20_tuned",
    label: "E20 fuel-economy loss",
    unit: "fraction",
    base: 0.015,
    low: 0.01,
    high: 0.02,
    step: 0.001,
    applies_to: ["ICE_PETROL"],
    status: "sourced",
    why: "Ethanol carries less energy per litre, so E20 burns more litres per km. Applied only in the E20 scenario.",
    source: SOURCES.niti_ethanol,
    quality: q({ verification: "verified", transformation: "derived", estimation_basis: "estimated" }),
    note: "Track 1 record e20_fe_penalty_e20_tuned: midpoint of NITI's 1-2% for cars calibrated for E20. A car tuned for E10 loses 6-7% (record e20_fe_penalty_e10_tuned). The theoretical energy-content step waits for sourced ethanol density and NCV.",
  },
  {
    code: "battery_kwh",
    label: "Battery capacity",
    unit: "kWh",
    base: 45,
    low: null,
    high: null,
    step: 1,
    applies_to: ["BEV"],
    status: "sourced",
    why: "Battery production emissions scale with pack capacity.",
    source: SOURCES.tata_manual,
    quality: q({ source_type: "manufacturer" }),
  },
  {
    code: "battery_ef",
    label: "Battery production factor",
    unit: "kg CO2e/kWh",
    base: 140,
    low: 70,
    high: 210,
    step: 1,
    applies_to: ["BEV"],
    status: "sourced",
    why: "Pack production is the largest fixed burden for an EV. This value is a PROXY: a 24 kWh commercial pack, not the Nexon.ev's LFP chemistry.",
    source: SOURCES.kim_2016,
    quality: q({ source_type: "peer_reviewed", origin: "foreign_or_generic", transformation: "none" }),
    note: "Range 0.5–1.5 × pinned value (methodology §7.2).",
  },
];

export const COVERAGE: Record<string, Coverage> = {
  "var-nexon-petrol-12t-mt": {
    variant_id: "var-nexon-petrol-12t-mt",
    complete: false,
    gaps: [
      {
        code: "kerb_weight_kg",
        label: "Petrol kerb weight",
        stage: "materials",
        reason: "Listings disagree; confirm from manufacturer documents before composition can be scaled.",
        assumable: true,
        unit: "kg",
      },
      {
        code: "refrigerant_charge",
        label: "Petrol AC refrigerant charge",
        stage: "use",
        reason: "Needed for refrigerant leakage (SAE J2727); not yet read from the owner's manual.",
        assumable: true,
        unit: "g",
      },
      {
        code: "k_rw",
        label: "Real-world-to-test ratio",
        stage: "parameter",
        reason: "No paired test and real-world data sourced yet for the Nexon petrol.",
        assumable: true,
        unit: "ratio",
        hint: "Usually below 1. Use 1 only if the economy figure is already real-world.",
      },
    ],
  },
  "var-nexon-ev-45": {
    variant_id: "var-nexon-ev-45",
    complete: true,
    gaps: [],
  },
};
