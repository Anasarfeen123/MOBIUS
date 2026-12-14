import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { CoverageGap } from "../api/types";
import { AssessmentProvider } from "../context/AssessmentContext";
import { InspectorProvider } from "../context/InspectorContext";
import { DEMO_DATASET_VERSION } from "../lib/datasetLineage";

// Test doubles for the catalogue and data contexts; labels are test inputs, not MOBIUS data.
const catalog = {
  versions: [{ label: DEMO_DATASET_VERSION }, { label: "later-draft" }],
  selectedVersion: "later-draft" as string | null,
  selectVersion: vi.fn(),
  authorizeInternal: vi.fn(),
};
const data = { internalConfigured: true, internalAuthorized: false };
vi.mock("../context/CatalogContext", () => ({ useCatalog: () => catalog }));
vi.mock("../context/DataContext", async (orig) => ({ ...(await orig<object>()), useData: () => data }));

const { GapRow } = await import("../pages/cockpit/rows");
const { SignInButton, SignInDialog } = await import("../components/SignIn");

const stale = { code: "VERSION_MISMATCH", label: "Scenario", stage: "scenario", reason: "Product system changed since it was pinned", assumable: false } as CoverageGap;
const wrap = (children: React.ReactNode) => render(<AssessmentProvider><InspectorProvider>{children}</InspectorProvider></AssessmentProvider>);

beforeEach(() => {
  catalog.selectedVersion = "later-draft";
  catalog.selectVersion.mockReset();
  catalog.authorizeInternal.mockReset();
});

describe("a dataset that failed its pin check", () => {
  it("is labelled out of date, not source required, and keeps the API's reason", () => {
    wrap(<GapRow g={stale} variant="Both vehicles" />);
    expect(screen.getByText("OUT OF DATE")).toBeInTheDocument();
    expect(screen.queryByText("SOURCE REQUIRED")).toBeNull();
    expect(screen.getByText(/Product system changed since it was pinned\. .*re-pins it/)).toBeInTheDocument();
  });

  it("offers the demo pair and switches to it", () => {
    wrap(<GapRow g={stale} variant="Both vehicles" />);
    fireEvent.click(screen.getByRole("button", { name: "Use the demo pair" }));
    expect(catalog.selectVersion).toHaveBeenCalledWith(DEMO_DATASET_VERSION);
  });

  it("does not offer the demo pair when it is already chosen", () => {
    catalog.selectedVersion = DEMO_DATASET_VERSION;
    wrap(<GapRow g={stale} variant="Both vehicles" />);
    expect(screen.queryByRole("button", { name: "Use the demo pair" })).toBeNull();
    expect(screen.getByText("Needs re-pinning")).toBeInTheDocument();
  });
});

describe("a dataset whose method is not enabled on this deployment", () => {
  const noMethod = { code: "SOURCE_REQUIRED", label: "Scenario", stage: "scenario", reason: "Characterisation method RESEARCH-SCENARIO-MIXED-GWP100 is not approved for production runs", assumable: false } as CoverageGap;
  it("says the method is not enabled and links to the stored runs, not to sourcing data", async () => {
    const { MemoryRouter } = await import("react-router-dom");
    wrap(<MemoryRouter><GapRow g={noMethod} variant="Both vehicles" /></MemoryRouter>);
    expect(screen.getByText("NOT ENABLED HERE")).toBeInTheDocument();
    expect(screen.queryByText("SOURCE REQUIRED")).toBeNull();
    expect(screen.queryByText("Cannot be assumed")).toBeNull();
    expect(screen.getByRole("link", { name: "Open stored runs" })).toHaveAttribute("href", "/app/reports");
  });
});

describe("research sign-in", () => {
  const open = () => {
    render(<><SignInButton /><SignInDialog /></>);
    fireEvent.click(screen.getByRole("button", { name: "Open sign-in" }));
  };

  it("sends the access code and clears it after sign-in", async () => {
    catalog.authorizeInternal.mockResolvedValue(true);
    open();
    const input = screen.getByLabelText("Access code");
    fireEvent.change(input, { target: { value: "code-123" } });
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Sign in" })));
    expect(catalog.authorizeInternal).toHaveBeenCalledWith("code-123");
    await waitFor(() => expect(input).toHaveValue(""));
  });

  it("says so when the code is refused", async () => {
    catalog.authorizeInternal.mockResolvedValue(false);
    open();
    fireEvent.change(screen.getByLabelText("Access code"), { target: { value: "wrong" } });
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Sign in" })));
    expect(await screen.findByRole("alert")).toHaveTextContent("not accepted");
  });
});
