import { expect, test } from "@playwright/test";

test("Phase 2 canonical browser acceptance: auth, auto-selection, 6 categories, 100 vehicles, Nexon scenario, gates, replay, and logout", async ({
  page,
}) => {
  test.setTimeout(360_000);
  const internalToken = process.env.MOBIUS_TEST_INTERNAL_TOKEN;
  const dataset = process.env.MOBIUS_TEST_DATASET ?? "mobius-canonical-candidate-v1";
  if (!internalToken) {
    test.skip(true, "Set MOBIUS_TEST_INTERNAL_TOKEN for Phase 2 canonical browser acceptance.");
    return;
  }

  // 1. Unauthorized fail-closed checks
  const unauthHealthRes = await page.request.get("/health");
  expect(unauthHealthRes.ok()).toBeTruthy();
  const unauthHealth = await unauthHealthRes.json();
  expect(unauthHealth.internal_access_authorized).toBe(false);

  const unauthVariants = await page.request.get(
    `/api/v1/variants?dataset_version=${encodeURIComponent(dataset)}`,
  );
  expect(unauthVariants.status()).toBe(403);

  // 2. Seed stale seed-v0.1 in sessionStorage, then sign in via UI
  await page.goto("/app?data=live");
  await page.evaluate(() => {
    localStorage.clear();
    sessionStorage.setItem("mobius.catalog-version", "seed-v0.1");
  });
  await page.goto("/app?data=live");

  await page.getByRole("button", { name: "Open sign-in" }).first().click();
  const tokenInput = page.getByLabel("Access code");
  await expect(tokenInput).toBeVisible();
  await tokenInput.fill(internalToken);
  const loginRespPromise = page.waitForResponse(
    (res) => res.url().endsWith("/api/v1/internal/session") && res.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  const loginRes = await loginRespPromise;
  expect(loginRes.ok()).toBeTruthy();
  await expect(tokenInput).toBeHidden({ timeout: 30_000 });

  // 3. Automatic canonical dataset selection (ignoring stale seed-v0.1) & LIVE mode
  await expect(page.getByText(dataset, { exact: true }).first()).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("LIVE", { exact: true }).first()).toBeVisible();

  // 4. Database view: canonical candidate banner, 6 categories summing to 100, and search
  await page.getByRole("link", { name: "Database" }).click();
  await page.getByRole("tab", { name: "Vehicles & coverage" }).click();
  await expect(page.getByText(/Canonical candidate \(not yet active\): canon-2026-v1/)).toBeVisible({
    timeout: 30_000,
  });
  for (const label of [
    /CAR · Passenger cars \(68\)/,
    /2W · Two-wheelers \(19\)/,
    /3W · Three-wheelers \(5\)/,
    /LGV · Light goods vehicles \(4\)/,
    /MHGV · Medium and heavy goods \(2\)/,
    /BUS · Buses \(2\)/,
  ]) {
    await expect(page.getByRole("button", { name: label })).toBeVisible();
  }
  await page.getByRole("button", { name: /BUS · Buses \(2\)/ }).click();
  await expect(page.getByText(/Starbus/i).first()).toBeVisible();
  await page.getByRole("button", { name: "All categories" }).click();

  // 5. Simulation: Nexon petrol vs Nexon.ev
  await page.getByRole("link", { name: "Simulation", exact: true }).click();
  await page.getByRole("radio", { name: /Passenger cars/ }).click();
  await page.getByRole("radio", { name: /Compact SUV/ }).click();
  await page.getByRole("checkbox", { name: "1.2L Revotron 6MT" }).click();
  await page.getByRole("checkbox", { name: "Nexon.ev" }).click();
  await page.getByRole("button", { name: "Next: Scenario" }).click();
  // Explicitly opt in: the coverage endpoint must not infer consent from a server default.
  const validationMode = page.getByLabel("Validation mode");
  await expect(validationMode).toBeVisible();
  await validationMode.selectOption("HACKATHON");
  await expect(validationMode).toHaveValue("HACKATHON");
  await expect(page.getByRole("switch", { name: "One battery replacement" })).toBeDisabled();
  await expect(page.getByText(/Not available for this live inventory/)).toBeVisible();
  await page.getByRole("button", { name: "Next: Missing data" }).click();
  // Fail at the actual coverage gate rather than timing out on a disabled Run button.
  const dataPanel = page.getByRole("region", { name: "Missing data", exact: true });
  await expect(dataPanel.getByText("No missing inputs.", { exact: true })).toBeVisible({ timeout: 60_000 });
  await page.getByRole("button", { name: "Next: Parameters" }).click();

  const runIds: string[] = [];
  const onRunResp = (res: import("@playwright/test").Response) => {
    if (res.url().endsWith("/api/v1/runs") && res.request().method() === "POST") {
      void res
        .json()
        .then((b: { id?: string }) => {
          if (b?.id && !runIds.includes(b.id)) runIds.push(b.id);
        })
        .catch(() => {});
    }
  };
  page.on("response", onRunResp);
  const runButton = page.getByRole("button", { name: /Run scenario/ }).first();
  await expect(runButton).toBeEnabled({ timeout: 30_000 });
  await runButton.click();

  const resultRegion = page.getByRole("region", { name: "Run result" });
  await expect(resultRegion).toBeVisible({ timeout: 120_000 });
  page.off("response", onRunResp);
  expect(runIds).toHaveLength(2);

  await expect(resultRegion.getByText("Internal research scenario", { exact: true })).toBeVisible();
  await expect(resultRegion.getByText(/cannot be definitively ranked/)).toBeVisible();

  // Verify 7-stage reconciliation from API results
  for (const id of runIds) {
    const r = await page.request.get(`/api/v1/runs/${id}/results`);
    expect(r.ok()).toBeTruthy();
    const body = await r.json();
    expect(body.stages).toHaveLength(7);
    const stageSum = body.stages.reduce((acc: number, s: { kg_co2e: number }) => acc + s.kg_co2e, 0);
    expect(Math.abs(stageSum - body.total_kg_co2e)).toBeLessThan(1e-6);
  }

  // Lifecycle, Break-even gate, Sensitivity tornado, Data & sources
  await page.getByRole("tab", { name: "Lifecycle" }).click();
  await expect(
    page.getByRole("tabpanel", { name: "Lifecycle" }).getByRole("heading", { name: "Lifecycle ribbon" }).first(),
  ).toBeVisible();

  await page.getByRole("tab", { name: "Break-even" }).click();
  await expect(
    page.getByRole("tabpanel", { name: "Break-even" }).getByText("Definitive breakeven unavailable"),
  ).toBeVisible();

  await page.getByRole("tab", { name: "Sensitivity" }).click();
  const sensitivity = page.getByRole("tabpanel", { name: "Sensitivity" });
  await expect(
    sensitivity.getByRole("heading", { name: "Sensitivity is not calculated automatically for this pair" }),
  ).toBeVisible();
  await sensitivity.getByRole("button", { name: "Calculate exploratory sensitivity" }).click();
  await expect(sensitivity.locator(".tornado-pending")).toHaveCount(0, { timeout: 120_000 });
  await expect(sensitivity.getByRole("heading", { name: "What moves the result" }).first()).toBeVisible();

  await page.getByRole("tab", { name: "Data & sources" }).click();
  await expect(
    page.getByRole("tabpanel", { name: "Data & sources" }).getByRole("heading", {
      name: "Quality shares by field (V11)",
    }),
  ).toBeVisible();

  // 6. Replay the stored runs from a fresh page load.
  const replayRuns: string[] = [];
  const trackRunCreation = (request: import("@playwright/test").Request) => {
    const path = new URL(request.url()).pathname;
    if (request.method() === "POST" && /\/api\/v1\/runs(?:\/[^/]+\/rerun)?$/.test(path)) replayRuns.push(path);
  };
  page.on("request", trackRunCreation);
  await page.goto("/app/reports?data=live");
  await page.getByLabel("Historical run IDs").fill(runIds.join(", "));
  await page.getByRole("button", { name: "Load snapshot" }).click();
  await expect(page.getByText("Report export is restricted")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("button", { name: /print or save PDF/i })).toHaveCount(0);
  await page.getByRole("link", { name: "View snapshot charts" }).click();
  await expect(page.getByText("Stored runs, replayed.")).toBeVisible();
  await expect(page.getByRole("region", { name: "Run result" })).toBeVisible({ timeout: 30_000 });
  expect(replayRuns).toEqual([]);
  page.off("request", trackRunCreation);

  // 7. Logout clears restricted access
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("button", { name: "Open sign-in" }).first()).toBeVisible({ timeout: 30_000 });
  const postLogoutVariants = await page.request.get(
    `/api/v1/variants?dataset_version=${encodeURIComponent(dataset)}`,
  );
  expect(postLogoutVariants.status()).toBe(403);
  const postLogoutRun = await page.request.get(`/api/v1/runs/${runIds[0]}/results`);
  expect(postLogoutRun.status()).toBe(403);
});

