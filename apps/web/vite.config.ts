import { devtools } from "@tanstack/devtools-vite";
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
const target = "http://127.0.0.1:8081";
const apiProxy = Object.fromEntries(
  ["/api", "/token", "/getkey", "/browser", "/images", "/image", "/cache"].map((path) => [
    path,
    target,
  ]),
);
const actionProxy = Object.fromEntries(
  ["/home", "/config", "/manage", "/errorlogs", "/addShows", "/login", "/logout"].map((path) => [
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
  plugins: [devtools(), react(), tailwindcss()],
  base: "./",
  build: { outDir: "../../static/web", emptyOutDir: true, manifest: true },
  server: {
    proxy: { ...apiProxy, ...actionProxy, "/ws": { target: "ws://127.0.0.1:8081", ws: true } },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test-setup.ts"],
    exclude: ["e2e/**", "node_modules/**"],
  },
});
