// Source Inspector drawer: disclosure rules (Track 5). Fixtures are inline and fictional.
// No network: useData is mocked so the drawer renders only the metadata embedded in the target.
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useEffect } from "react";
import { describe, expect, it, vi } from "vitest";
import type { CatalogObservation, ParameterDef, SourceRef } from "../api/types";
import { SourceInspector } from "../components/SourceInspector";
import { InspectorProvider, useInspector, type InspectTarget } from "../context/InspectorContext";

vi.mock("../context/DataContext", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../context/DataContext")>();
  return { ...actual, useData: () => ({ source: {} }) };
});

const SHA = "ab".repeat(32);

const makeSource = (over: Partial<SourceRef> = {}): SourceRef => ({
  id: "src-1",
  citation_key: "test-source-2026",
  title: "Test Source Title",
  publisher: "Test Publisher",
  locator: "PDF page 12",
  licence_code: "TEST-LICENCE",
  may_store_values: true,
  may_transform_values: true,
  may_redistribute_values: true,
  document_sha256: SHA,
  document_available: true,
  url: "https://example.org/doc.pdf",
  history: [],
  ...over,
});

const quality = {
  source_type: "government",
  verification: "verified",
  origin: "india",
  transformation: "none",
  estimation_basis: "measured",
  publication_status: "published",
};

const makeParameter = (over: Record<string, unknown> = {}) =>
  ({
    code: "test-parameter",
    label: "Test parameter",
    unit: "kg",
    base: 1.5,
    status: "sourced",
    quality,
    source: makeSource(),
    ...over,
  }) as unknown as ParameterDef;

function Open({ target }: { target: InspectTarget }) {
  const { inspect } = useInspector();
  useEffect(() => inspect(target), [inspect, target]);
  return null;
}

async function show(parameter: ParameterDef) {
  const target: InspectTarget = { kind: "parameter", parameter };
  render(
    <InspectorProvider>
      <Open target={target} />
      <SourceInspector />
    </InspectorProvider>,
  );
  return screen.findByRole("dialog");
}

describe("Source Inspector: a normal sourced value", () => {
  it("shows the source, licence, SHA-256 and permissions", async () => {
    const dialog = await show(makeParameter());
    expect(dialog).toHaveTextContent("Test Source Title");
    expect(dialog).toHaveTextContent("Test Publisher");
    expect(dialog).toHaveTextContent("test-source-2026");
    expect(dialog).toHaveTextContent("TEST-LICENCE");
    expect(dialog).toHaveTextContent(SHA);
    expect(dialog).toHaveTextContent("Store: allowed");
    expect(dialog).toHaveTextContent("Redistribute: allowed");
  });

  it("opens the public link at the page the locator names", async () => {
    await show(makeParameter());
    const link = await screen.findByRole("link", { name: /open the source/i });
    expect(link).toHaveAttribute("href", "https://example.org/doc.pdf#page=12");
  });

  it("marks restricted permissions as restricted", async () => {
    const dialog = await show(
      makeParameter({ source: makeSource({ may_redistribute_values: false, may_transform_values: false }) }),
    );
    expect(dialog).toHaveTextContent("Redistribute: restricted");
    expect(dialog).toHaveTextContent("Transform: restricted");
  });

  it("says 'unknown' where a permission is not recorded", async () => {
    const dialog = await show(makeParameter({ source: makeSource({ may_store_values: undefined }) }));
    expect(dialog).toHaveTextContent("Store: unknown");
  });
});

describe("Source Inspector: links never leak private locations", () => {
  it.each([
    
    ["credentials in the URL", "https://user:secret@example.org/doc.pdf"],
    ["a local file path", "file:///C:/private/doc.pdf"],
    ["an internal storage path", "/data/sources/doc.pdf"],
  ])("shows no link for %s", async (_name, url) => {
    const dialog = await show(makeParameter({ source: makeSource({ url }) }));
    expect(screen.queryByRole("link", { name: /open the source/i })).not.toBeInTheDocument();
    expect(dialog).toHaveTextContent("No link on record yet");
  });

  it("shows 'Unavailable' when no URL is recorded", async () => {
    const dialog = await show(makeParameter({ source: makeSource({ url: null, document_available: false }) }));
    expect(dialog).toHaveTextContent("Unavailable");
    expect(screen.queryByRole("link", { name: /open the source/i })).not.toBeInTheDocument();
  });
});

