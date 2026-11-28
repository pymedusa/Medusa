import { createElement, type AnchorHTMLAttributes } from "react";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api } from "../../lib/api";
import { AliasesEditor } from "./AliasesEditor";
import { ChangeIndexerPanel } from "./ChangeIndexerPanel";
import { SearchTemplatesEditor } from "./SearchTemplatesEditor";
import { ShowEditForm } from "./ShowEditForm";
import { ShowAdvancedForm } from "./ShowAdvancedForm";
import { exampleShow, renderLibrary } from "./library-test-utils";
vi.mock("../../lib/api", () => ({ api: vi.fn(), webRequest: vi.fn(), webRoot: "" }));
vi.mock("../../components/AppLink", () => ({
  AppLink: (props: AnchorHTMLAttributes<HTMLAnchorElement>) => createElement("a", props),
}));
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(api).mockImplementation(async (path) =>
    path === "config/consts" ? { qualities: { values: [{ value: 4, name: "HD TV" }] } } : {},
  );
});
it("adds a season-specific alias, resets its form, and only removes local aliases", async () => {
  const aliases = [
    { id: 1, name: "Automatic title", season: null, type: "scene" },
    { id: 2, name: "Local title", season: 1, type: "local" },
  ];
  vi.mocked(api).mockImplementation(async (path) => (path.startsWith("alias?") ? aliases : {}));
  const user = userEvent.setup();
  renderLibrary(<AliasesEditor slug="tvmaze83" />);
  await screen.findByText(/Automatic title/);
  expect(screen.getAllByRole("button", { name: "Remove" })).toHaveLength(1);
  await user.type(screen.getByLabelText("Alternate title"), "Other title");
  await user.clear(screen.getByLabelText("Season"));
  await user.type(screen.getByLabelText("Season"), "2");
  await user.click(screen.getByRole("button", { name: "Add alias" }));
  await waitFor(() =>
    expect(api).toHaveBeenCalledWith("alias", {
      method: "POST",
      body: JSON.stringify({ name: "Other title", season: 2, series: "tvmaze83", type: "local" }),
    }),
  );
  await waitFor(() => expect(screen.getByLabelText("Alternate title")).toHaveValue(""));
  await user.click(screen.getByRole("button", { name: "Remove" }));
  await waitFor(() => expect(api).toHaveBeenCalledWith("alias/2", { method: "DELETE" }));
});
it("shows alias loading failures instead of hiding the problem", async () => {
  vi.mocked(api).mockRejectedValue(new Error("Alias database unavailable"));
  renderLibrary(<AliasesEditor slug="tvmaze83" />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Alias database unavailable");
});
it("requires confirmation before changing to the selected metadata indexer", async () => {
  vi.mocked(api).mockImplementation(async (path) =>
    path.startsWith("internal/search")
      ? { results: [["TVDB", 1, "", 123, "Matched show", "", "", "", false]] }
      : {},
  );
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  const user = userEvent.setup();
  renderLibrary(<ChangeIndexerPanel show={exampleShow} />);
  await user.click(screen.getByText("Change metadata indexer"));
  await waitFor(() => expect(screen.getByRole("button", { name: "Search" })).toBeEnabled());
  await user.click(screen.getByRole("button", { name: "Search" }));
  await user.click(await screen.findByRole("button", { name: "Select show" }));
  expect(api).not.toHaveBeenCalledWith("series/changeindexer", expect.anything());
  confirm.mockReturnValue(true);
  await user.click(screen.getByRole("button", { name: "Select show" }));
  expect(await screen.findByText(/Indexer change queued/)).toBeInTheDocument();
  expect(api).toHaveBeenCalledWith("series/changeindexer", {
    method: "POST",
    body: JSON.stringify({ oldSlug: "tvmaze83", newSlug: "tvdb123" }),
  });
});
it("edits show monitoring and normalized release words while preserving quality selection", async () => {
  const user = userEvent.setup();
  renderLibrary(<ShowEditForm show={exampleShow} />);
  await screen.findAllByLabelText("HD TV");
  await user.click(screen.getByLabelText("Pause monitoring"));
  await user.type(
    screen.getByLabelText("Required release words (comma separated)"),
    "WEB,  HEVC, ",
  );
  await user.click(screen.getByRole("button", { name: "Save settings" }));
  await screen.findByText("Show settings saved.");
  const body = JSON.parse(
    String(vi.mocked(api).mock.calls.find(([, options]) => options?.method === "PATCH")![1]?.body),
  );
  expect(body).toMatchObject({
    language: "en",
    config: {
      location: "/tv/Example",
      paused: true,
      qualities: { allowed: [4], preferred: [] },
      release: { requiredWords: ["WEB", "HEVC"], ignoredWords: [] },
    },
  });
});
it("saves future episode status, offset, show lists and anime release exceptions", async () => {
  const user = userEvent.setup();
  renderLibrary(<ShowAdvancedForm show={exampleShow} />);
  await user.selectOptions(screen.getByLabelText("Future episode status"), "Wanted");
  await user.clear(screen.getByLabelText("Air-date offset (days)"));
  await user.type(screen.getByLabelText("Air-date offset (days)"), "2");
  await user.type(screen.getByLabelText(/Show lists/), "Anime, Favorites");
  await user.type(screen.getByLabelText(/Blocked anime release groups/), "Bad, Worse");
  await user.click(screen.getByLabelText("Exclude global required words"));
  await user.click(screen.getByRole("button", { name: "Save advanced settings" }));
  await screen.findByText("Advanced settings saved.");
  const body = JSON.parse(String(vi.mocked(api).mock.calls[0]![1]?.body));
  expect(body.config).toEqual({
    defaultEpisodeStatus: "Wanted",
    airdateOffset: 2,
    showLists: ["Anime", "Favorites"],
    release: {
      blacklist: ["Bad", "Worse"],
      whitelist: [],
      requiredWordsExclude: true,
      ignoredWordsExclude: false,
    },
  });
});
it("keeps generated templates and saves edited custom templates after removal", async () => {
  const user = userEvent.setup();
  renderLibrary(
    <SearchTemplatesEditor
      show={{
        ...exampleShow,
        config: {
          searchTemplates: [
            {
              id: 1,
              title: "Generated",
              template: "%SN",
              season: -1,
              enabled: true,
              default: true,
              seasonSearch: false,
            },
          ],
        },
      }}
    />,
  );
  expect(screen.queryByRole("button", { name: "Remove template" })).not.toBeInTheDocument();
  await user.click(screen.getByLabelText("Enable advanced search templates"));
  await user.click(screen.getByRole("button", { name: "Add custom template" }));
  await user.click(screen.getByRole("button", { name: "Add custom template" }));
  await user.click(screen.getAllByRole("button", { name: "Remove template" })[1]!);
  const custom = within(screen.getByRole("group", { name: "Custom template 2" }));
  await user.clear(custom.getByLabelText("Search pattern"));
  await user.type(custom.getByLabelText("Search pattern"), "%SN.%0S");
  await user.click(custom.getByLabelText("Season-pack search"));
  await user.click(screen.getByRole("button", { name: "Save search templates" }));
  await screen.findByText("Search templates saved.");
  const body = JSON.parse(String(vi.mocked(api).mock.calls[0]![1]?.body));
  expect(body.config.templates).toBe(true);
  expect(body.config.searchTemplates).toHaveLength(2);
  expect(body.config.searchTemplates[1]).toMatchObject({
    template: "%SN.%0S",
    seasonSearch: true,
    default: false,
  });
});

it("keeps anime, sports and air-date formats mutually exclusive and applies configured anime lists", async () => {
  vi.mocked(api).mockImplementation(async (path) =>
    path === "config"
      ? {
          anime: { autoAnimeToList: true, showlistDefaultAnime: ["anime", "favorites", "anime"] },
          main: { showDefaults: { showLists: ["series"] } },
        }
      : path === "config/consts"
        ? { qualities: { values: [] } }
        : {},
  );
  const user = userEvent.setup();
  renderLibrary(<ShowEditForm show={exampleShow} />);
  await waitFor(() => expect(screen.getByLabelText("Anime")).toBeEnabled());
  await user.click(screen.getByLabelText("Anime"));
  await user.click(screen.getByRole("button", { name: "Save settings" }));
  await screen.findByText("Show settings saved.");
  expect(
    JSON.parse(
      String(
        vi.mocked(api).mock.calls.find(([, options]) => options?.method === "PATCH")![1]?.body,
      ),
    ).config,
  ).toMatchObject({
    anime: true,
    sports: false,
    airByDate: false,
    showLists: ["anime", "favorites"],
  });
  await user.click(screen.getByLabelText("Sports"));
  expect(screen.getByLabelText("Anime")).not.toBeChecked();
  await user.click(screen.getByLabelText("Air by date"));
  expect(screen.getByLabelText("Sports")).not.toBeChecked();
  await user.click(screen.getByLabelText("Anime"));
  expect(screen.getByLabelText("Air by date")).not.toBeChecked();
  await user.click(screen.getByLabelText("Anime"));
  await user.click(screen.getByRole("button", { name: "Save settings" }));
  await waitFor(() =>
    expect(
      vi.mocked(api).mock.calls.filter(([, options]) => options?.method === "PATCH"),
    ).toHaveLength(2),
  );
  const patches = vi.mocked(api).mock.calls.filter(([, options]) => options?.method === "PATCH");
  expect(JSON.parse(String(patches[1]![1]?.body)).config).toMatchObject({
    anime: false,
    sports: false,
    airByDate: false,
    showLists: ["series"],
  });
});
