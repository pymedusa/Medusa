import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
  RouterProvider,
} from "@tanstack/react-router";
import { api } from "../../lib/api";
import { SettingsPage } from "./SettingsPage";
vi.mock("../../lib/api", () => ({ api: vi.fn(), webRequest: vi.fn() }));
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
beforeEach(() => {
  vi.resetAllMocks();
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
});
async function mount(section: string, fragment = "", configured = true) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  if (configured) client.setQueryData(["configuration"], {});
  const history = createMemoryHistory({
    initialEntries: [`/config/${section}?fixture=kept${fragment}`],
  });
  const root = createRootRoute();
  const route = createRoute({
    getParentRoute: () => root,
    path: "/config/$section",
    validateSearch: (search: Record<string, unknown>) => search,
    component: () => <SettingsPage section={section} />,
  });
  const router = createRouter({ routeTree: root.addChildren([route]), history });
  await router.load();
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return { router, history, client };
}
it("settings tabs preserve the original path, query and hash across navigation and history", async () => {
  const { router, history } = await mount("backuprestore", "#restore");
  expect(await screen.findByRole("heading", { name: "Backup/Restore" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Restore" })).toHaveAttribute("aria-current", "page");
  expect(screen.getByLabelText("Backup file")).toBeVisible();
  expect(screen.getByLabelText("Backup directory")).not.toBeVisible();
  fireEvent.change(screen.getByLabelText("Backup file"), {
    target: { value: "/fixture/draft.zip" },
  });
  fireEvent.click(screen.getByRole("link", { name: "Backup" }));
  await waitFor(() => expect(router.state.location.hash).toBe("backup"));
  expect(router.state.location.pathname).toBe("/config/backuprestore");
  expect(router.state.location.search).toEqual({ fixture: "kept" });
  expect(screen.getByLabelText("Backup directory")).toBeVisible();
  await act(async () => history.back());
  await waitFor(() => expect(screen.getByLabelText("Backup file")).toBeVisible());
  expect(screen.getByLabelText("Backup file")).toHaveValue("/fixture/draft.zip");
  await act(async () => history.forward());
  await waitFor(() => expect(screen.getByLabelText("Backup directory")).toBeVisible());
  expect(api).not.toHaveBeenCalled();
});
it("unknown hashes fall back to the first settings tab", async () => {
  await mount("backuprestore", "#missing");
  expect(await screen.findByRole("link", { name: "Backup" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  expect(screen.getByLabelText("Backup directory")).toBeVisible();
  expect(screen.getByLabelText("Backup file")).not.toBeVisible();
});
it("decodes the original episode-naming hash and normalizes section case", async () => {
  await mount("postprocessing", "#Episode%20Naming");
  expect(await screen.findByRole("heading", { name: "Preview episode naming" })).toBeVisible();
  expect(screen.getByRole("link", { name: "Episode Naming" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  expect(screen.getByRole("heading", { name: "Test Guessit", hidden: true })).not.toBeVisible();
});
it("shows configuration loading and supports retry after a failed request", async () => {
  let reject!: (error: Error) => void;
  vi.mocked(api)
    .mockReturnValueOnce(
      new Promise((_resolve, fail) => {
        reject = fail;
      }),
    )
    .mockResolvedValue({});
  await mount("backuprestore", "", false);
  expect(await screen.findByText("Loading settings…")).toBeInTheDocument();
  reject(new Error("Settings unavailable"));
  expect(await screen.findByRole("alert")).toHaveTextContent("Settings unavailable");
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByLabelText("Backup directory")).toBeVisible();
  expect(api).toHaveBeenCalledTimes(2);
  expect(api).toHaveBeenLastCalledWith("config");
});
it("unrecognized sections show system information rather than an empty tab panel", async () => {
  vi.mocked(api).mockResolvedValue({ pythonVersion: "3.12 fixture" });
  await mount("unknown");
  expect(await screen.findByText("3.12 fixture")).toBeInTheDocument();
  expect(screen.queryByRole("navigation")).not.toBeInTheDocument();
});
