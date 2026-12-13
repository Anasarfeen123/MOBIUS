import { MODEL_PHOTOS, modelKey, photoForVehicle, VEHICLE_PHOTOS } from "../data/vehiclePhotos";
import { sketchFor } from "../components/VehicleSketch";

const id = (v: Parameters<typeof photoForVehicle>[0]) => (photoForVehicle(v) as { id?: string } | undefined)?.id;

describe("model-family photos", () => {
  it("never gives a representative or sector-average vehicle a photograph", () => {
    expect(photoForVehicle({ make: "Representative Hatchback", model: "Diesel Hatchback (NITI 4W)", powertrain_code: "ICE_DIESEL" })).toBeUndefined();
    expect(photoForVehicle({ make: "PSI-2025/NITI Van", model: "3.5t Electric Van (NITI LCV)", powertrain_code: "BEV" })).toBeUndefined();
    expect(photoForVehicle({ make: "Tata Representative", model: "Prima 28t Diesel Tipper", powertrain_code: "ICE_DIESEL" })).toBeUndefined();
    expect(photoForVehicle({ make: null, model: "Nexon", powertrain_code: "ICE_PETROL" })).toBeUndefined();
  });

  it("keeps the Nexon pair's own photos, diesel sharing the petrol body", () => {
    expect(photoForVehicle({ make: "Tata Motors", model: "Nexon", powertrain_code: "ICE_DIESEL" })).toBe(VEHICLE_PHOTOS.ICE_PETROL);
    expect(photoForVehicle({ make: "Tata", model: "Nexon.ev", powertrain_code: "BEV" })).toBe(VEHICLE_PHOTOS.BEV);
  });

  it("reads past source tags and powertrain words in the model name", () => {
    expect(modelKey("Glanza (CEEW 4W)")).toBe("glanza");
    expect(modelKey("Swift CNG (OEM Spec)")).toBe("swift");
    expect(modelKey("City e:HEV (NITI 4W)")).toBe("city");
  });

  it("tells close model names apart", () => {
    if (!MODEL_PHOTOS.length) return; // the photo set has not been built in this checkout
    expect(id({ make: "Toyota", model: "Glanza (CEEW 4W)", powertrain_code: "ICE_PETROL" })).toBe("toyota-glanza");
    expect(id({ make: "Tata Motors", model: "Tigor.ev (OEM Spec)", powertrain_code: "BEV" })).toBe("tata-tigorev");
    expect(id({ make: "Tata Motors", model: "Tigor Diesel (india-2020 OEM)", powertrain_code: "ICE_DIESEL" })).toBe("tata-tigor");
    expect(id({ make: "Tata Motors", model: "Ace EV", powertrain_code: "BEV" })).toBe("tata-acev");
    expect(id({ make: "Tata Motors", model: "Ace Gold CNG (CEEW LGV)", powertrain_code: "CNG" })).toBe("tata-ace");
    expect(id({ make: "Hero Electric", model: "Optima e5", powertrain_code: "BEV" })).toBe("heroe-optima");
    // The electric Activa is a different scooter from the petrol one, so each has its own photo.
    expect(id({ make: "Honda Motorcycle and Scooter India", model: "Activa e:", powertrain_code: "BEV" })).toBe("honda-activae");
    expect(id({ make: "Honda Motorcycle and Scooter India", model: "Activa 6G", powertrain_code: "ICE_PETROL" })).toBe("honda-activa");
    // Electric and hybrid bodies that differ from their siblings match on the name as written.
    expect(id({ make: "Hyundai", model: "Creta Electric", powertrain_code: "BEV" })).toBe("hyundai-cretaev");
    expect(id({ make: "Hyundai", model: "Creta", powertrain_code: "ICE_PETROL" })).toBe("hyundai-creta");
    expect(id({ make: "Tata Motors", model: "Harrier.ev (OEM Spec)", powertrain_code: "BEV" })).toBe("tata-harrierev");
    expect(id({ make: "Tata Motors", model: "Harrier Diesel", powertrain_code: "ICE_DIESEL" })).toBeUndefined();
    expect(id({ make: "Honda Cars India", model: "City e:HEV (NITI 4W)", powertrain_code: "HEV" })).toBe("honda-cityhev");
    expect(id({ make: "Honda Cars India", model: "City", powertrain_code: "ICE_PETROL" })).toBe("honda-city");
    expect(id({ make: "Hero", model: "Super Splendor XTEC", powertrain_code: "ICE_PETROL" })).toBe("hero-supersplendor");
    expect(id({ make: "Hero MotoCorp", model: "Splendor+", powertrain_code: "ICE_PETROL" })).toBe("hero-splendor");
    // A tipper's photo would be wrong for the Rhino tractor-trailer, so it keeps its drawing.
    expect(id({ make: "Montra Electric", model: "Rhino 5538 EV", powertrain_code: "BEV" })).toBeUndefined();
    expect(id({ make: "Synthetic", model: "Reference compact SUV", powertrain_code: "BEV" })).toBeUndefined();
  });

  it("ships one local picture per entry, never two entries on one picture", () => {
    const tiles = MODEL_PHOTOS.map((p) => p.tile);
    expect(new Set(tiles).size).toBe(tiles.length);
    for (const p of MODEL_PHOTOS) expect(p.tile).toBe(`/vehicles/models/${p.id}.webp`);
    expect(VEHICLE_PHOTOS.ICE_PETROL.tile).toBe("/vehicles/models/nexon-ice.webp");
    expect(VEHICLE_PHOTOS.BEV.tile).toBe("/vehicles/models/nexon-ev.webp");
  });
});

describe("body-type drawings", () => {
  it("draws every subcategory, falling back by segment", () => {
    expect(sketchFor("CAR_COMPACT_SUV")).toBe("compactSuv");
    expect(sketchFor("3W_ERICKSHAW")).toBe("eRickshaw");
    expect(sketchFor("MHGV_TRACTOR")).toBe("tractor");
    expect(sketchFor("BUS_SOMETHING_NEW")).toBe("cityBus");
    expect(sketchFor("UNKNOWN")).toBe("hatchback");
  });
});

describe("cut-out framing", () => {
  it("marks every bundled cut-out so frames show it whole", async () => {
    const { CUTOUT_SRCS, VEHICLE_PHOTOS } = await import("../data/vehiclePhotos");
    expect(CUTOUT_SRCS.has(VEHICLE_PHOTOS.BEV.src)).toBe(VEHICLE_PHOTOS.BEV.cutout);
    expect([...CUTOUT_SRCS].every((s) => s.startsWith("/vehicles/models/"))).toBe(true);
  });
});
