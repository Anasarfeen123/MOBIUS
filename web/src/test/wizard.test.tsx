import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it } from "vitest";
import App from "../App";
import { MockSource } from "../data/mockSource";

const steps = () => screen.getByRole("navigation", { name: "Simulation steps" });

async function mount() {
  window.localStorage.clear();
  window.sessionStorage.clear();
  render(
    <MemoryRouter initialEntries={["/app"]}>
      <App source={new MockSource(0)} />
    </MemoryRouter>,
  );
  await screen.findByRole("radio", { name: /Passenger cars/ });
}

async function chooseNexonPair() {
  await userEvent.click(screen.getByRole("radio", { name: /Passenger cars/ }));
  await userEvent.click(await screen.findByRole("radio", { name: /Compact SUV/ }));
  await userEvent.click(await screen.findByRole("checkbox", { name: /Nexon petrol/ }));
  await userEvent.click(screen.getByRole("checkbox", { name: /Nexon\.ev/ }));
}

describe("simulation wizard", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("opens at step 1 after a run and offers the earlier results or a fresh start", async () => {
    // One source for both visits: like the API, it still holds the run when the user comes back.
    const source = new MockSource(0);
    window.localStorage.clear();
    render(
      <MemoryRouter initialEntries={["/app"]}>
        <App source={source} />
      </MemoryRouter>,
    );
    await userEvent.click(await screen.findByRole("button", { name: /Load example/ }));
    const run = await screen.findAllByRole("button", { name: /Run scenario/ });
    await waitFor(() => expect(run[0]).toBeEnabled());
    await userEvent.click(run[0]);
    await waitFor(() => expect(within(steps()).getByRole("button", { name: /Step 5: Results/ })).toHaveAttribute("aria-current", "step"));

    // Arriving again from the site ("Open the simulation", plain /app) starts at the beginning.
    cleanup();
    render(
      <MemoryRouter initialEntries={["/app"]}>
        <App source={source} />
      </MemoryRouter>,
    );
    await screen.findByText("You have a comparison from before");
    expect(within(steps()).getByRole("button", { name: /Step 1: Vehicles/ })).toHaveAttribute("aria-current", "step");

    await userEvent.click(screen.getByRole("button", { name: "View results" }));
    await waitFor(() => expect(within(steps()).getByRole("button", { name: /Step 5: Results/ })).toHaveAttribute("aria-current", "step"));
    await userEvent.click(within(steps()).getByRole("button", { name: /Step 1: Vehicles/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Start over" }));
    expect(screen.queryByText("You have a comparison from before")).not.toBeInTheDocument();
    expect(screen.queryByText(/of 2 selected/)).not.toBeInTheDocument();
  });

  it("does not show the illustrative default dataset when LIVE has no accessible versions", async () => {
    window.localStorage.clear();
    window.sessionStorage.clear();
    const source = Object.assign(new MockSource(0), {
      datasetVersions: async () => [],
    });
    Object.defineProperty(source, "mode", { value: "live" });
    render(
      <MemoryRouter initialEntries={["/app?data=live"]}>
        <App source={source} />
      </MemoryRouter>,
    );

    await userEvent.click(await screen.findByRole("radio", { name: /Passenger cars/ }));
    await userEvent.click(await screen.findByRole("radio", { name: /Compact SUV/ }));
    await screen.findByText("No accessible dataset versions");
    expect(screen.getByText("No dataset selected")).toBeInTheDocument();
    expect(screen.queryByText("seed-v0.1 (draft)")).not.toBeInTheDocument();
  });

  it("keeps a locked step focusable and says what unblocks it", async () => {
    await mount();
    const results = within(steps()).getByRole("button", { name: /Step 5: Results/ });
    expect(results).toHaveAttribute("aria-disabled", "true");
    await userEvent.click(results);
    expect(await screen.findByText(/Results opens after a run/)).toBeInTheDocument();
    // Pressing a locked step must not move the user off the current one.
    expect(within(steps()).getByRole("button", { name: /Step 1: Vehicles/ })).toHaveAttribute("aria-current", "step");
  });

  it("moves focus to the new step's question when navigating", async () => {
    await mount();
    await chooseNexonPair();
    await userEvent.click(screen.getByRole("button", { name: "Next: Scenario" }));
    const heading = await screen.findByRole("heading", { level: 2, name: "Under which conditions?" });
    await waitFor(() => expect(heading).toHaveFocus());
  });

  it("counts the selection and names the vehicles that can be removed", async () => {
    await mount();
    await userEvent.click(screen.getByRole("radio", { name: /Passenger cars/ }));
    await userEvent.click(await screen.findByRole("radio", { name: /Compact SUV/ }));
    await userEvent.click(await screen.findByRole("checkbox", { name: /Nexon petrol/ }));
    expect(screen.getByText("1 of 2 selected")).toBeInTheDocument();
    expect(screen.getByText(/Add a second vehicle to compare/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("checkbox", { name: /Nexon\.ev/ }));
    expect(screen.getByText("2 of 2 selected")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Remove Tata Nexon from the comparison/ })).toBeInTheDocument();
  });

  it("lists the assumptions on record and clears them", async () => {
    await mount();
    await chooseNexonPair();
    await userEvent.click(within(steps()).getByRole("button", { name: /Step 3: Missing data/ }));
    const kerbInput = await screen.findByLabelText(/Petrol kerb weight/);
    await userEvent.type(kerbInput, "1250");

    const review = await screen.findByRole("region", { name: "Assumptions you entered" });
    expect(within(review).getByText(/Petrol kerb weight/)).toBeInTheDocument();
    expect(within(review).getByText(/1250/)).toBeInTheDocument();

    await userEvent.click(within(review).getByRole("button", { name: /Clear all/ }));
    expect(screen.queryByRole("region", { name: "Assumptions you entered" })).not.toBeInTheDocument();
    expect(kerbInput).toHaveValue("");
  });

  it("filters to adjusted parameters and resets them", async () => {
    await mount();
    await chooseNexonPair();
    await userEvent.click(within(steps()).getByRole("button", { name: /Step 4: Parameters/ }));

    const lifetime = await screen.findByLabelText("Lifetime distance");
    await userEvent.clear(lifetime);
    await userEvent.type(lifetime, "120000");
    const reset = await screen.findByRole("button", { name: /Reset all/ });

    await userEvent.click(screen.getByRole("switch", { name: "Only adjusted" }));
    expect(screen.getByLabelText("Lifetime distance")).toBeInTheDocument();
    expect(screen.queryByLabelText("Grid emission factor")).not.toBeInTheDocument();

    await userEvent.click(reset);
    // Nothing is adjusted any more, so the filtered list says so rather than falling silent.
    expect(await screen.findByText(/No adjusted values in this group/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("switch", { name: "Only adjusted" }));
    expect(await screen.findByLabelText("Lifetime distance")).toHaveValue("150,000");
    expect(screen.queryByRole("button", { name: /Reset all/ })).not.toBeInTheDocument();
  });
});
