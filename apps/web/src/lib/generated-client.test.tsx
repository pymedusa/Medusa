import { afterEach, beforeEach, expect, expectTypeOf, it, vi } from "vitest";
import { cleanup, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider, useMutation } from "@tanstack/react-query";
import type { PropsWithChildren } from "react";
import type { OverallStatistics } from "../generated/types.gen";

const payload: OverallStatistics = {
  shows: { active: 3, total: 4 },
  episodes: { downloaded: 12, snatched: 2, total: 20 },
};
let sdk: typeof import("../generated/sdk.gen");
let options: typeof import("../generated/@tanstack/react-query.gen");
let transport: typeof import("./api");
let useStatistics: typeof import("./use-statistics").useStatistics;
let queryClient: QueryClient;
const fetchMock = vi.fn<typeof fetch>();

beforeEach(async () => {
  vi.resetModules();
  document.head.innerHTML = '<meta name="medusa-web-root" content="/medusa/">';
  vi.stubGlobal("fetch", fetchMock);
  fetchMock.mockReset();
  transport = await import("./api");
  sdk = await import("../generated/sdk.gen");
  options = await import("../generated/@tanstack/react-query.gen");
  ({ useStatistics } = await import("./use-statistics"));
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
});

afterEach(() => {
  cleanup();
  queryClient.clear();
  document.head.innerHTML = "";
  vi.unstubAllGlobals();
});

function wrapper({ children }: PropsWithChildren) {
  return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>;
}

it("returns a typed statistics body through the real generated query and browser session", async () => {
  fetchMock
    .mockResolvedValueOnce(new Response("fixture.signed.token"))
    .mockResolvedValueOnce(Response.json(payload));
  const { result } = renderHook(() => useStatistics(), { wrapper });
  expectTypeOf(result.current.data).toEqualTypeOf<OverallStatistics | undefined>();
  await waitFor(() => expect(result.current.isSuccess).toBe(true));
  expect(result.current.data).toEqual(payload);
  expect(fetchMock.mock.calls[0]).toEqual([
    "/medusa/token",
    { credentials: "same-origin", redirect: "manual" },
  ]);
  const request = fetchMock.mock.calls[1]![0] as Request;
  expect(request.url).toBe(`${location.origin}/medusa/api/v2/stats`);
  expect(request.credentials).toBe("same-origin");
  expect(request.headers.get("Authorization")).toBe("Bearer fixture.signed.token");
  expect(request.headers.get("X-Api-Key")).toBeNull();
  expect(request.headers.get("Accept")).toBe("application/json");
  expect(
    JSON.stringify(
      queryClient
        .getQueryCache()
        .getAll()
        .map((q) => q.queryKey),
    ),
  ).not.toContain("fixture.signed.token");
});

it("shares one token bootstrap with concurrent generated and handwritten requests", async () => {
  fetchMock.mockImplementation(async (input) =>
    typeof input === "string" && input.endsWith("/token")
      ? new Response("fixture.signed.token")
      : Response.json(payload),
  );
  await Promise.all([sdk.statsHandlerGet0(), transport.api("stats"), sdk.statsHandlerGet0()]);
  expect(fetchMock.mock.calls.filter(([input]) => input === "/medusa/token")).toHaveLength(1);
  expect(fetchMock).toHaveBeenCalledTimes(4);
});

it.each([
  [401, { error: "Expired token" }, "Expired token"],
  [403, { detail: "Forbidden" }, "Forbidden"],
  [500, null, "Request failed (500)"],
])(
  "retains app error handling for HTTP %s and refreshes expired credentials",
  async (status, body, message) => {
    fetchMock
      .mockResolvedValueOnce(new Response("fixture.signed.token"))
      .mockResolvedValueOnce(Response.json(body, { status }));
    await expect(sdk.statsHandlerGet0({ throwOnError: true })).rejects.toMatchObject({
      name: "ApiError",
      status,
      message,
    });
    fetchMock.mockResolvedValueOnce(new Response("refreshed.signed.token"));
    expect(await transport.sessionToken()).toBe(
      status === 401 ? "refreshed.signed.token" : "fixture.signed.token",
    );
    expect(fetchMock).toHaveBeenCalledTimes(status === 401 ? 3 : 2);
  },
);

