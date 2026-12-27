import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LiveSource } from "../data/source";

vi.mock("../context/CatalogContext", () => ({ useCatalog: () => ({}) }));
const { SignInPrompt } = await import("../components/SignIn");

const reply = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });

afterEach(() => vi.unstubAllGlobals());

describe("coverage checks on the live API", () => {
  it("shares one request between steps that ask for the same check", async () => {
    const fetch = vi.fn(async () => reply(200, { variant_id: "a", gaps: [] }));
    vi.stubGlobal("fetch", fetch);
    const source = new LiveSource("");
    await Promise.all([source.coverage("a"), source.coverage("a")]);
    await source.coverage("a");
    expect(fetch).toHaveBeenCalledTimes(1);
    await source.coverage("b");
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it("asks again after a failure", async () => {
    const fetch = vi.fn().mockResolvedValueOnce(reply(503, { detail: "starting" })).mockResolvedValueOnce(reply(200, { variant_id: "a", gaps: [] }));
    vi.stubGlobal("fetch", fetch);
    const source = new LiveSource("");
    await expect(source.coverage("a")).rejects.toMatchObject({ status: 503 });
    await expect(source.coverage("a")).resolves.toMatchObject({ variant_id: "a" });
  });
});

it("shows a missing sign-in as a sign-in, not as a failure", () => {
  render(<SignInPrompt />);
  expect(screen.getByRole("heading", { name: "Sign in to continue" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Open sign-in" })).toBeInTheDocument();
  expect(screen.queryByText("Something went wrong")).toBeNull();
});
