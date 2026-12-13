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
  const dataset = process.env.MOBIUS_TEST_DATASET;
  const reference = process.env.MOBIUS_TEST_REFERENCE_DATASET;
  const petrol = process.env.MOBIUS_TEST_PETROL_LABEL ?? "1.2L Revotron 6MT";
  const ev = process.env.MOBIUS_TEST_EV_LABEL ?? "45 kWh LFP";
  if (!internalToken || !dataset) {
    test.skip(true, "Set MOBIUS_TEST_INTERNAL_TOKEN and MOBIUS_TEST_DATASET for the isolated authorized deployment.");
    return;
  }

  // 1. Unauthorized browser state must fail closed on restricted resources
  const unauthHealthRes = await page.request.get("/health");
  expect(unauthHealthRes.ok()).toBeTruthy();
  expect(unauthHealthRes.headers()["cache-control"] ?? "").toContain("no-store");
  const unauthHealth = await unauthHealthRes.json();
  expect(unauthHealth.internal_access_authorized).toBe(false);
  expect(unauthHealth.internal_calculation_executable).toBe(false);

  const unauthSess = await page.request.get("/api/v1/internal/session");
  expect(unauthSess.ok()).toBeTruthy();
  expect(unauthSess.headers()["cache-control"] ?? "").toContain("no-store");
  expect((await unauthSess.json()).authorized).toBe(false);

  const unauthDraftVariants = await page.request.get(
    `/api/v1/variants?dataset_version=${encodeURIComponent(dataset)}`,
  );

  // 2. Visit /app?data=live unauthenticated, verify login form appears, then sign in via UI form (HttpOnly cookie)
  await page.goto("/app?data=live");
  await page.evaluate(() => {
    localStorage.clear();
    sessionStorage.clear();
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
  expect(loginRes.headers()["cache-control"] ?? "").toContain("no-store");
  expect((await loginRes.json()).authorized).toBe(true);

  // The authorized health probe evaluates the complete restored research registry.
  await expect(tokenInput).toBeHidden({ timeout: 30_000 });
  const docCookie = await page.evaluate(() => document.cookie);
  expect(docCookie).not.toContain("mobius_internal_session");
  expect(docCookie).not.toContain(internalToken);
  const cookies = await context.cookies();
  const sessionCookie = cookies.find((c) => c.name === "mobius_internal_session");
  expect(sessionCookie?.httpOnly).toBe(true);

  const authHealthRes = await page.request.get("/health");
  const authHealth = await authHealthRes.json();
  expect(authHealth.database).toBe(true);
  expect(authHealth.internal_access_authorized).toBe(true);
  const versions = await page.request.get("/api/v1/dataset-versions");
  expect(versions.ok()).toBe(true);
  expect(await versions.json(), "Load the authorized test dataset first.").toEqual(
    expect.arrayContaining([expect.objectContaining({ label: dataset })]),
  );
  expect(unauthDraftVariants.status()).toBe(403);
  expect(authHealth.internal_calculation_executable, authHealth.internal_blockers.join("\n")).toBe(true);

  const dvSelect = page.getByRole("combobox", { name: /Dataset version/ });
  await expect(dvSelect).toBeVisible();
  if (reference) {
    await dvSelect.selectOption(reference);
    await expect(page.getByText(/Reference-only dataset: browse only/)).toBeVisible();
  }
  await dvSelect.selectOption(dataset);
  await expect(page.getByTitle("Dataset version these runs use")).toContainText(dataset);

  // Segment & Subcategory
  await page.getByRole("radio", { name: /Passenger cars/ }).click();
  await page.getByRole("radio", { name: /Compact SUV/ }).click();

  // Select ICE + EV Nexon variants
  await page.getByRole("checkbox", { name: petrol }).click();
  await page.getByRole("checkbox", { name: ev }).click();

  await page.getByRole("button", { name: "Next: Scenario" }).click();
  await page.getByRole("button", { name: "Next: Missing data" }).click();
  const useE0 = page.getByRole("button", { name: "Use E0 petrol" });
  await expect(page.getByText(/Complete ·|Unverified|unverified|Missing data/).first()).toBeVisible();
  if (await useE0.isVisible()) await useE0.click();
  await page.getByRole("button", { name: "Next: Parameters" }).click();

  // Capture initial created run IDs and stored results
  const createdRunIds = await collectDistinctRunIds(
    page,
    (url, method) => url.endsWith("/api/v1/runs") && method === "POST",
    () => page.getByRole("button", { name: /Run scenario/ }).first().click(),
    2,
  );

  const result = page.getByRole("region", { name: "Run result" });
  await expect(result).toBeVisible({ timeout: 120_000 });
  await expect(result.getByText("Internal research scenario", { exact: true })).toBeVisible();
  await expect(result.getByText(/cannot be definitively ranked/)).toBeVisible();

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
    .getByText("Definitive breakeven unavailable")).toBeVisible();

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
  await expect(result.getByText(/cannot be definitively ranked/)).toBeVisible({ timeout: 120_000 });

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

  await page.getByRole("link", { name: "Assessment report" }).click();
  await expect(page.getByText("Report export is restricted")).toBeVisible();
  await expect(page.getByRole("button", { name: "Print or save PDF" })).toHaveCount(0);
  await page.getByRole("link", { name: "Open simulation results" }).click();

  // 4. Logout through UI button clears session cookie, hides restricted data & blocks subsequent restricted requests
  await page.getByRole("button", { name: /Step 1: Vehicles/ }).click();
  const logoutRespPromise = page.waitForResponse(
    (res) => res.url().endsWith("/api/v1/internal/session") && res.request().method() === "DELETE",
  );
  await page.getByRole("button", { name: "Sign out" }).click();
  const logoutRes = await logoutRespPromise;
  expect(logoutRes.ok()).toBeTruthy();
  expect(logoutRes.headers()["cache-control"] ?? "").toContain("no-store");
  expect((await logoutRes.json()).authorized).toBe(false);

  await expect(page.getByRole("button", { name: "Open sign-in" }).first()).toBeVisible();
  const postLogoutSess = await page.request.get("/api/v1/internal/session");
  expect((await postLogoutSess.json()).authorized).toBe(false);

  const postLogoutVariants = await page.request.get(
    `/api/v1/variants?dataset_version=${encodeURIComponent(dataset)}`,
  );
  expect(postLogoutVariants.status()).toBe(403);

  const postLogoutResult = await page.request.get(`/api/v1/runs/${rerunIds[0]}/results`);
  expect(postLogoutResult.status()).toBe(403);
});
