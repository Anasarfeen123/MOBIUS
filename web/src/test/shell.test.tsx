import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import App from "../App";
import { MockSource } from "../data/mockSource";
import { applyTheme, readTheme } from "../lib/theme";

async function mount(entry: string) {
  window.localStorage.clear();
  // Match main.tsx, which applies the persisted (or default light) theme before rendering.
  applyTheme(readTheme());
  render(
    <MemoryRouter initialEntries={[entry]}>
      <App source={new MockSource(0)} />
    </MemoryRouter>,
  );
  return screen.findByRole("heading", { level: 1 });
}

describe("methodology", () => {
  it("lists its sections, links symbols to their database records and results views to Results", async () => {
    await mount("/app/methodology");
    const toc = await screen.findByRole("navigation", { name: "On this page" });
    expect(within(toc).getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual(
      expect.arrayContaining(["#frame", "#phases", "#boundary", "#calculations", "#symbols", "#reading"]),
    );
    expect(screen.getByRole("link", { name: /eta_chg/ })).toHaveAttribute("href", "/app/database?q=eta_chg");
    expect(screen.getByRole("link", { name: /One-at-a-time sensitivity/ })).toHaveAttribute("href", "/app?step=results&tab=sensitivity");
    // Every equation keeps its plain-text form as its accessible name.
    expect(screen.getByRole("math", { name: "d* = (F_EV − F_ICE) / (v_ICE − v_EV)" })).toBeInTheDocument();
  });
});

describe("sidebar theme switch", () => {
  it("shows the current theme pressed and switches on the other", async () => {
    await mount("/app/methodology");
    const group = screen.getByRole("group", { name: "Theme" });
    const light = within(group).getByRole("button", { name: "Light theme" });
    const dark = within(group).getByRole("button", { name: "Dark theme" });
    const before = document.documentElement.dataset.theme;
    await userEvent.click(before === "light" ? dark : light);
    const after = document.documentElement.dataset.theme;
    expect(after).not.toBe(before);
    expect(after === "light" ? light : dark).toHaveAttribute("aria-pressed", "true");
    expect(after === "light" ? dark : light).toHaveAttribute("aria-pressed", "false");
  });
});