describe("Source Inspector: licence-withheld values", () => {
  const withheld = () =>
    makeParameter({
      base: null,
      status: "sourced",
      withheld: "Value withheld: the TEST-LICENCE licence forbids redistributing values.",
    });

  it("shows the withheld notice and no value", async () => {
    const dialog = await show(withheld());
    expect(dialog).toHaveTextContent("Value withheld");
    expect(dialog).toHaveTextContent("TEST-LICENCE licence forbids redistributing values");
  });

  it("hides the locator, SHA-256, permissions and history", async () => {
    const dialog = await show(
      makeParameter({
        base: null,
        withheld: "Value withheld: the TEST-LICENCE licence forbids redistributing values.",
        source: makeSource({ history: [{ version: "primary", date: "2026-12-05", note: "SHA-256 abcdef123456..." }] }),
      }),
    );
    expect(dialog).not.toHaveTextContent("PDF page 12");
    expect(dialog).not.toHaveTextContent(SHA);
    expect(dialog).not.toHaveTextContent("Licence permissions");
    expect(dialog).not.toHaveTextContent("Source history");
    expect(dialog).not.toHaveTextContent("abcdef123456");
    expect(dialog).toHaveTextContent("Withheld (licence)");
    expect(screen.queryByRole("link", { name: /open the source/i })).not.toBeInTheDocument();
  });

  it("still shows the citation key and licence so the value can be traced", async () => {
    const dialog = await show(withheld());
    expect(dialog).toHaveTextContent("test-source-2026");
    expect(dialog).toHaveTextContent("TEST-LICENCE");
  });
});

describe("Source Inspector: history and missing sources", () => {
  it("lists the history entries it is given", async () => {
    const dialog = await show(
      makeParameter({
        source: makeSource({
          history: [
            { version: "primary", date: "2026-12-05", note: "SHA-256 abcdef123456..." },
            { version: "amendment", date: "2026-12-08", note: "Corrected value" },
          ],
        }),
      }),
    );
    expect(dialog).toHaveTextContent("Source history");
    expect(dialog).toHaveTextContent("amendment");
    expect(dialog).toHaveTextContent("Corrected value");
  });

  it("says 'No history supplied' when there is none", async () => {
    const dialog = await show(makeParameter());
    expect(dialog).toHaveTextContent("No history supplied");
  });

  it("warns when a value has no source on record", async () => {
    const dialog = await show(makeParameter({ source: null, status: "assumption" }));
    expect(dialog).toHaveTextContent("No source on record");
    expect(dialog).toHaveTextContent("cannot be marked VERIFIED");
  });
});

describe("Source Inspector: closing", () => {
  it("closes on Escape", async () => {
    await show(makeParameter());
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
  // Shape of a process reference flow from GET /observations against the 12 Dec seed records:
  // quality says verified, source is null. The drawer must not call it an unverified gap.
  it("does not call a verified observation without a citation an unverified gap", async () => {
    const observation = {
      id: "obs-1", process_id: "p-1", process_code: "test-process", code: "test-process",
      label: "test-process · test-process (output)", unit: "t", value: 1, withheld: null,
      may_redistribute_values: true, quality, source: null, derivation_status: "derived", dataset_version: "test-v1",
    } as unknown as CatalogObservation;
    render(
      <InspectorProvider>
        <Open target={{ kind: "observation", observation }} />
        <SourceInspector />
      </InspectorProvider>,
    );
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("No source attached.");
    expect(dialog).toHaveTextContent("The API marks this value verified but sends no citation");
    expect(dialog).not.toHaveTextContent("cannot be marked VERIFIED");
  });

  it("still calls an unverified value without a source a gap", async () => {
    const dialog = await show(makeParameter({ source: null, quality: { ...quality, verification: "unverified" } }));
    expect(dialog).toHaveTextContent("No source on record.");
  });
});
