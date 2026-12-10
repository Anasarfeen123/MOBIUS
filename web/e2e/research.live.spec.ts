import { expect, test } from "@playwright/test";

async function collectDistinctRunIds(
  page: import("@playwright/test").Page,
  matcher: (url: string, method: string) => boolean,
  trigger: () => Promise<void>,
  expectedCount = 2,
): Promise<string[]> {
  const ids: string[] = [];
  const seen = new Set<string>();
  let resolveDone!: () => void;
  const done = new Promise<void>((res) => {
    resolveDone = res;
  });
  const onResponse = (res: import("@playwright/test").Response) => {
    if (!matcher(res.url(), res.request().method())) return;
    void res
      .json()
      .then((body: { id?: string }) => {
        if (body?.id && !seen.has(body.id)) {
          seen.add(body.id);
          ids.push(body.id);
          if (ids.length >= expectedCount) resolveDone();
        }
      })
      .catch(() => {});
  };
  page.on("response", onResponse);
  try {
    await trigger();
    await Promise.race([
      done,
      new Promise((_, rej) =>
        setTimeout(() => rej(new Error(`Timed out waiting for ${expectedCount} run IDs; got ${ids.length}`)), 30_000),
      ),
    ]);
  } finally {
    page.off("response", onResponse);
  }
  return ids;
}

