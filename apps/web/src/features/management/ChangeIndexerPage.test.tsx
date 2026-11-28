import { createElement, type AnchorHTMLAttributes } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api, fetchAll } from "../../lib/api";
import { ChangeIndexerPage } from "./ChangeIndexerPage";

vi.mock("../../lib/api", () => ({ api: vi.fn(), fetchAll: vi.fn() }));
vi.mock("../../components/AppLink", () => ({
  AppLink: (props: AnchorHTMLAttributes<HTMLAnchorElement>) => createElement("a", props),
}));
afterEach(cleanup);
beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(fetchAll).mockResolvedValue([
    { id: { slug: "tvdb123" }, title: "First show" },
    { id: { slug: "tvmaze83" }, title: "Second show" },
  ]);
  vi.mocked(api).mockResolvedValue({});
});

it("keeps editable indexer drafts and selection attached to show IDs across filters", async () => {
  const user = userEvent.setup();
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <ChangeIndexerPage />
    </QueryClientProvider>,
  );
  const first = await screen.findByLabelText("New show ID for First show");
  await user.type(first, "98765");
  expect(first).toHaveValue("98765");
  expect(first).toHaveFocus();
  await user.selectOptions(screen.getByLabelText("New indexer for First show"), "tmdb");
  await user.click(screen.getByLabelText("Select First show"));
  await user.click(screen.getByLabelText("tvdb", { exact: true }));
  expect(screen.queryByLabelText("New show ID for First show")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
  await user.click(screen.getByLabelText("tvdb", { exact: true }));
  expect(screen.getByLabelText("New show ID for First show")).toHaveValue("98765");
  expect(screen.getByLabelText("Select First show")).toBeChecked();
  await user.click(screen.getByRole("button", { name: "Start" }));
  await waitFor(() => expect(api).toHaveBeenCalledOnce());
  expect(api).toHaveBeenCalledWith(
    "series/changeindexer",
    expect.objectContaining({ body: JSON.stringify({ oldSlug: "tvdb123", newSlug: "tmdb98765" }) }),
  );
  expect(await screen.findByText("Queued")).toBeInTheDocument();
});

it("selects only the currently visible indexer rows and blocks missing IDs", async () => {
  const user = userEvent.setup();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ChangeIndexerPage />
    </QueryClientProvider>,
  );
  await screen.findByLabelText("Select First show");
  await user.click(screen.getByLabelText("tvmaze", { exact: true }));
  await user.click(screen.getByLabelText("Select all shows"));
  expect(screen.getByLabelText("Select First show")).toBeChecked();
  expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
  await user.type(screen.getByLabelText("New show ID for First show"), "42");
  expect(screen.getByRole("button", { name: "Start" })).toBeEnabled();
  await user.click(screen.getByLabelText("tvmaze", { exact: true }));
  expect(screen.getByLabelText("Select Second show")).not.toBeChecked();
  expect(screen.getByLabelText("Select all shows")).not.toBeChecked();
});
