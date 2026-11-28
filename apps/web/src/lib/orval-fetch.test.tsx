import { afterEach, expect, expectTypeOf, it, vi } from "vitest";
import { cleanup, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { PropsWithChildren } from "react";
import type { OverallStatistics } from "../generated/models/overallStatistics";
import { useStatsHandlerGet0 } from "../generated/api";
import { api } from "./api";

vi.mock("./api", () => ({ api: vi.fn() }));
afterEach(cleanup);

it("the generated query returns the JSON body through the authenticated API client", async () => {
  const payload: OverallStatistics = {
    shows: { active: 3, total: 4 },
    episodes: { downloaded: 12, snatched: 2, total: 20 },
  };
  vi.mocked(api).mockResolvedValue(payload);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const { result } = renderHook(() => useStatsHandlerGet0(), {
    wrapper: ({ children }: PropsWithChildren) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    ),
  });
  expectTypeOf(result.current.data).toEqualTypeOf<OverallStatistics | undefined>();
  await waitFor(() => expect(result.current.isSuccess).toBe(true));
  expect(result.current.data).toEqual(payload);
  expect(api).toHaveBeenCalledWith("stats", expect.objectContaining({ method: "GET" }));
});
