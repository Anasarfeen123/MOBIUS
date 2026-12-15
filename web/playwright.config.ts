import { defineConfig } from "@playwright/test";

// Default E2E uses ILLUSTRATIVE mode. The opt-in synthetic suite uses a
// disposable PostgreSQL API started separately by tests.synthetic_server.
const port = Number(process.env.MOBIUS_E2E_PORT || 5180);
const synthetic = process.env.MOBIUS_SYNTHETIC_BROWSER === "1";
const research = process.env.MOBIUS_RESEARCH_BROWSER === "1";
const canonicalPhase2 = process.env.MOBIUS_CANONICAL_BROWSER === "1";
const liveTarget = process.env.MOBIUS_TEST_API_ORIGIN;
if ((research || canonicalPhase2) && (!liveTarget || !/^http:\/\/(?:127\.0\.0\.1|localhost):[1-9][0-9]*$/.test(liveTarget))) {
  throw new Error("Set MOBIUS_TEST_API_ORIGIN to an isolated loopback test API.");
}
export default defineConfig({
  testDir: "e2e",
  testMatch: canonicalPhase2
    ? "canonical.phase2.spec.ts"
    : research
      ? "research.live.spec.ts"
      : synthetic
        ? "live.synthetic.spec.ts"
        : ["assessment.spec.ts", "final.contract.spec.ts", "catalog.editorial.spec.ts", "review.findings.spec.ts"],
  timeout: 30_000,
  fullyParallel: false,
  reporter: process.env.CI ? "github" : "list",
  use: {
    baseURL: `http://localhost:${port}`,
    viewport: { width: 1440, height: 900 },
    launchOptions: process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {},
  },
  webServer: {
    command: `./node_modules/.bin/vite --port ${port} --strictPort --bypass-lock`,
    port,
    reuseExistingServer: !process.env.CI,
    env: {
      VITE_DATA_MODE: synthetic || research || canonicalPhase2 ? "live" : "mock",
      MOBIUS_DEV_AUTO_PROXY_TOKEN: "0",
      ...(research || canonicalPhase2 ? { VITE_API_PROXY: liveTarget! } : {}),
    },
  },
});
