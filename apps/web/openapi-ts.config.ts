import { defineConfig } from "@hey-api/openapi-ts";

export default defineConfig({
  input: "./openapi.json",
  output: "./src/generated",
  plugins: [
    "@hey-api/typescript",
    "@hey-api/sdk",
    {
      name: "@hey-api/client-fetch",
      runtimeConfigPath: "./src/lib/generated-client-config.ts",
    },
    {
      name: "@tanstack/react-query",
      queryOptions: true,
      mutationOptions: true,
      // Pagination differs across Medusa resources; keep its policy in application hooks.
      infiniteQueryOptions: false,
    },
  ],
});
