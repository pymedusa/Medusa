import { defineConfig } from "orval";

export default defineConfig({
  medusa: {
    input: {
      target: "./openapi.json",
      // Add operations here as their backend response schemas become explicit.
      filters: { operationIds: ["StatsHandler_get_0"] },
    },
    output: {
      target: "./src/generated/api.ts",
      schemas: "./src/generated/models",
      client: "react-query",
      httpClient: "fetch",
      mode: "single",
      clean: true,
      indexFiles: false,
      override: {
        fetch: { includeHttpResponseReturnType: false },
        mutator: { path: "./src/lib/orval-fetch.ts", name: "orvalFetch" },
      },
    },
  },
});
