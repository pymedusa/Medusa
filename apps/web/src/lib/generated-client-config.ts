import type { CreateClientConfig } from "../generated/client.gen";
import { clearSession, readResponse, sessionToken, webRoot } from "./api";

export const createClientConfig: CreateClientConfig = (config) => ({
  ...config,
  baseUrl: `${location.origin}${webRoot}`,
  credentials: "same-origin",
  // The API also accepts API keys and Basic auth. Browser sessions use only Bearer
  // auth, so their token never enters query strings or a different auth header.
  auth: (scheme) => (scheme.scheme === "bearer" ? sessionToken() : undefined),
  headers: { Accept: "application/json" },
  fetch: async (request) => {
    const response = await fetch(request);
    if (response.status === 401) clearSession();
    // Keep ApiError status/message handling shared with existing app queries.
    if (!response.ok) await readResponse(response);
    return response;
  },
});
