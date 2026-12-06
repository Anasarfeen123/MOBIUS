import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { InfoTip, Term } from "../components/Tip";
import { GLOSSARY } from "../lib/glossary";

describe("tips explain terms to everyone", () => {
  it("a term is described for screen readers even before it opens", () => {
    render(<Term k="grid_factor">grid factor</Term>);
    expect(screen.getByRole("button", { name: "grid factor" })).toHaveAccessibleDescription(new RegExp(GLOSSARY.grid_factor.text.slice(0, 30)));
  });

  it("opens on keyboard focus and closes on Escape", async () => {
    const user = userEvent.setup();
    render(<InfoTip label="About the grid">Constant holds the latest CEA factor.</InfoTip>);
    await user.tab();
    const trigger = screen.getByRole("button", { name: "About the grid" });
    expect(trigger).toHaveFocus();
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    expect(document.querySelector(".tip-bubble")).toHaveTextContent("Constant holds the latest CEA factor.");
    await user.keyboard("{Escape}");
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(document.querySelector(".tip-bubble")).toBeNull();
  });

  it("never activates the card or row it sits in", async () => {
    const user = userEvent.setup();
    const onCard = vi.fn();
    render(
      <div onClick={onCard}>
        <Term k="occupancy" />
      </div>,
    );
    await user.click(screen.getByRole("button", { name: "Occupancy" }));
    expect(onCard).not.toHaveBeenCalled();
  });

  it("every glossary entry has a term and a sentence", () => {
    for (const [k, g] of Object.entries(GLOSSARY)) {
      expect(g.term, k).toBeTruthy();
      expect(g.text.trim().endsWith("."), k).toBe(true);
    }
  });
});
