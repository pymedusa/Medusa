import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DisplayDate } from "./DisplayDate";
vi.mock("../lib/api", () => ({ api: vi.fn() }));
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
it("updates mounted dates immediately when saved layout preferences change", async () => {
  const client = new QueryClient({
    defaultOptions: { queries: { staleTime: Infinity, retry: false } },
  });
  const preferences = {
    dateStyle: "%d/%m/%Y",
    timeStyle: "%I:%M:%S %p",
    timezoneDisplay: "network",
    fuzzyDating: false,
    trimZero: false,
  };
  client.setQueryData(["library-layout"], preferences);
  vi.spyOn(Date, "now").mockReturnValue(new Date("2026-11-03T11:04:05Z").getTime());
  render(
    <QueryClientProvider client={client}>
      <DisplayDate value="2026-11-03T08:04:05-05:00" />
    </QueryClientProvider>,
  );
  expect(screen.getByText("03/11/2026 08:04 AM")).toHaveAttribute(
    "datetime",
    "2026-11-03T13:04:05.000Z",
  );
  act(() => {
    client.setQueryData(["library-layout"], { ...preferences, fuzzyDating: true, trimZero: true });
  });
  expect(await screen.findByText("in 2 hours")).toHaveAttribute("title", "3/11/2026 8:04:05 AM");
  act(() => {
    client.setQueryData(["library-layout"], {
      ...preferences,
      dateStyle: "%Y-%m-%d",
      timeStyle: "%H:%M:%S",
      trimZero: true,
    });
  });
  expect(await screen.findByText("2026-11-3 8:04")).toBeInTheDocument();
});
