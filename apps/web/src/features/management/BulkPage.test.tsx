import { createElement } from "react";
import type { AnchorHTMLAttributes } from "react";
import { it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, waitFor, cleanup } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { api, fetchAll } from "../../lib/api";
import { BulkPage } from "./BulkPage";
afterEach(cleanup);
vi.mock("../../lib/api", () => ({ api: vi.fn(), fetchAll: vi.fn() }));
vi.mock("../../components/AppLink", () => ({
  AppLink: (props: AnchorHTMLAttributes<HTMLAnchorElement>) => createElement("a", props),
}));
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(fetchAll).mockResolvedValue([
    {
      id: { slug: "tvdb123" },
      title: "Example show",
      config: { rootDir: "/tv", location: "/tv/Example show", paused: false },
    },
  ]);
  vi.mocked(api).mockResolvedValue({ errors: 0 });
});
it("preserves unmodified settings and root directories during bulk editing", async () => {
  const user = userEvent.setup();
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <BulkPage edit />
    </QueryClientProvider>,
  );
  await user.click(await screen.findByRole("checkbox", { name: "Select Example show" }));
  await user.selectOptions(screen.getByLabelText("paused"), "true");
  await user.click(screen.getByRole("button", { name: "Save settings for 1 shows" }));
  await waitFor(() => expect(api).toHaveBeenCalledWith("massedit", expect.anything()));
  const [path, options] = vi.mocked(api).mock.calls.find(([path]) => path === "massedit")!;
  expect(path).toBe("massedit");
  expect(JSON.parse(String(options?.body))).toMatchObject({
    shows: ["tvdb123"],
    options: {
      paused: true,
      anime: null,
      languageKeep: true,
      qualities: { allowed: [], preferred: [] },
      rootDirs: [{ old: "/tv", new: "/tv" }],
    },
  });
});
it("requires confirmation before deleting media files", async () => {
  const user = userEvent.setup();
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <BulkPage />
    </QueryClientProvider>,
  );
  await user.click(await screen.findByRole("checkbox", { name: "Select Example show" }));
  await user.click(screen.getByRole("checkbox", { name: "Delete files Example show" }));
  expect(screen.getByRole("button", { name: "Trigger Actions" })).toBeDisabled();
  await user.click(
    screen.getByRole("checkbox", {
      name: "I confirm removal of the selected shows and deletion of their media files.",
    }),
  );
  await user.click(screen.getByRole("button", { name: "Trigger Actions" }));
  await waitFor(() =>
    expect(api).toHaveBeenCalledWith(
      "massupdate",
      expect.objectContaining({ body: JSON.stringify({ delete: ["tvdb123"] }) }),
    ),
  );
});
