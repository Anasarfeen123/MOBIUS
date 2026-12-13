/*
  Car images, in order of preference:
    1. carimage.dev: clean studio cut-outs on a transparent background, no watermark. Its key must stay
       server-side (Bearer header), so the browser asks a proxy at VITE_CARIMAGE_DEV_PROXY (the dev server
       sets /carimage-dev when CARIMAGE_DEV_KEY is in web/.env.local).
    2. CarImages API (carimagesapi.com). Needs VITE_CARIMAGES_API_KEY; the key travels in the URL, so use a
       domain-locked key. The free tier stamps a large watermark across the car, so it comes second.
    3. The bundled CC-licensed photograph, so the page still works offline and with no keys at all.
  Nothing here is fetched until an <img> asks for it, and every failure falls through to the next source
  (a carimage.dev image that is still being prepared answers 409 and falls through until it is ready).
*/
import { photoForVehicle, VEHICLE_PHOTOS } from "../data/vehiclePhotos";

export type CarView = "front34" | "side" | "rear34" | "front";

export interface CarQuery {
  make: string;
  model: string;
  year?: number | null;
  powertrain: string;
  view?: CarView;
  /** Use the graded 16:9 local tile instead of the full photo as the last resort. */
  tile?: boolean;
}

/**
 * What each provider's catalogue actually holds, checked on 5 Dec 2026. These are image-catalogue years,
 * used only to pick a picture; they are not the vehicle data the assessment uses.
 *  - carimage.dev requires a year and lists the Tata Nexon for 2025–2026 and the Nexon EV for 2026 only.
 *  - CarImages API has no separate Nexon EV: asked for one, it returns the petrol Nexon, so it is skipped.
 */
const CATALOG: Record<string, { devYear?: number; skipCarImagesApi?: boolean }> = {
  "tata nexon": { devYear: 2025 },
  "tata nexon ev": { devYear: 2026, skipCarImagesApi: true },
};

/** carimage.dev names the three-quarter views differently. */
const DEV_VIEW: Record<CarView, string> = { front34: "front-3-4", side: "side", rear34: "rear-3-4", front: "front" };

/** "Tata Motors" → "Tata": datasets name the company, providers and the catalogue the brand. */
export function providerMake(make: string): string {
  return make
    .replace(/\b(motors?|motor company|india|limited|ltd\.?|pvt\.?|private|automotive)\b/gi, " ")
    .replace(/\s+/g, " ")
    .trim();
}

/** "Nexon.ev" → "Nexon EV": providers match on the common model name. */
export function providerModel(model: string): string {
  return model.replace(/\.ev$/i, " EV").replace(/\s+/g, " ").trim();
}

export function carImageSources(q: CarQuery, env: Partial<Record<string, string | boolean | undefined>> = import.meta.env): string[] {
  const out: string[] = [];
  const view = q.view ?? "front34";
  const model = providerModel(q.model);
  const make = providerMake(q.make) || q.make;
  const known = CATALOG[`${make} ${model}`.toLowerCase()] ?? {};
  const proxy = env.VITE_CARIMAGE_DEV_PROXY;
  if (typeof proxy === "string" && proxy) {
    const p = new URLSearchParams({ make: make.toLowerCase(), model: model.toLowerCase(), view: DEV_VIEW[view], width: "1280" });
    const year = known.devYear ?? q.year;
    if (year) p.set("year", String(year));
    out.push(`${proxy}?${p}`);
  }
  const key = env.VITE_CARIMAGES_API_KEY;
  if (typeof key === "string" && key && !known.skipCarImagesApi) {
    const p = new URLSearchParams({ make, model, view, key });
    if (q.year) p.set("year", String(q.year));
    out.push(`https://carimagesapi.com/image?${p}`);
  }
  // A catalogued model shares one body across its combustion variants, so diesel uses the petrol photo.
  // Any other named model uses its checked model-family photo, when there is one.
  const local = known.devYear
    ? VEHICLE_PHOTOS[q.powertrain] ?? (q.powertrain.startsWith("ICE") ? VEHICLE_PHOTOS.ICE_PETROL : undefined)
    : photoForVehicle({ make: q.make, model: q.model, powertrain: q.powertrain });
  if (local) out.push(q.tile ? local.tile : local.src);
  return out;
}

/** Which provider a source URL belongs to, for the credit line. */
export type CarImageProvider = "carimagesapi" | "carimage.dev" | "local";

/** How each provider is credited under the pictures. */
export const PROVIDER_CREDIT: Record<Exclude<CarImageProvider, "local">, { label: string; href: string }> = {
  "carimage.dev": { label: "carimage.dev", href: "https://carimage.dev" },
  carimagesapi: { label: "CarImages API", href: "https://carimagesapi.com" },
};

export function carImageProvider(src: string): CarImageProvider {
  if (src.startsWith("https://carimagesapi.com/")) return "carimagesapi";
  if (!src.startsWith("/vehicles/")) return "carimage.dev";
  return "local";
}