test("canonical preview routes and source inspector work on mobile", async ({ page }) => {
  test.setTimeout(180_000);
  const token = process.env.MOBIUS_TEST_INTERNAL_TOKEN;
  test.skip(!token, "Set MOBIUS_TEST_INTERNAL_TOKEN for canonical browser acceptance.");
  const pageErrors: string[] = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  await page.setViewportSize({ width: 390, height: 844 });
  for (const path of ["/", "/stages", "/provenance", "/study"]) {
    await page.goto(path);
    await expect(page.locator("main")).toBeVisible();
    expect(new URL(page.url()).pathname).toBe(path);
  }
  await page.goto("/app?data=live");
  const signedIn = await page.request.post("/api/v1/internal/session", {
    headers: { Origin: new URL(page.url()).origin },
    data: { token },
  });
  expect(signedIn.ok()).toBeTruthy();
  for (const [path, title] of [
    ["/app/methodology", "LCA methodology"],
    ["/app/curate", "Data review"],
    ["/app/database", "Lifecycle database"],
    ["/app/reports", "Reports"],
  ] as const) {
    await page.goto(`${path}?data=live`);
    await expect(page.getByRole("heading", { name: title, exact: true })).toBeVisible({ timeout: 30_000 });
    expect(new URL(page.url()).pathname).toBe(path);
  }
  await page.goto("/app/database?data=live");
  await page.locator(".database-mobile-list").getByRole("button").first().click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(391);
  expect(pageErrors).toEqual([]);
});

