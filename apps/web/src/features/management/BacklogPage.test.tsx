import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { api } from "../../lib/api";
import { BacklogPage } from "./BacklogPage";

vi.mock("../../lib/api", () => ({ api: vi.fn() }));
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

it("loads saved backlog filters before requesting episodes and persists changed choices", async () => {
  let backlogOverview = { period: "one_week", status: "wanted" };
  vi.mocked(api).mockImplementation(async (path, options) => {
    if (path === "config/layout") return { backlogOverview, fuzzyDating: false };
    if (path === "config/main" && options?.method === "PATCH") {
      backlogOverview = JSON.parse(String(options.body)).layout.backlogOverview;
      return {};
    }
    if (path.startsWith("internal/getEpisodeBacklog?")) return [];
    throw new Error(`Unexpected endpoint ${path}`);
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const user = userEvent.setup();
  const view = render(
    <QueryClientProvider client={client}>
      <BacklogPage />
    </QueryClientProvider>,
  );
  await waitFor(() => expect(screen.getByLabelText("Aired within")).toHaveValue("one_week"));
  expect(screen.getByLabelText("Status")).toHaveValue("wanted");
  expect(api).toHaveBeenCalledWith("internal/getEpisodeBacklog?period=one_week&status=wanted");
  expect(api).not.toHaveBeenCalledWith("internal/getEpisodeBacklog?period=all&status=all");
  await user.selectOptions(screen.getByLabelText("Aired within"), "one_month");
  await waitFor(() =>
    expect(api).toHaveBeenCalledWith("internal/getEpisodeBacklog?period=one_month&status=wanted"),
  );
  await waitFor(() => expect(screen.getByLabelText("Status")).toBeEnabled());
  await user.selectOptions(screen.getByLabelText("Status"), "quality");
  await waitFor(() =>
    expect(api).toHaveBeenCalledWith("internal/getEpisodeBacklog?period=one_month&status=quality"),
  );
  view.unmount();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <BacklogPage />
    </QueryClientProvider>,
  );
  await waitFor(() => expect(screen.getByLabelText("Aired within")).toHaveValue("one_month"));
  expect(screen.getByLabelText("Status")).toHaveValue("quality");
});
