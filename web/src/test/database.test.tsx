import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeAll, describe, expect, it, vi } from "vitest";
import App from "../App";
import { MockSource } from "../data/mockSource";
import { toCsv } from "../lib/csv";

// jsdom has no IntersectionObserver; the overview's counting figures use it to start when seen.
beforeAll(() => {
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
      takeRecords() {
        return [];
      }
    },
  );
});

let search = "";
function LocationProbe() {
  search = useLocation().search;
  return null;
}

async function mount(entry = "/app/database") {
  window.localStorage.clear();
  render(
    <MemoryRouter initialEntries={[entry]}>
      <App source={new MockSource(0)} />
      <LocationProbe />
    </MemoryRouter>,
  );
  return screen.findByRole("group", { name: "Quality" });
}

const rows = () => within(screen.getByRole("table")).getAllByRole("row").slice(1);

describe("database facets", () => {
  it("counts each option under the other filters, keeps the view in the URL and disables empty options", async () => {
    const quality = await mount();
    const total = rows().length;
    const used = screen.getByRole("group", { name: "Used by" });
    const petrol = within(used).getByRole("button", { name: /^Petrol/ });
    const petrolCount = Number(petrol.querySelector(".n")?.textContent);
    await userEvent.click(petrol);
    expect(rows()).toHaveLength(petrolCount);
    expect(petrolCount).toBeLessThan(total);
    expect(search).toContain("used=ICE_PETROL");
    // Under "Used by: Petrol" the quality counts only count petrol inputs.
    const all = within(quality).getByRole("button", { name: /^All/ });
    expect(Number(all.querySelector(".n")?.textContent)).toBe(petrolCount);
    for (const b of within(quality).getAllByRole("button")) {
      if (Number(b.querySelector(".n")?.textContent) === 0) expect(b).toBeDisabled();
    }
    await userEvent.click(screen.getByRole("button", { name: /Clear filters/ }));
    expect(rows()).toHaveLength(total);
    expect(search).toBe("");
  });

  it("opens straight onto a filtered view from a shared link", async () => {
    await mount("/app/database?quality=SOURCE_REQUIRED");
    expect(screen.getByRole("heading", { name: /^1 of \d+ parameters$/ })).toBeInTheDocument();
    expect(rows()).toHaveLength(1);
    expect(within(rows()[0]).getByText("SOURCE REQUIRED")).toBeInTheDocument();
  });
});

describe("csv", () => {
  it("quotes cells with commas, quotes or line breaks and leaves nulls empty", () => {
    expect(toCsv(["a", "b", "c"], [["x,y", 'say "hi"', null], [1, "two\nlines", undefined]])).toBe(
      'a,b,c\r\n"x,y","say ""hi""",\r\n1,"two\nlines",\r\n',
    );
  });
});
