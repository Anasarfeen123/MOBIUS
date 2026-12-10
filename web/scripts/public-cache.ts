import type { InputUse, ParameterDef, Variant } from "../src/api/types";
import { readFileSync, realpathSync } from "node:fs";
import { resolve, sep } from "node:path";

// The manifest is a Track 5 publication attestation for the catalog and derived files.
export function publicCacheFiles(directory: string) {
  const root = realpathSync(directory);
  function read(path: string) {
    const file = realpathSync(resolve(root, path));
    if (!file.startsWith(root + sep)) throw new Error("Cache file escaped the approved directory.");
    return JSON.parse(readFileSync(file, "utf8"));
  }
  const index = read("index.json");
  if (index.disclosure_scope !== "public") throw new Error("Offline cache needs a public disclosure manifest.");
  if (index.variants.some((v: Variant) => v.dataset_status && v.dataset_status !== "published") ||
      index.parameters.some((p: ParameterDef) => (p.withheld || p.source?.may_redistribute_values === false) &&
        [p.base, p.low, p.high, p.source?.locator].some((value) => value != null && value !== ""))) {
    throw new Error("Offline cache contains unpublished catalog entries or withheld values.");
  }
  const ids = new Set<string>();
  const files = ["index.json"];
  for (const run of index.runs) {
    if (!/^[a-zA-Z0-9_-]+$/.test(run.id) || run.status !== "succeeded") throw new Error("Invalid public cache run ID or status.");
    const path = `runs/${run.id}.json`;
    const result = read(path);
    if (result.disclosure_scope !== "public" || result.illustrative || result.research_scenario ||
        result.scenario_classification === "internal_research_scenario" ||
        result.run_id !== run.id || result.snapshot_hash !== run.snapshot_hash ||
        result.inputs.some((input: InputUse) => input.source?.may_redistribute_values === false)) {
      throw new Error("The offline bundle contains a restricted or inconsistent result.");
    }
    ids.add(run.id);
    files.push(path);
  }
  for (const entry of index.comparisons) {
    if (entry.run_ids.length !== 2 || !entry.run_ids.every((id: string) => ids.has(id))) throw new Error("Invalid public cache comparison.");
    for (const path of [entry.file, entry.tornado_file].filter(Boolean)) {
      if (!/^(?:comparisons|tornado)\/[a-zA-Z0-9_-]+\.json$/.test(path)) throw new Error("Invalid cache analysis path.");
      const analysis = read(path);
      if (analysis.illustrative || analysis.research_scenario || analysis.scenario_classification === "internal_research_scenario") {
        throw new Error("The offline bundle contains restricted analysis.");
      }
      files.push(path);
    }
  }
  return files;
}
