import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Variant } from "../api/types";
import { middleTruncate } from "../components/AppShell";
import { PairSpecs } from "../pages/cockpit/VehicleStep";

const car = (over: Partial<Variant>): Variant => ({
  id: "v",
  subcategory_code: "M1-SUV",
  powertrain_code: "ICE",
  sub_type: null,
  make: "Tata",
  model: "Nexon",
  variant: "1.2 L turbo petrol",
  model_year: 2025,
  kerb_weight_kg: 1250,
  functional_unit: "vehicle_km",
  dataset_version: "seed-v0.1",
  ...over,
});

describe("middleTruncate", () => {
  it("keeps short names whole", () => {
    expect(middleTruncate("Nexon.ev")).toBe("Nexon.ev");
  });
  it("keeps both ends of a long name, so two names with one prefix stay distinct", () => {
    const a = middleTruncate("Browser reference vehicle petrol");
    const b = middleTruncate("Browser reference vehicle EV");
    expect(a).toContain("…");
    expect(a.startsWith("Browser")).toBe(true);
    expect(a.endsWith("petrol")).toBe(true);
    expect(a).not.toBe(b);
    expect(a.length).toBeLessThanOrEqual(24);
  });
});

describe("PairSpecs", () => {
  it("shows the catalogue values and marks missing ones To confirm, never filling them in", () => {
    render(
      <PairSpecs
        vehicles={[
          car({ id: "a", kerb_weight_kg: null, model_year: null }),
          car({ id: "b", powertrain_code: "BEV", model: "Nexon.ev", kerb_weight_kg: 1585, has_specifications: false }),
        ]}
      />,
    );
    const table = screen.getByRole("table");
    const weight = within(table).getByRole("row", { name: /Kerb weight/ });
    expect(within(weight).getByText("To confirm")).toBeInTheDocument();
    expect(within(weight).getByText("1,585 kg")).toBeInTheDocument();
    const year = within(table).getByRole("row", { name: /Model year/ });
    expect(within(year).getByText("To confirm")).toBeInTheDocument();
    expect(within(year).getByText("2025")).toBeInTheDocument();
    expect(within(table).getByRole("row", { name: /Catalogue/ })).toHaveTextContent("Specifications missing");
    // No value is invented: the unconfirmed vehicle has no kilogram figure anywhere.
    expect(within(weight).getAllByRole("cell")[0]).not.toHaveTextContent(/kg/);
  });
  it("renders nothing for fewer than two vehicles", () => {
    const { container } = render(<PairSpecs vehicles={[car({})]} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("RunBlockers", () => {
  it("names every reason, opens itself when there is one, and stays collapsed (still listed) for several", async () => {
    const { RunBlockers } = await import("../pages/cockpit/Cockpit");
    const { rerender, container } = render(<RunBlockers blockers={["3 inputs need a source"]} />);
    expect(screen.getByText("New run unavailable")).toBeInTheDocument();
    expect(screen.getByText("1 reason")).toBeInTheDocument();
    expect(container.querySelector("details")).toHaveAttribute("open");
    rerender(<RunBlockers blockers={["a", "b"]} />);
    expect(screen.getByText("2 reasons")).toBeInTheDocument();
    expect(container.querySelector("details")).not.toHaveAttribute("open");
    // Collapsed is not removed: both reasons stay in the document for assistive tech and search.
    expect(screen.getByText("a")).toBeInTheDocument();
    expect(screen.getByText("b")).toBeInTheDocument();
    rerender(<RunBlockers blockers={[]} />);
    expect(container).toBeEmptyDOMElement();
  });
});
