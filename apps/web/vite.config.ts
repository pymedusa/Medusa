import { devtools } from "@tanstack/devtools-vite";
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
const devOrigin = process.env.MEDUSA_DEV_ORIGIN
  ? new URL(process.env.MEDUSA_DEV_ORIGIN)
  : undefined;
const target = "http://127.0.0.1:8081";
const apiProxy = Object.fromEntries(
  [
    "/api",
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
          hmr: {
            protocol: devOrigin.protocol === "https:" ? "wss" : "ws",
            host: devOrigin.hostname,
            clientPort: Number(devOrigin.port || (devOrigin.protocol === "https:" ? 443 : 80)),
          },
        }
      : {}),
    proxy: { ...apiProxy, ...actionProxy, "/ws": { target: "ws://127.0.0.1:8081", ws: true } },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test-setup.ts"],
    exclude: ["e2e/**", "node_modules/**"],
  },
});