test("canonical grid scenarios work across petrol vs petrol, EV vs EV, and EV vs petrol comparisons", async ({
  page,
}) => {
  test.setTimeout(300_000);
  const token = process.env.MOBIUS_TEST_INTERNAL_TOKEN;
  test.skip(!token, "Set MOBIUS_TEST_INTERNAL_TOKEN for canonical browser acceptance.");

  await page.goto("/app?data=live");
  const signedIn = await page.request.post("/api/v1/internal/session", {
    headers: { Origin: new URL(page.url()).origin },
    data: { token },
  });
  expect(signedIn.ok()).toBeTruthy();

  const pairs = [
    {
      label: "Bajaj Maxima C CNG vs Mahindra Zor Grand",
      segment: /Three-wheelers/,
      sub: /Goods carrier \(L5N\)/,
      first: /CNG Cargo 3W/,
      second: /DV\+ 10\.24 kWh Electric 3W/,
      gridName: /^Switch to renewables/,
      expectedGridLabel: "Switch to renewables grid",
      expectE0FullChainDisabled: true,
    },
    {
      label: "Bajaj Pulsar N160 vs Hero Xtreme 125R",
      segment: /Two-wheelers/,
      sub: /Motorcycle/,
      first: /Dual-Channel ABS 164\.8cc MT/,
      second: /IBS 124\.7cc Petrol/,
      gridName: /^Switch to renewables/,
      expectedGridLabel: "Switch to renewables grid",
      expectE0FullChainDisabled: false,
    },
    {
      label: "Ather 450X vs Ola S1 Pro",
      segment: /Two-wheelers/,
      sub: /Scooter/,
      first: /3\.7 kWh Electric Scooter/,
      second: /Gen 2 4\.0 kWh/,
      gridName: /^High ambition/,
      expectedGridLabel: "High ambition grid",
      expectE0FullChainDisabled: false,
    },
    {
      label: "Ather 450S vs TVS iQube ST",
      segment: /Two-wheelers/,
      sub: /Scooter/,
      first: /2\.9 kWh Electric Scooter/,
      second: /5\.3 kWh Electric Scooter/,
      gridName: /^High ambition/,
      expectedGridLabel: "High ambition grid",
      expectE0FullChainDisabled: false,
    },
    {
      label: "Nexon.ev vs Nexon petrol",
      segment: /Passenger cars/,
      sub: /Compact SUV/,
      first: "1.2L Revotron 6MT",
      second: "Nexon.ev",
      gridName: /^High ambition/,
      expectedGridLabel: "High ambition grid",
      expectE0FullChainDisabled: false,
    },
  ];

  for (const pair of pairs) {
    await page.goto("/app?data=live");
    await page.getByRole("radio", { name: pair.segment }).click();
    await page.getByRole("radio", { name: pair.sub }).click();
    await page.getByRole("checkbox", { name: pair.first }).first().click();
    await page.getByRole("checkbox", { name: pair.second }).first().click();

    await page.getByRole("button", { name: "Next: Scenario" }).click();
    await page.getByLabel("Validation mode").selectOption("HACKATHON");
    if (pair.expectE0FullChainDisabled) {
      await expect(
        page.getByRole("radio", { name: /E0 full-chain/i }),
      ).toBeDisabled();
    }
    await page.getByRole("radio", { name: pair.gridName }).click();

    await page.getByRole("button", { name: "Next: Missing data" }).click();
    const dataPanel = page.getByRole("region", { name: "Missing data", exact: true });
    await expect(dataPanel.getByText("No missing inputs.", { exact: true })).toBeVisible({ timeout: 60_000 });

    await page.getByRole("button", { name: "Next: Parameters" }).click();
    const runButton = page.getByRole("button", { name: /Run scenario/ }).first();
    await expect(runButton).toBeEnabled({ timeout: 30_000 });
    await runButton.click();

    const resultRegion = page.getByRole("region", { name: "Run result" });
    await expect(resultRegion).toBeVisible({ timeout: 120_000 });
    await expect(page.getByText(pair.expectedGridLabel).first()).toBeVisible();
  }
});