it("propagates a denied session without sending an API request", async () => {
  fetchMock.mockResolvedValueOnce(new Response(null, { status: 403 }));
  await expect(sdk.statsHandlerGet0({ throwOnError: true })).rejects.toMatchObject({
    name: "ApiError",
    status: 401,
  });
  expect(fetchMock).toHaveBeenCalledTimes(1);
});

it("retains documented validation details and authentication error fields", async () => {
  const detail = [
    { loc: ["body", "config", "paused"], msg: "Invalid boolean", type: "bool_parsing" },
  ];
  fetchMock
    .mockResolvedValueOnce(new Response("fixture.signed.token"))
    .mockResolvedValueOnce(Response.json({ detail }, { status: 422 }))
    .mockResolvedValueOnce(Response.json({ error: "Expired token" }, { status: 401 }));
  const validation = await sdk.updateSeries({
    path: { series_slug: "tvdb123" },
    body: { config: { paused: true } },
  });
  expect(validation.error).toMatchObject({ name: "ApiError", status: 422, detail });
  const expired = await sdk.statsHandlerGet0();
  expect(expired.error).toMatchObject({ name: "ApiError", status: 401, error: "Expired token" });
});

it("uses named parameters in generated keys and serializes the same query", async () => {
  const query = { page: 2, limit: 25, paused: false, detailed: true };
  const key = options.getSeriesListQueryKey({ query });
  expect(key).toEqual([{ _id: "getSeriesList", baseUrl: `${location.origin}/medusa`, query }]);
  fetchMock
    .mockResolvedValueOnce(new Response("fixture.signed.token"))
    .mockResolvedValueOnce(Response.json([]));
  await queryClient.fetchQuery(options.getSeriesListOptions({ query }));
  const request = fetchMock.mock.calls[1]![0] as Request;
  expect(Object.fromEntries(new URL(request.url).searchParams)).toEqual({
    page: "2",
    limit: "25",
    paused: "false",
    detailed: "true",
  });
});

it("forwards query cancellation to fetch", async () => {
  let request: Request | undefined;
  fetchMock.mockResolvedValueOnce(new Response("fixture.signed.token"));
  fetchMock.mockImplementationOnce((input) => {
    request = input as Request;
    return new Promise((_, reject) => {
      request!.signal.addEventListener("abort", () => reject(request!.signal.reason), {
        once: true,
      });
    });
  });
  const pending = queryClient.fetchQuery(options.statsHandlerGet0Options()).catch(() => undefined);
  await waitFor(() => expect(request).toBeDefined());
  await queryClient.cancelQueries({ queryKey: options.statsHandlerGet0QueryKey() });
  await pending;
  expect(request!.signal.aborted).toBe(true);
});

it("generates usable mutation options with the original path and JSON body", async () => {
  fetchMock
    .mockResolvedValueOnce(new Response("fixture.signed.token"))
    .mockResolvedValueOnce(Response.json({ config: { paused: true } }));
  const { result } = renderHook(() => useMutation(options.updateSeriesMutation()), { wrapper });
  await result.current.mutateAsync({
    path: { series_slug: "tvdb123" },
    body: { config: { paused: true } },
  });
  const request = fetchMock.mock.calls[1]![0] as Request;
  expect(request.method).toBe("PATCH");
  expect(request.url).toBe(`${location.origin}/medusa/api/v2/series/tvdb123`);
  expect(request.headers.get("Content-Type")).toBe("application/json");
  expect(await request.json()).toEqual({ config: { paused: true } });
});

it("supports empty deletion responses without attempting to parse JSON", async () => {
  fetchMock
    .mockResolvedValueOnce(new Response("fixture.signed.token"))
    .mockResolvedValueOnce(new Response(null, { status: 204 }));
  const result = await sdk.deleteSeries({ path: { series_slug: "tvdb123" }, throwOnError: true });
  expect(result).not.toHaveProperty("error");
  expect(result.response.status).toBe(204);
});

it("keeps response headers available to SDK callers that need pagination counts", async () => {
  fetchMock
    .mockResolvedValueOnce(new Response("fixture.signed.token"))
    .mockResolvedValueOnce(Response.json([], { headers: { "X-Pagination-Count": "1000" } }));
  const result = await sdk.getSeriesList({ throwOnError: true });
  expect(result.data).toEqual([]);
  expect(result.response.headers.get("X-Pagination-Count")).toBe("1000");
});
