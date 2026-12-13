import { carImageProvider, carImageSources, providerMake, providerModel } from "../lib/carImages";

const nexonEv = { make: "Tata", model: "Nexon.ev", year: 2024, powertrain: "BEV" };

describe("car image sources", () => {
  it("falls back to the bundled photo when no provider is configured", () => {
    const s = carImageSources(nexonEv, {});
    expect(s).toEqual(["/vehicles/tata-nexon-ev-2020.png"]);
    expect(carImageProvider(s[0])).toBe("local");
  });

  it("tries carimage.dev first, then CarImages API, then the local photo", () => {
    const petrol = { make: "Tata", model: "Nexon", year: null, powertrain: "ICE_PETROL", tile: true };
    const s = carImageSources(petrol, { VITE_CARIMAGES_API_KEY: "ci_test", VITE_CARIMAGE_DEV_PROXY: "/carimage-dev" });
    expect(s).toHaveLength(3);
    expect(s[0]).toBe("/carimage-dev?make=tata&model=nexon&view=front-3-4&width=1280&year=2025");
    expect(s[1]).toBe("https://carimagesapi.com/image?make=Tata&model=Nexon&view=front34&key=ci_test");
    expect(s.map(carImageProvider)).toEqual(["carimage.dev", "carimagesapi", "local"]);
  });

  it("skips CarImages API for the Nexon EV, which it does not carry, and asks carimage.dev for its catalogue year", () => {
    const s = carImageSources({ ...nexonEv, tile: true }, { VITE_CARIMAGES_API_KEY: "ci_test", VITE_CARIMAGE_DEV_PROXY: "/carimage-dev" });
    expect(s).toEqual(["/carimage-dev?make=tata&model=nexon+ev&view=front-3-4&width=1280&year=2026", "/vehicles/nexon-ev-tile.webp"]);
  });

  it("matches the catalogue when the dataset names the company, not the brand", () => {
    expect(providerMake("Tata Motors")).toBe("Tata");
    expect(carImageSources({ make: "Tata Motors", model: "Nexon.ev", year: 2026, powertrain: "BEV" }, {})).toEqual(["/vehicles/tata-nexon-ev-2020.png"]);
    expect(carImageSources({ make: "Tata Motors", model: "Nexon", year: 2025, powertrain: "ICE_DIESEL", tile: true }, {})).toEqual(["/vehicles/nexon-petrol-tile.webp"]);
  });

  it("shows no photo for a vehicle outside the catalogue, rather than a wrong one", () => {
    expect(carImageSources({ make: "Representative", model: "Compact SUV CNG", year: 2025, powertrain: "CNG" }, {})).toEqual([]);
  });

  it("normalises model names for the providers", () => {
    expect(providerModel("Nexon.ev")).toBe("Nexon EV");
    expect(providerModel("Nexon")).toBe("Nexon");
  });
});
