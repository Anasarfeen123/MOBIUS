import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { BatteryReplacementControl } from "../pages/cockpit/BatteryReplacementControl";

describe("battery replacement availability", () => {
  it("prevents unsupported live replacement selection without silently changing the scenario", () => {
    const onChange = vi.fn();
    render(<BatteryReplacementControl supported={false} replacement={0} onChange={onChange} />);
    expect(screen.getByRole("switch", { name: "One battery replacement" })).toBeDisabled();
    expect(screen.getByText(/Not available for this live inventory/)).toBeVisible();
    expect(onChange).not.toHaveBeenCalled();
  });

  it("lets the user explicitly remove an unsupported saved replacement", () => {
    const onChange = vi.fn();
    render(<BatteryReplacementControl supported={false} replacement={1} onChange={onChange} />);
    expect(screen.getByRole("switch", { name: "One battery replacement" })).toBeChecked();
    expect(onChange).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Remove the replacement" }));
    expect(onChange).toHaveBeenCalledWith(0);
  });

  it("preserves the optional illustrative replacement setting", () => {
    const onChange = vi.fn();
    render(<BatteryReplacementControl supported replacement={0} onChange={onChange} />);
    const toggle = screen.getByRole("switch", { name: "One battery replacement" });
    expect(toggle).toBeEnabled();
    fireEvent.click(toggle);
    expect(onChange).toHaveBeenCalledWith(1);
  });
});
