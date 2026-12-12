import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { CorrectionSummary, SourceDifference, SourceDifferenceSide } from "../api/types";

// The lineage components read the data source from context; the tests hand them a fake one.
const fake = vi.hoisted(() => ({ source: {} as Record<string, unknown> }));
vi.mock("../context/DataContext", () => ({
  useData: () => ({ source: fake.source, internalAuthorized: true }),
}));

import { Corrections, SourceComparison, decimalsOf, exact, sharedDecimals } from "../pages/database/Lineage";

const side = (value: number | null, extra: Partial<SourceDifferenceSide> = {}): SourceDifferenceSide => ({
  record_id: `r-${value}`,
  value,
  low: null,
  high: null,
  unit: "kg",
  verification: "verified",
  withheld: false,
  citation: null,
  licence: { code: "OPEN", may_store_values: true, may_transform_values: true, may_redistribute_values: true },
  ...extra,
});

const diff = (code: string, a: SourceDifferenceSide, b: SourceDifferenceSide): SourceDifference => ({
  kind: "parameter",
  identity: [code],
  previous: a,
  successor: b,
});

const correction: CorrectionSummary = {
  id: "c1",
  code: "CORR-1",
  found_on: "2026-12-10",
  old_dataset_version: "v1",
  new_dataset_version: "v2",
  has_resolution: true,
};

/** A promise the test resolves by hand, to hold a page request in flight. */
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((r) => (resolve = r));
  return { promise, resolve };
}

describe("correction value precision", () => {
  it("never prints two different stored values the same", () => {
    expect(decimalsOf(0.000001)).toBe(6);
    expect(decimalsOf(1e-7)).toBe(7);
    expect(decimalsOf(12.5)).toBe(1);
    expect(decimalsOf(3)).toBe(0);
    const d = sharedDecimals([side(0.000001), side(0.000002)]);
    expect(exact(0.000001, d)).toBe("0.000001");
    expect(exact(0.000002, d)).toBe("0.000002");
  });

  it("uses one precision for value and range on both sides, and skips withheld sides", () => {
    const a = side(1.5, { low: 1.25, high: 2 });
    const b = side(1.5, { low: 1.2, high: 2.125 });
    expect(sharedDecimals([a, b])).toBe(3);
    expect(sharedDecimals([side(null, { withheld: true, low: 0.123456 }), side(2)])).toBe(0);
  });

  it("shows 0.000001 kg and 0.000002 kg as different values in the comparison table", async () => {
    fake.source = {
      correctionSourceDifferences: vi.fn(async () => ({
        correction_id: "c1",
        old_dataset_version: "v1",
        new_dataset_version: "v2",
        items: [diff("tiny", side(0.000001), side(0.000002))],
        next_cursor: null,
      })),
    };
    render(<SourceComparison correction={correction} />);
    expect(await screen.findByText("0.000001 kg")).toBeInTheDocument();
    expect(screen.getByText("0.000002 kg")).toBeInTheDocument();
  });
});

describe("correction pagination", () => {
  beforeEach(() => {
    fake.source = {};
  });

  it("requests each cursor once, disables More while loading, and appends only the requested page", async () => {
    const page2 = deferred<{ items: CorrectionSummary[]; next_cursor: string | null }>();
    const corrections = vi.fn(async (_version: string, cursor?: string) => {
      if (!cursor) return { items: [{ ...correction, id: "a", code: "A" }], next_cursor: "p2" };
      return page2.promise;
    });
    fake.source = { corrections };
    render(<Corrections version="v2" />);
    const more = await screen.findByRole("button", { name: "More corrections" });

    // Two quick clicks while page 2 is delayed: one request, and the button is disabled meanwhile.
    await userEvent.click(more);
    await userEvent.click(more);
    expect(corrections).toHaveBeenCalledTimes(2);
    expect(corrections).toHaveBeenLastCalledWith("v2", "p2");
    expect(screen.getByRole("button", { name: "Loading…" })).toBeDisabled();

    await act(async () => page2.resolve({ items: [{ ...correction, id: "b", code: "B" }], next_cursor: null }));
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByText("A")).toBeInTheDocument();
    expect(screen.getByText("B")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /More corrections|Loading/ })).not.toBeInTheDocument();
    expect(corrections).toHaveBeenCalledTimes(2);
  });

  it("drops a delayed page that arrives after the version changed", async () => {
    const late = deferred<{ items: CorrectionSummary[]; next_cursor: string | null }>();
    const corrections = vi.fn(async (version: string, cursor?: string) => {
      if (version === "v1" && !cursor) return { items: [{ ...correction, id: "a", code: "A" }], next_cursor: "p2" };
      if (version === "v1") return late.promise;
      return { items: [{ ...correction, id: "z", code: "Z" }], next_cursor: null };
    });
    fake.source = { corrections };
    const { rerender } = render(<Corrections version="v1" />);
    await userEvent.click(await screen.findByRole("button", { name: "More corrections" }));
    rerender(<Corrections version="v2" />);
    expect(await screen.findByText("Z")).toBeInTheDocument();
    await act(async () => late.resolve({ items: [{ ...correction, id: "b", code: "B" }], next_cursor: null }));
    expect(screen.queryByText("B")).not.toBeInTheDocument();
    expect(screen.queryByText("A")).not.toBeInTheDocument();
  });
});
