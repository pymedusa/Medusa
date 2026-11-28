import { createElement, type AnchorHTMLAttributes, type ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api } from "../../lib/api";
import { ShowHistory } from "./ShowHistory";
import { RenamePage } from "./RenamePage";

vi.mock("../../lib/api", () => ({ api: vi.fn(), ApiError: class extends Error {} }));
vi.mock("../../components/AppLink", () => ({
  AppLink: (props: AnchorHTMLAttributes<HTMLAnchorElement>) => createElement("a", props),
}));
afterEach(cleanup);
beforeEach(() => vi.resetAllMocks());
function mount(element: ReactNode) {
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      {element}
    </QueryClientProvider>,
  );
}
it("renders only the requested season's history with both provider response formats", async () => {
  vi.mocked(api).mockResolvedValue([
    {
      id: 1,
      season: 1,
      episode: 1,
      actionDate: "2026-01-01",
      statusName: "Snatched",
      provider: { name: "First provider" },
      resource: "first-release",
    },
    {
      id: 2,
      season: 1,
      episode: 2,
      date: "2026-01-02",
      statusName: "Downloaded",
      provider: "Second provider",
      resource: "second-release",
    },
    { id: 3, season: 2, episode: 1, resource: "other-season" },
  ]);
  mount(<ShowHistory slug="tvmaze83" season={1} />);
  expect(await screen.findByText("First provider")).toBeInTheDocument();
  expect(screen.getByText("Second provider")).toBeInTheDocument();
  expect(screen.getByText("2026-01-02")).toBeInTheDocument();
  expect(screen.queryByText("other-season")).not.toBeInTheDocument();
  expect(screen.getAllByRole("row")).toHaveLength(3);
});
it("applies rename to the remaining selected row after select-all and individual deselection", async () => {
  vi.mocked(api).mockImplementation(async (_path, options) => {
    const body = JSON.parse(String(options?.body)) as { type: string };
    return body.type === "TEST_RENAME"
      ? [
          {
            slug: "s01e01",
            title: "First",
            file: { location: "/old/one.mkv", properPath: "/new/one.mkv" },
          },
          {
            slug: "s01e02",
            title: "Second",
            file: { location: "/old/two.mkv", properPath: "/new/two.mkv" },
          },
        ]
      : {};
  });
  const user = userEvent.setup();
  mount(<RenamePage slug="tvmaze83" />);
  await user.click(screen.getByRole("button", { name: "Generate preview" }));
  await screen.findByText("/new/two.mkv");
  await user.click(screen.getByLabelText("Select all rename candidates"));
  await user.click(screen.getByLabelText("Rename s01e01"));
  expect(screen.getByLabelText("Rename s01e02")).toBeChecked();
  await user.click(screen.getByRole("button", { name: "Rename 1 selected episodes" }));
  await waitFor(() =>
    expect(api).toHaveBeenCalledWith(
      "series/tvmaze83/operation",
      expect.objectContaining({
        body: JSON.stringify({ type: "RENAME_EPISODES", episodes: ["s01e02"] }),
      }),
    ),
  );
  await screen.findByText("Selected episodes renamed.");
  expect(screen.getByLabelText("Select all rename candidates")).not.toBeChecked();
});
