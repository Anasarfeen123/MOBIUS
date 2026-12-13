import { MODEL_PHOTOS as ALL_PHOTOS } from "./modelPhotos.generated";

/** A bundled vehicle picture, served locally so it renders offline. */
export interface VehiclePhoto {
  src: string;
  /** 1200 × 675 (16:9). A cut-out stands on a shared ground line on a transparent canvas. */
  tile: string;
  /** The model family the picture shows ("Tata Nexon.ev"). */
  label: string;
  /** True when the backdrop was removed, false for a photo with its scene kept. */
  cutout: boolean;
}

/**
 * A picture of a named model family, matched to dataset vehicles by brand and model name. The list is
 * generated (modelPhotos.generated.ts) from web/scripts/vehicle-photos/manifest.json: each picture was
 * checked by eye to show the named model, and SOURCES.md says where it came from.
 */
export interface ModelPhoto extends VehiclePhoto {
  id: string;
  /** Lower-case brand as it appears inside the dataset's make ("maruti suzuki", "hero electric"). */
  brand: string;
  /** Tested against the model name with brackets and powertrain words removed, or against the raw name when `raw`. */
  model: RegExp;
  /** Match the lower-case model name as written: "Creta Electric" is a different body from "Creta". */
  raw?: boolean;
  /** The Nexon petrol and Nexon.ev pictures, used through VEHICLE_PHOTOS rather than the model list. */
  pair?: boolean;
  bodyLabel: string;
}

const pairPhoto = (id: string): VehiclePhoto => {
  const p = ALL_PHOTOS.find((x) => x.id === id);
  if (!p) throw new Error(`vehicle photo ${id} is missing from modelPhotos.generated.ts`);
  return p;
};

export const VEHICLE_PHOTOS: Record<string, VehiclePhoto> = {
  ICE_PETROL: pairPhoto("nexon-ice"),
  BEV: pairPhoto("nexon-ev"),
};

/** Every named model beyond the Nexon pair. */
export const MODEL_PHOTOS: ModelPhoto[] = ALL_PHOTOS.filter((p) => !p.pair);

/** Bundled pictures that are cut-outs: every frame shows them whole, never cropped past their ground line. */
export const CUTOUT_SRCS: ReadonlySet<string> = new Set(ALL_PHOTOS.filter((p) => p.cutout).flatMap((p) => [p.src, p.tile]));

/** Sector averages, stand-ins and labelled test data name no real model, so they never get a photograph. */
const NOT_A_MODEL = /representative|psi-20|niti|ceew|itf|generic|average|fleet|composite|synthetic/i;

const POWERTRAIN_WORDS = /\b(petrol|diesel|cng|lpg|e:?hev|strong-hev|hev|phev|fcev|bev|ffv|e20|h2|oem|spec|electric|turbo)\b/gi;

export function modelKey(model: string): string {
  return model
    .replace(/\(.*?\)/g, " ")
    .replace(POWERTRAIN_WORDS, " ")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}

/**
 * The photo for a dataset vehicle, or undefined when none is honest: an unnamed or representative
 * vehicle, or a model with no checked photo. The Nexon pair keeps its powertrain-specific photos.
 */
export function photoForVehicle(v: { make?: string | null; model: string; powertrain_code?: string; powertrain?: string }): VehiclePhoto | undefined {
  const make = (v.make ?? "").trim().toLowerCase();
  // Source tags in brackets ("Glanza (CEEW 4W)") name where a value came from, not what the vehicle is.
  if (!make || NOT_A_MODEL.test(make) || /representative|generic|average/i.test(v.model.replace(/\(.*?\)/g, ""))) return;
  const pt = v.powertrain_code ?? v.powertrain ?? "";
  const raw = v.model.replace(/\(.*?\)/g, " ").replace(/\s+/g, " ").trim().toLowerCase();
  if (make.startsWith("tata") && /^nexon/.test(raw)) {
    if (/^nexon(\.| )?ev\b/.test(raw) || pt === "BEV") return VEHICLE_PHOTOS.BEV;
    return VEHICLE_PHOTOS.ICE_PETROL;
  }
  const key = modelKey(v.model);
  // More specific entries are listed first: "hero electric" before "hero", "Creta Electric" before "Creta".
  return MODEL_PHOTOS.find((p) => make.includes(p.brand) && p.model.test(p.raw ? raw : key));
}
