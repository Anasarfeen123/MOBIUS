/*
  Plain-language meanings for the words a first-time visitor meets in the simulation. Definitions
  only: no figures live here, so nothing in this file can drift from the records.
*/
import { LABEL_MEANING } from "./quality";

export const GLOSSARY = {
  segment: {
    term: "Segment",
    text: "A vehicle class aligned with India's motor vehicle categories: L for two- and three-wheelers, M for passenger vehicles, N for goods vehicles.",
  },
  tier: {
    term: "Planned MVP, stretch goal, data pending",
    text: "Planned MVP is the pair MOBIUS calculates first. Stretch goal comes next if time allows. Data pending is in the taxonomy, without emission data yet.",
  },
  functional_unit: {
    term: "Functional unit",
    text: "The unit every result is expressed in, so vehicles are compared fairly: per vehicle-km, per passenger-km or per tonne-km. Vehicles in different units are never compared.",
  },
  lifecycle: {
    term: "Lifecycle",
    text: "Cradle to grave in seven stages: materials, components and battery, assembly, distribution, use, maintenance and end of life.",
  },
  co2e: {
    term: "CO2e",
    text: "CO2-equivalent: every greenhouse gas expressed as the amount of CO2 that causes the same warming over 100 years (IPCC AR6 GWP100).",
  },
  grid_factor: {
    term: "Grid emission factor",
    text: "Kilograms of CO2 released for each kWh generated on India's grid. MOBIUS takes it from the Central Electricity Authority's CO2 Baseline Database.",
  },
  cea: {
    term: "CEA",
    text: "Central Electricity Authority, the Government of India body that publishes the national grid CO2 baseline database.",
  },
  td_losses: {
    term: "T&D losses",
    text: "Transmission and distribution losses: electricity lost between the power station and the socket. It still has to be generated, so it adds to charging emissions.",
  },
  ethanol_blend: {
    term: "Ethanol blend",
    text: "Petrol mixed with ethanol. E20 is up to 20% ethanol by volume, E10 up to 10%, and E0 is pure petrol.",
  },
  biogenic: {
    term: "Biogenic CO2",
    text: "Carbon that crops took from the air as they grew. Burning ethanol returns it, so its combustion CO2 is not counted as fossil emissions.",
  },
  full_chain: {
    term: "Full chain",
    text: "Adds the emissions of producing and delivering energy: extracting and refining fuel (well-to-tank), methane and nitrous oxide, and the upstream supply chain of electricity.",
  },
  battery_replacement: {
    term: "Battery replacement",
    text: "Replacing the traction battery once during the vehicle's life adds the production emissions of a second pack.",
  },
  occupancy: {
    term: "Occupancy",
    text: "How many people travel in the vehicle on average. Results per passenger-km divide the vehicle-km figure by this number.",
  },
  base_case: {
    term: "Base case",
    text: "The Round 1 default settings every comparison starts from. Anything you change is counted in the summary.",
  },
  source_required: {
    term: "Source required",
    text: "No source is on record for this input yet. Official runs stay blocked until one is added.",
  },
  user_assumption: {
    term: "User assumption",
    text: "A value you entered to fill a gap. Every result that uses one carries this label.",
  },
  exploratory: {
    term: "Exploratory run",
    text: "A run that uses at least one of your own assumptions. Useful to explore, never an official MOBIUS result.",
  },
  sourced_range: {
    term: "Sourced range",
    text: "The lowest and highest values the sources support. Sliders stay inside it, Sensitivity sweeps the same range, and the calculation accepts an adjusted value only within it.",
  },
  breakeven: {
    term: "Breakeven distance",
    text: "The distance at which the EV's running total falls below the petrol car's, once its higher production emissions are paid back by lower running emissions.",
  },
  sensitivity: {
    term: "Sensitivity",
    text: "How far the result moves when one input at a time is swept across its sourced range. The longest bars matter most.",
  },
  eol_credits: {
    term: "End-of-life credits",
    text: "Benefits from recycling at end of life. Reported on their own and never subtracted from the total (cut-off approach).",
  },
  proxy_estimated: {
    term: "PROXY and ESTIMATED",
    text: `${LABEL_MEANING.PROXY}, or ${LABEL_MEANING.ESTIMATED.toLowerCase()}. The higher this share, the less India-specific evidence the result rests on.`,
  },
  dataset_version: {
    term: "Dataset version",
    text: "A frozen set of records. Every run states the version it used, so anyone can reproduce it.",
  },
  snapshot_hash: {
    term: "Snapshot hash",
    text: "A SHA-256 fingerprint of every input to a run. The same inputs always give the same hash.",
  },
  synthetic: {
    term: "Synthetic",
    text: "Labelled test data run on the live API and engine to check the software. These are not MOBIUS results and must not be quoted.",
  },
  illustrative: {
    term: "Illustrative",
    text: "Interface development data. These are not MOBIUS results and must not be quoted.",
  },
} as const satisfies Record<string, { term: string; text: string }>;

export type TermKey = keyof typeof GLOSSARY;
