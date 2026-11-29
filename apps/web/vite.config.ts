import { devtools } from "@tanstack/devtools-vite";
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { showDocuments } from "./vite-show-documents.ts";
const devOrigin = process.env.MEDUSA_DEV_ORIGIN
  ? new URL(process.env.MEDUSA_DEV_ORIGIN)
  : undefined;
const target = process.env.MEDUSA_BACKEND_URL ?? "http://127.0.0.1:8081";
const apiProxy = Object.fromEntries(
  [
    "/api",
    "/openapi.json",
    "/docs",
    "/redoc",
    "/apibuilder",
    "/token",
    "/getkey",
    "/browser",
    "/images",
    "/image",
    "/cache",
    "/css",
    "/js",
    "/fonts",
    "/calendar",
    "/logout",
    "/manage/manageTorrents",
    "/errorlogs/clearerrors",
    "/errorlogs/submit_errors",
  ].map((path) => [path, target]),
);
const actionProxy = Object.fromEntries(
  ["/home", "/config", "/manage", "/errorlogs", "/addShows", "/history", "/login"].map((path) => [
    path,
    {
      target,
      bypass(request: { method?: string; url?: string; headers: { accept?: string } }) {
        if (request.method === "GET" && request.headers.accept?.includes("text/html"))
          return "/index.html";
      },
    },
  ]),
);
export default defineConfig({
  plugins: [
    showDocuments(target),
    devtools({ eventBusConfig: { enabled: false }, consolePiping: { enabled: false } }),
    react(),
    tailwindcss(),
  ],
  base: "./",
  build: { outDir: "../../static/web", emptyOutDir: true, manifest: true },
  server: {
    ...(devOrigin
      ? {
          origin: devOrigin.origin,
          allowedHosts: [devOrigin.hostname],
        }
      : {}),
    proxy: {
      ...apiProxy,
      ...actionProxy,
      "/ws": { target: target.replace(/^http/, "ws"), ws: true },
    },
  },
  test: {
    coverage: {
      provider: "v8",
      include: ["src/**/*.tsx"],
      exclude: ["src/**/*.test.tsx", "src/main.tsx"],
      reporter: ["text-summary", "json", "html"],
    },
    environment: "jsdom",
    setupFiles: ["./src/test-setup.ts"],
    exclude: ["e2e/**", "node_modules/**"],
  },
});
