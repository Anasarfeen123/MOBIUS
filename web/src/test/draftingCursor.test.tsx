import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it } from "vitest";
import { CursorToggle, DraftingCursor, readCursorOn } from "../components/DraftingCursor";

afterEach(() => {
  cleanup();
  window.localStorage.clear();
});

describe("drafting cursor", () => {
  it("is decorative: hidden from assistive technology", () => {
    const { container } = render(
      <MemoryRouter>
        <DraftingCursor variant="site" />
      </MemoryRouter>,
    );
    expect(container.querySelector(".drafting-table")).toHaveAttribute("aria-hidden", "true");
  });

  it("only the public site carries the scroll ruler", () => {
    const { container } = render(
      <MemoryRouter>
        <DraftingCursor variant="app" />
      </MemoryRouter>,
    );
    expect(container.querySelector(".drafting-scale")).toBeNull();
  });

  it("turns off and on, and remembers the choice", async () => {
    const { container } = render(
      <MemoryRouter>
        <CursorToggle />
        <DraftingCursor variant="site" />
      </MemoryRouter>,
    );
    const button = screen.getByRole("button", { name: "Turn off the drafting cursor" });
    expect(button).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(button);
    expect(readCursorOn()).toBe(false);
    expect(container.querySelector(".drafting-table")).toHaveAttribute("data-enabled", "false");
    await userEvent.click(screen.getByRole("button", { name: "Turn on the drafting cursor" }));
    expect(readCursorOn()).toBe(true);
  });
});
