// Evidence view of process observations. Fixtures are inline and fictional; loaders are mocked, no network.
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import type { CatalogObservation, CatalogPage, CatalogProcess, QualityFields } from "../api/types";
import { InspectorProvider } from "../context/InspectorContext";
import { ProcessCatalog, citationOf, evidenceCounts, needsEvidence } from "../pages/database/ProcessCatalog";

const quality = (over: Partial<QualityFields> = {}): QualityFields => ({
  source_type: "government", verification: "verified", origin: "india",
  transformation: "none", estimation_basis: "measured", publication_status: "draft", ...over,
});
const source = { id: "s1", citation_key: "test-key", title: "Test Source", publisher: "Test Publisher", locator: "p. 1", licence_code: "T" };

const obs = (id: string, over: Partial<CatalogObservation> = {}): CatalogObservation => ({
  id, process_id: "p1", process_code: "proc", code: id, label: id, unit: "kg", value: 1, withheld: null,
  quality: quality(), source, derivation_status: "reported", dataset_version: "test-v1",
  observation_kind: "inventory_observation", citation_status: "available", ...over,
});

const rows: CatalogObservation[] = [
  obs("cited-verified"),
  obs("no-citation", { source: null, citation_status: "missing" }),
  obs("withheld-citation", { source: null, citation_status: "withheld" }),
  obs("estimated-proxy", { quality: quality({ verification: "unverified", estimation_basis: "estimated", origin: "foreign_or_generic" }) }),
  obs("cut-off", { derivation_status: "cutoff" }),
  obs("ref", { source: null, citation_status: undefined, is_reference: true, observation_kind: "reference_flow" }),
];

describe("evidence classification", () => {
  it("reads citation state from the API, falling back to the embedded source", () => {
    expect(rows.map(citationOf)).toEqual(["available", "missing", "withheld", "available", "available", "structural"]);
    expect(citationOf(obs("old-api", { citation_status: undefined, source: null }))).toBe("missing");
  });

  it("counts page rows, keeping reference flows out of the evidence counts", () => {
    expect(evidenceCounts(rows)).toEqual({
      inventory: 5, reference: 1, cited: 3, missing: 1, withheld: 1,
      verified: 4, estimated: 1, proxy: 1, cutoff: 1,
    });
  });

  it("flags values that still need evidence, never a reference flow", () => {
    expect(rows.filter(needsEvidence).map((row) => row.id)).toEqual(["no-citation", "withheld-citation", "estimated-proxy"]);
  });
});

const process: CatalogProcess = { id: "p1", code: "proc", name: "Test process", stage: "materials", dataset_version: "test-v1", verification: "unverified", gwp_set: "test-gwp", boundary: "cradle_to_gate" };
const page = <T,>(items: T[]): CatalogPage<T> => ({ items, next_cursor: null, total: items.length });
const loaders = {
  processes: vi.fn(async () => page([process])),
  observations: vi.fn(async () => page(rows)),
};
const data = { source: loaders, mode: "live" };
const catalog = { selectedVersion: "test-v1", loading: false, versionsError: null };

vi.mock("../context/DataContext", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../context/DataContext")>()), useData: () => data,
}));
vi.mock("../context/CatalogContext", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../context/CatalogContext")>()), useCatalog: () => catalog,
}));

describe("Processes & observations: evidence view", () => {
  const open = async () => {
    render(<MemoryRouter><InspectorProvider><ProcessCatalog /></InspectorProvider></MemoryRouter>);
    const processes = await screen.findByRole("region", { name: "Lifecycle processes table" });
    expect(within(processes).getByText("Unverified")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /^View observations/ }));
    return screen.findByRole("region", { name: "Process observations" });
  };

  it("shows citation state and quality labels on every row, and a page-scoped summary", async () => {
    const table = await open();
    const row = (code: string) => within(table).getByRole("rowheader", { name: new RegExp(`^${code}`) }).closest("tr")!;
    expect(row("cited-verified")).toHaveTextContent("Cited");
    expect(row("cited-verified")).toHaveTextContent("Test Publisher");
    expect(row("no-citation")).toHaveTextContent("Citation missing");
    expect(row("withheld-citation")).toHaveTextContent("Citation withheld");
    expect(row("estimated-proxy")).toHaveTextContent("ESTIMATED");
    expect(row("estimated-proxy")).toHaveTextContent("PROXY");
    expect(row("estimated-proxy")).toHaveTextContent("UNVERIFIED");
    expect(row("ref")).toHaveTextContent("Not applicable · structural");
    const summary = screen.getByRole("region", { name: "Evidence on this page" });
    expect(summary).toHaveTextContent("5 inventory values and 1 reference flow of 6");
    expect(within(summary).getByText("Citation missing").nextSibling).toHaveTextContent("1");
  });

  it("filters the page to values that still need evidence", async () => {
    const table = await open();
    expect(within(table).getAllByRole("row")).toHaveLength(7);
    await userEvent.click(screen.getByRole("checkbox", { name: /Only values that still need evidence/ }));
    const filtered = screen.getByRole("region", { name: "Process observations" });
    expect(within(filtered).getAllByRole("rowheader").map((cell) => cell.textContent)).toEqual(
      ["no-citation", "withheld-citation", "estimated-proxy"],
    );
  });
});