test("live research scenario enforces auth, logout, immutable rerun ids and seven-stage reconciliation", async ({
  page,
  context,
}) => {
  test.setTimeout(240_000);
  const internalToken = process.env.MOBIUS_TEST_INTERNAL_TOKEN;
  if (!internalToken) {
    test.skip(true, "MOBIUS_TEST_INTERNAL_TOKEN is required for the authorized Nexon deployment.");
    return;
  }

  // 1. Unauthorized browser state must fail closed on restricted resources
  const unauthHealthRes = await page.request.get("/health");
  expect(unauthHealthRes.ok()).toBeTruthy();
  expect(unauthHealthRes.headers()["cache-control"] ?? "").toContain("no-store");
  const unauthHealth = await unauthHealthRes.json();
  expect(unauthHealth.production_executable).toBe(false);
  expect(unauthHealth.internal_access_authorized).toBe(false);
  expect(unauthHealth.internal_calculation_executable).toBe(false);

  const unauthSess = await page.request.get("/api/v1/internal/session");
  expect(unauthSess.ok()).toBeTruthy();
  expect(unauthSess.headers()["cache-control"] ?? "").toContain("no-store");
  expect((await unauthSess.json()).authorized).toBe(false);

  const unauthDraftVariants = await page.request.get(
    "/api/v1/variants?dataset_version=nexon-research-scenario-20261208-v3",
  );

  // 2. Visit /app?data=live unauthenticated, verify login form appears, then sign in via UI form (HttpOnly cookie)
  await page.goto("/app?data=live");
  await page.evaluate(() => {
    localStorage.clear();
    sessionStorage.clear();
  });
  await page.goto("/app?data=live");

  const tokenInput = page.getByLabel("Internal research access");
  await expect(tokenInput).toBeVisible();
  await tokenInput.fill(internalToken);
  const loginRespPromise = page.waitForResponse(
    (res) => res.url().endsWith("/api/v1/internal/session") && res.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Unlock research data" }).click();
  const loginRes = await loginRespPromise;
  expect(loginRes.ok()).toBeTruthy();
  expect(loginRes.headers()["cache-control"] ?? "").toContain("no-store");
  expect((await loginRes.json()).authorized).toBe(true);

  await expect(tokenInput).toBeHidden();
  const docCookie = await page.evaluate(() => document.cookie);
  expect(docCookie).not.toContain("mobius_internal_session");
  expect(docCookie).not.toContain(internalToken);
  const cookies = await context.cookies();
  const sessionCookie = cookies.find((c) => c.name === "mobius_internal_session");
  expect(sessionCookie?.httpOnly).toBe(true);

  const authHealthRes = await page.request.get("/health");
  const authHealth = await authHealthRes.json();
  expect(authHealth.database).toBe(true);
  expect(authHealth.production_executable).toBe(false);
  expect(authHealth.internal_access_authorized).toBe(true);
  const versions = await page.request.get("/api/v1/dataset-versions");
  expect(versions.ok()).toBe(true);
  expect(await versions.json(), "Restore the authorized Nexon v3 research backup first.").toEqual(
    expect.arrayContaining([expect.objectContaining({ label: "nexon-research-scenario-20261208-v3" })]),
  );
  expect(unauthDraftVariants.status()).toBe(403);
  expect(authHealth.internal_calculation_executable, authHealth.internal_blockers.join("\n")).toBe(true);

  // Verify reference-only & blocked pre-0020 v2 datasets stay honestly non-eligible, then select v3
  const dvSelect = page.getByRole("combobox", { name: /Dataset version/ });
  await expect(dvSelect).toBeVisible();
  await expect(dvSelect.locator('option[value="nexon-research-scenario-20261208-v2"]')).toContainText(
    "Draft (incomplete)",
  );
  await expect(dvSelect.locator('option[value="nexon-research-scenario-20261208-v3"]')).toContainText(
    "Internal research scenario (non-production)",
  );
  await dvSelect.selectOption("research-reference-253-20261207");
  await expect(page.getByText(/Reference-only dataset: browse only/)).toBeVisible();

  await dvSelect.selectOption("nexon-research-scenario-20261208-v3");
  await expect(page.getByTitle("Dataset version these runs use")).toContainText(
    "nexon-research-scenario-20261208-v3",
  );

  // Segment & Subcategory
  await page.getByRole("radio", { name: /Passenger cars/ }).click();
  await page.getByRole("radio", { name: /Compact SUV/ }).click();

  // Select ICE + EV Nexon variants
  await page.getByRole("checkbox", { name: /1\.2L Revotron 6MT/ }).click();
  await page.getByRole("checkbox", { name: /45 kWh LFP/ }).click();

  await page.getByRole("button", { name: "Next: Scenario" }).click();
  await page.getByRole("button", { name: "Next: Missing data" }).click();
  // Default E20 blend surfaces unverified gap with a quick "Use E0 petrol" benchmark action
  await expect(page.getByText(/Fuel-economy blend basis and E20 penalty are unverified/)).toBeVisible();
  await page.getByRole("button", { name: "Use E0 petrol" }).click();
  await expect(page.getByText(/Complete · 0 assumed/)).toBeVisible();
  await page.getByRole("button", { name: "Next: Parameters" }).click();

  // Capture initial created run IDs and stored results
  const createdRunIds = await collectDistinctRunIds(
    page,
    (url, method) => url.endsWith("/api/v1/runs") && method === "POST",
    () => page.getByRole("button", { name: /Run scenario/ }).first().click(),
    2,
  );

  const result = page.getByRole("region", { name: "Run result" });
  await expect(result.getByText("Difference", { exact: true })).toBeVisible({ timeout: 120_000 });
  await expect(result.getByText(/^EV − petrol · the EV is/)).toBeVisible();
  await expect(result.getByText("Internal research scenario · mixed-GWP draft")).toBeVisible();
  await expect(result.getByText(/mixed-GWP research draft/)).toBeVisible();

  expect(createdRunIds).toHaveLength(2);
  const initialResults = await Promise.all(
    createdRunIds.map(async (id) => {
      const r = await page.request.get(`/api/v1/runs/${id}/results`);
      expect(r.ok()).toBeTruthy();
      expect(r.headers()["cache-control"] ?? "").toContain("no-store");
      return r.json();
    }),
  );

  // Verify exact seven-stage reconciliation for both runs
  for (const res of initialResults) {
    expect(res.stages).toHaveLength(7);
    expect(res.eol_credit_kg_co2e).toBeLessThan(0);
    const stageSum = res.stages.reduce((acc: number, s: { kg_co2e: number }) => acc + s.kg_co2e, 0);
    expect(Math.abs(stageSum - res.total_kg_co2e)).toBeLessThan(1e-6);
  }

  // Verify Lifecycle, Break-even, Sensitivity, Data & sources tabs
  await page.getByRole("tab", { name: "Lifecycle" }).click();
  const lifecycle = page.getByRole("tabpanel", { name: "Lifecycle" });
  await expect(lifecycle.getByRole("heading", { name: "Lifecycle ribbon" }).first()).toBeVisible();
  await expect(lifecycle.getByRole("img", { name: /end-of-life credits.*reported separately/i }).first()).toBeVisible();

  await page.getByRole("tab", { name: "Break-even" }).click();
  await expect(page.getByRole("tabpanel", { name: "Break-even" })
    .getByRole("img", { name: /Cumulative emissions over distance/ })).toBeVisible();

  await page.getByRole("tab", { name: "Sensitivity" }).click();
  const sensitivity = page.getByRole("tabpanel", { name: "Sensitivity" });
  await expect(sensitivity.locator(".tornado-pending")).toHaveCount(0, { timeout: 120_000 });
  await expect(sensitivity.getByRole("heading", { name: "What moves the result" }).first()).toBeVisible();

  await page.getByRole("tab", { name: "Data & sources" }).click();
  await expect(
    page.getByRole("tabpanel", { name: "Data & sources" }).getByRole("heading", {
      name: "Quality shares by field (V11)",
    }),
  ).toBeVisible();

  // 3. Snapshot Re-run: capture new run IDs, wait for completion, and assert immutable totals & stages
  const rerunIds = await collectDistinctRunIds(
    page,
    (url, method) => url.includes("/rerun") && method === "POST",
    () => page.getByRole("button", { name: "Re-run snapshot" }).click(),
    2,
  );
  await expect(page.getByRole("button", { name: "Re-run snapshot" })).toBeVisible({ timeout: 120_000 });
  await expect(result.getByText(/^EV − petrol · the EV is/)).toBeVisible({ timeout: 120_000 });

  expect(rerunIds).toHaveLength(2);
  for (const rid of rerunIds) {
    expect(createdRunIds).not.toContain(rid);
  }
  const rerunResults = await Promise.all(
    rerunIds.map(async (id) => {
      const r = await page.request.get(`/api/v1/runs/${id}/results`);
      expect(r.ok()).toBeTruthy();
      return r.json();
    }),
  );
  const initialByVariant = Object.fromEntries(initialResults.map((r) => [r.variant_id, r]));
  for (const rr of rerunResults) {
    const orig = initialByVariant[rr.variant_id];
    expect(orig).toBeTruthy();
    expect(Math.abs(rr.total_kg_co2e - orig.total_kg_co2e)).toBeLessThan(1e-9);
    expect(rr.eol_credit_kg_co2e).toBe(orig.eol_credit_kg_co2e);
    expect(rr.stages).toHaveLength(7);
    for (let i = 0; i < 7; i++) {
      expect(rr.stages[i].stage).toBe(orig.stages[i].stage);
      expect(Math.abs(rr.stages[i].kg_co2e - orig.stages[i].kg_co2e)).toBeLessThan(1e-9);
    }
  }

  await page.screenshot({ path: test.info().outputPath("research-live-results.png"), fullPage: true });

  // 4. Logout through UI button clears session cookie, hides restricted data & blocks subsequent restricted requests
  await page.getByRole("button", { name: /Step 1: Vehicles/ }).click();
  const logoutRespPromise = page.waitForResponse(
    (res) => res.url().endsWith("/api/v1/internal/session") && res.request().method() === "DELETE",
  );
  await page.getByRole("button", { name: "Lock research access" }).click();
  const logoutRes = await logoutRespPromise;
  expect(logoutRes.ok()).toBeTruthy();
  expect(logoutRes.headers()["cache-control"] ?? "").toContain("no-store");
  expect((await logoutRes.json()).authorized).toBe(false);

  await expect(page.getByLabel("Internal research access")).toBeVisible();
  const postLogoutSess = await page.request.get("/api/v1/internal/session");
  expect((await postLogoutSess.json()).authorized).toBe(false);

  const postLogoutVariants = await page.request.get(
    "/api/v1/variants?dataset_version=nexon-research-scenario-20261208-v3",
  );
  expect(postLogoutVariants.status()).toBe(403);

  const postLogoutResult = await page.request.get(`/api/v1/runs/${rerunIds[0]}/results`);
  expect(postLogoutResult.status()).toBe(403);
});
