// Source Inspector: a source record the API will not return to this session (403/404 from the
// publication and licence gates) is said to be undisclosed, not offered as a retryable failure.
// Fixtures are inline and fictional; the detail call is mocked, no network.
import { render, screen } from "@testing-library/react";
import { useEffect } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ParameterDef, SourceRef } from "../api/types";
import { SourceInspector } from "../components/SourceInspector";
import { InspectorProvider, useInspector, type InspectTarget } from "../context/InspectorContext";
import { ApiError } from "../data/source";

const detail = vi.fn<(id: string) => Promise<SourceRef>>();
// One stable object: a new one per render would restart the detail request on every render.
const data = { source: { sourceDetail: detail } };

vi.mock("../context/DataContext", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../context/DataContext")>();
  return { ...actual, useData: () => data };
});

const parameter = {
  code: "test-parameter",
  label: "Test parameter",
  unit: "kg",
  base: 1.5,
  status: "sourced",
  quality: {
    source_type: "team", verification: "unverified", origin: "india",
    transformation: "none", estimation_basis: "estimated", publication_status: "draft",
  },
  source: { id: "src-x", citation_key: "test-key", title: "Test Source", locator: "p. 1", licence_code: "TEST" },
} as unknown as ParameterDef;

function Open({ target }: { target: InspectTarget }) {
  const { inspect } = useInspector();
  useEffect(() => inspect(target), [inspect, target]);
  return null;
}

const show = () => {
  render(<InspectorProvider><Open target={{ kind: "parameter", parameter }} /><SourceInspector /></InspectorProvider>);
  return screen.findByRole("dialog");
};

describe("Source Inspector: source details the API does not disclose", () => {
  afterEach(() => detail.mockReset());
  it.each([404, 403])("says 'not disclosed' and offers no retry on %i", async (status) => {
    detail.mockRejectedValue(new ApiError(status, "NOT_AVAILABLE", "Source does not exist"));
    const dialog = await show();
    expect(await screen.findAllByText("Not disclosed to this session")).toHaveLength(2);
    expect(dialog).toHaveTextContent("Test Source");
    expect(dialog).not.toHaveTextContent("Store: unknown");
    expect(screen.queryByRole("button", { name: "Retry source details" })).toBeNull();
  });

  it("still offers a retry when the request itself failed", async () => {
    detail.mockRejectedValue(new ApiError(503, "ENGINE_UNAVAILABLE", "Service unavailable"));
    await show();
    expect(await screen.findByRole("button", { name: "Retry source details" })).toBeInTheDocument();
  });
});
