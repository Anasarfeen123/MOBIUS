import { MODEL_PHOTOS } from "./modelPhotos.generated";

/** Local CC-licensed vehicle photos for offline-safe rendering with explicit attribution. */
export interface VehiclePhoto {
  src: string;
  /** 16:9 crop with the shared colour grade, so the pair reads as one set on the public site. */
  tile: string;
  reference: string;
  credit: string;
  licence: string;
  source: string;
}

export const VEHICLE_PHOTOS: Record<string, VehiclePhoto> = {
  ICE_PETROL: {
    src: "/vehicles/tata-nexon-2023-petrol.jpg",
    tile: "/vehicles/nexon-petrol-tile.webp",
    reference: "2023 Tata Nexon XZA+ · Dairokkan9",
    credit: "Wikimedia Commons",
    licence: "CC BY-SA 4.0",
    source: "https://commons.wikimedia.org/wiki/File:2023_Tata_Nexon_XZA%2B_front_view.jpg",
  },
  BEV: {
    src: "/vehicles/tata-nexon-ev-2020.png",
    tile: "/vehicles/nexon-ev-tile.webp",
    reference: "Tata Nexon EV · Hindi DriveSpark",
    credit: "Wikimedia Commons",
    licence: "CC BY 3.0",
    source: "https://commons.wikimedia.org/wiki/File:2020_Tata_Nexon_EV_(India)_front_view.png",
  },
};

/**
 * A photograph of a named model family, matched to dataset vehicles by brand and model name. The list
 * is generated (modelPhotos.generated.ts) from Wikimedia Commons files that were checked by eye to show
 * the named model; every one is under a Creative Commons or public-domain licence, recorded with it.
 */
export interface ModelPhoto extends VehiclePhoto {
  id: string;
  /** Lower-case brand as it appears inside the dataset's make ("maruti suzuki", "hero electric"). */
  brand: string;
  /** Tested against the model name with brackets and powertrain words removed. */
  model: RegExp;
  label: string;
  bodyLabel: string;
  author: string;
}

export { MODEL_PHOTOS };

/** Sector averages and stand-ins name no real model, so they never get a photograph. */
const NOT_A_MODEL = /representative|psi-20|niti|ceew|itf|generic|average|fleet|composite/i;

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
  const raw = v.model.trim().toLowerCase();
  if (make.startsWith("tata") && /^nexon/.test(raw)) {
    if (/^nexon(\.| )?ev\b/.test(raw) || pt === "BEV") return VEHICLE_PHOTOS.BEV;
    return VEHICLE_PHOTOS.ICE_PETROL;
  }
  const key = modelKey(v.model);
  // More specific brands are listed first, so "hero electric" wins over "hero".
  return MODEL_PHOTOS.find((p) => make.includes(p.brand) && p.model.test(key));
}
