/// <reference types="vitest" />
import react from "@vitejs/plugin-react";
import { copyFileSync, existsSync, mkdirSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { publicCacheFiles } from "./scripts/public-cache.ts";
import { defineConfig, loadEnv, type Plugin, type ProxyOptions } from "vite";

/**
 * CACHED mode (docs/design/13_Decisions.md): serve verified run snapshots from data/cache at
 * /cache in dev, and copy them into dist/cache on build. Only .json files are served.
 */
function runCache(): Plugin {
  const dir = resolve(process.env.MOBIUS_CACHE_DIR ?? resolve(import.meta.dirname, "../data/cache"));
  const files = new Set(existsSync(join(dir, "index.json")) ? publicCacheFiles(dir) : []);
  return {
    name: "mobius-run-cache",
    configureServer(server) {
      server.middlewares.use("/cache", (req, res) => {
        const rel = (req.url ?? "").split("?")[0].replace(/^\//, "");
        if (!files.has(rel)) {
          res.statusCode = 404;
          res.end();
          return;
        }
        res.setHeader("content-type", "application/json");
        res.end(readFileSync(join(dir, rel)));
      });
    },
    writeBundle(output) {
      if (!output.dir) return;
      for (const file of files) {
        const dest = resolve(output.dir, "cache", file);
        mkdirSync(dirname(dest), { recursive: true });
        copyFileSync(join(dir, file), dest);
      }
    },
  };
}

/**
 * Backup car images (carimage.dev) need a Bearer key that must never reach the browser. In dev, set
 * CARIMAGE_DEV_KEY and this forwards /carimage-dev?make=…&model=… to the API with the key attached.
 * Production needs the same forwarding in its web server; see web/README.md.
 */
function carImageDevProxy(key: string | undefined): Plugin {
  return {
    name: "mobius-carimage-dev-proxy",
    config() {
      return key ? { define: { "import.meta.env.VITE_CARIMAGE_DEV_PROXY": JSON.stringify("/carimage-dev") } } : {};
    },
    configureServer(server) {
      if (!key) return;
      server.middlewares.use("/carimage-dev", async (req, res) => {
        const q = new URLSearchParams((req.url ?? "").split("?")[1] ?? "");
        const allowed = new URLSearchParams();
        for (const k of ["make", "model", "year", "view", "color", "width"]) if (q.get(k)) allowed.set(k, q.get(k)!);
        try {
          const r = await fetch(`https://carimage.dev/api/v1/images/car?${allowed}`, { headers: { Authorization: `Bearer ${key}` } });
          res.statusCode = r.status;
          res.setHeader("content-type", r.headers.get("content-type") ?? "application/octet-stream");
          // Cache only real images: a 409 "still being prepared" must be asked again later.
          res.setHeader("cache-control", r.ok ? "public, max-age=86400" : "no-store");
          res.end(Buffer.from(await r.arrayBuffer()));
        } catch {
          res.statusCode = 502;
          res.end();
        }
      });
    },
  };
}

export default defineConfig(({ mode }) => {
  // Non-VITE_ keys in web/.env.local or Node env stay server-side; never expose tokens in VITE_* client bundles.
  const env = loadEnv(mode, import.meta.dirname, "");
  const apiTarget = process.env.VITE_API_PROXY ?? "http://localhost:8000";
  const internalToken = env.MOBIUS_INTERNAL_ACCESS_TOKEN ?? process.env.MOBIUS_INTERNAL_ACCESS_TOKEN;
  const loopbackOnly = Boolean(internalToken);
  const autoProxyToken =
    loopbackOnly && (env.MOBIUS_DEV_AUTO_PROXY_TOKEN ?? process.env.MOBIUS_DEV_AUTO_PROXY_TOKEN) === "1";
  const isLoopbackAddr = (addr?: string | null) =>
    addr === "127.0.0.1" || addr === "::1" || addr === "::ffff:127.0.0.1";

  const apiProxyConfig: string | ProxyOptions =
    autoProxyToken && internalToken
      ? {
          target: apiTarget,
          configure(proxy) {
            proxy.on("proxyReq", (proxyReq, req) => {
              const forwarded =
                req.headers["x-forwarded-for"] ||
                req.headers["x-real-ip"] ||
                req.headers["forwarded"];
              if (!forwarded && isLoopbackAddr(req.socket?.remoteAddress)) {
                proxyReq.setHeader("X-Mobius-Internal-Token", internalToken);
              }
            });
          },
        }
      : { target: apiTarget, changeOrigin: true };

  return {
    plugins: [react(), runCache(), carImageDevProxy(env.CARIMAGE_DEV_KEY ?? process.env.CARIMAGE_DEV_KEY)],
    resolve: { alias: { "@": resolve(import.meta.dirname, "src") } },
    server: {
      // Never expose a token-enabled dev server on network interfaces; bind loopback only.
      host: loopbackOnly ? "127.0.0.1" : true,
      port: 5173,
      allowedHosts: [".onrender.com"],
      proxy: {
        "/api": apiProxyConfig,
        "/health": apiProxyConfig,
        // Optional second API that serves only the synthetic demo dataset; the sidebar's Dataset switch
        // appears only when it answers. Set VITE_DEMO_API_PROXY (e.g. http://api-demo:8000) to enable it.
        ...(process.env.VITE_DEMO_API_PROXY
          ? { "/demo-api": { target: process.env.VITE_DEMO_API_PROXY, rewrite: (p: string) => p.replace(/^\/demo-api/, "") } }
          : {}),
      },
    },
    test: {
      environment: "jsdom",
      globals: true,
      setupFiles: ["./src/setupTests.ts"],
      include: ["src/**/*.test.{ts,tsx}"],
    },
  };
});
