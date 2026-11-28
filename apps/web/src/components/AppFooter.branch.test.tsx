import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { api } from "../lib/api";
import { AppFooter } from "./AppFooter";

vi.mock("../lib/api", () => ({ api: vi.fn() }));
vi.mock("../generated/api", () => ({ useStatsHandlerGet0: () => ({ data: undefined }) }));
vi.mock("../lib/use-clock", () => ({ useClock: () => "fixture time" }));
afterEach(cleanup);
beforeEach(() => vi.resetAllMocks());

it.each([
  ["luna/react-tanstack-frontend", "luna/react-tanstack-frontend"],
  ["", "Unknown"],
  [null, "Unknown"],
])("renders the system API branch %s without inventing a default branch", async (branch, label) => {
  vi.mocked(api).mockResolvedValue({ branch, schedulers: [] });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <AppFooter />
    </QueryClientProvider>,
  );
  expect(await screen.findByText(label)).toBeInTheDocument();
  expect(api).toHaveBeenCalledExactlyOnceWith("config/system");
  expect(screen.getByRole("contentinfo")).not.toHaveTextContent("Branch: master");
});
