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
    // The electric Activa is a different scooter; the petrol Activa's photo would be wrong for it.
    expect(id({ make: "Honda Motorcycle and Scooter India", model: "Activa e:", powertrain_code: "BEV" })).toBeUndefined();
    expect(id({ make: "Honda Motorcycle and Scooter India", model: "Activa 6G", powertrain_code: "ICE_PETROL" })).toBe("honda-activa");
  });

  it("only ships openly licensed photos, each with a source page", () => {
    for (const p of MODEL_PHOTOS) {
      expect(p.licence).toMatch(/^(CC BY(-SA)? \d(\.\d)?|CC0|Public domain)/i);
      expect(p.source).toMatch(/^https:\/\/commons\.wikimedia\.org\//);
      expect(p.tile).toBe(`/vehicles/models/${p.id}.webp`);
    }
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
