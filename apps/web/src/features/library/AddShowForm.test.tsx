import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { api } from "../../lib/api";
import { AddShowForm } from "./AddShowForm";
import { ShowSearchForm } from "./ShowSearchForm";
import { addShowDefaults } from "./add-show-defaults";

vi.mock("../../lib/api", () => ({ api: vi.fn(), webRequest: vi.fn() }));
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});
const settings = {
  rootDirs: [1, "/tv", "/anime"],
  indexerDefault: 3,
  indexerDefaultLanguage: "fr",
  showDefaults: {
    status: 3,
    statusAfter: 7,
    quality: 1 + 4 * 65536,
    anime: true,
    scene: true,
    subtitles: true,
    seasonFolders: false,
    showLists: ["Anime", "Favorites"],
  },
};
const show = {
  indexer: "tvmaze",
  indexerId: 3,
  id: 83,
  title: "Example",
  date: "",
  network: "",
  added: false,
};
it("loads saved add defaults and submits the selected root, statuses, lists and qualities", async () => {
  vi.mocked(api).mockImplementation(async (path) => {
    if (path === "config/main") return settings;
    if (path === "config/consts")
      return {
        qualities: {
          values: [
            { value: 1, name: "SD TV" },
            { value: 4, name: "HD TV" },
          ],
        },
      };
    if (path === "series") return {};
    throw new Error(`Unexpected endpoint ${path}`);
  });
  const added = vi.fn();
  const user = userEvent.setup();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <AddShowForm show={show} onAdded={added} />
    </QueryClientProvider>,
  );
  await waitFor(() => expect(screen.getByLabelText("Library root folder")).toHaveValue("/anime"));
  expect(screen.getByLabelText("Metadata language")).toHaveValue("fr");
  expect(screen.getByLabelText("Existing episode status")).toHaveValue("wanted");
  expect(screen.getByLabelText("Future episode status")).toHaveValue("ignored");
  expect(screen.getByLabelText("Anime")).toBeChecked();
  expect(screen.getByLabelText("Scene numbering")).toBeChecked();
  expect(screen.getByLabelText("Download subtitles")).toBeChecked();
  expect(screen.getByLabelText("Season folders")).not.toBeChecked();
  expect(
    within(screen.getByRole("group", { name: "Allowed qualities" })).getByLabelText("SD TV"),
  ).toBeChecked();
  expect(
    within(screen.getByRole("group", { name: "Preferred upgrade qualities" })).getByLabelText(
      "HD TV",
    ),
  ).toBeChecked();
  await user.click(screen.getByRole("button", { name: "Add to library" }));
  await waitFor(() => expect(added).toHaveBeenCalledOnce());
  const options = vi.mocked(api).mock.calls.find(([path]) => path === "series")![1];
  expect(JSON.parse(String(options?.body))).toEqual({
    id: { tvmaze: 83 },
    options: {
      rootDir: "/anime",
      language: "fr",
      status: 3,
      statusAfter: 7,
      quality: { allowed: [1], preferred: [4] },
      anime: true,
      scene: true,
      subtitles: true,
      seasonFolders: false,
      showLists: ["Anime", "Favorites"],
    },
  });
});
it("uses the saved search indexer and carries the chosen search language into the selection", async () => {
  vi.mocked(api).mockImplementation(async (path) =>
    path === "config/main"
      ? settings
      : { results: [["TVmaze", 3, "", 83, "Example", "", "", "", false]] },
  );
  const selected = vi.fn();
  const user = userEvent.setup();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ShowSearchForm initialQuery="Example" onSelect={selected} />
    </QueryClientProvider>,
  );
  await waitFor(() => expect(screen.getByLabelText("Indexer")).toHaveValue("3"));
  expect(screen.getByLabelText("Language")).toHaveValue("fr");
  await user.clear(screen.getByLabelText("Language"));
  await user.type(screen.getByLabelText("Language"), "de");
  await user.click(screen.getByRole("button", { name: "Search" }));
  await user.click(await screen.findByRole("button", { name: "Select show" }));
  expect(api).toHaveBeenCalledWith(
    "internal/searchIndexersForShowName?query=Example&indexerId=3&language=de",
  );
  expect(selected).toHaveBeenCalledWith({ ...show, language: "de" });
  expect(addShowDefaults(settings, "/existing/show", "de")).toMatchObject({
    folder: "/existing/show",
    language: "de",
  });
});
