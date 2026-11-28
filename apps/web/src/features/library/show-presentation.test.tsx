import { createElement, type AnchorHTMLAttributes } from "react";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api } from "../../lib/api";
import { ShowSummary } from "./ShowSummary";
import { ShowFlags } from "./ShowFlags";
import { ShowQuality } from "./ShowQuality";
import { ShowNetwork } from "./ShowNetwork";
import { ShowExternalLinks } from "./ShowExternalLinks";
import { ShowCard } from "./ShowCard";
import { LibraryShowLink } from "./LibraryShowLink";
import { LibraryResults } from "./LibraryResults";
import { LibraryPosterGrid } from "./LibraryPosterGrid";
import { BannerPlaceholder } from "./BannerPlaceholder";
import { GroupReorder } from "./GroupReorder";
import { exampleShow, renderLibrary } from "./library-test-utils";
vi.mock("../../lib/api", () => ({ api: vi.fn(), webRoot: "" }));
vi.mock("../../components/AppLink", () => ({
  AppLink: (props: AnchorHTMLAttributes<HTMLAnchorElement>) => createElement("a", props),
}));
afterEach(cleanup);
beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(api).mockImplementation(async (path) =>
    path === "config/consts" ? { qualities: { values: [{ value: 4, name: "HD TV" }] } } : {},
  );
});
it("expands long show plots and presents location failures and configured qualities", async () => {
  const plot = "The continuing adventure. ".repeat(20);
  const user = userEvent.setup();
  renderLibrary(
    <ShowSummary
      show={{
        ...exampleShow,
        plot,
        airs: "Friday",
        network: "BBC",
        status: "Continuing",
        runtime: 45,
        genres: ["Science Fiction"],
        config: {
          ...exampleShow.config,
          locationValid: false,
          release: { requiredWords: ["WEB"], blacklist: ["BadGroup"] },
        },
      }}
    />,
  );
  expect(screen.getByText("/tv/Example (Missing)")).toBeInTheDocument();
  expect(screen.getByText("Friday on BBC")).toBeInTheDocument();
  expect(await screen.findByText("HD TV")).toBeInTheDocument();
  expect(screen.queryByText(plot.trim())).not.toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "show more" }));
  expect(screen.getByText(plot.trim(), { exact: false })).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "show less" }));
  expect(screen.getByRole("button", { name: "show more" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Science Fiction" })).toHaveAttribute(
    "href",
    "https://trakt.tv/shows/popular/?genres=science-fiction",
  );
});
it("toggles only the selected flag and exposes failed updates", async () => {
  vi.mocked(api).mockRejectedValue(new Error("Update denied"));
  const user = userEvent.setup();
  renderLibrary(<ShowFlags show={exampleShow} />);
  expect(screen.queryByRole("button", { name: /Season Folders/ })).not.toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Paused: disabled" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Update denied");
  expect(api).toHaveBeenCalledWith("series/tvmaze83", {
    method: "PATCH",
    body: JSON.stringify({ config: { paused: true } }),
  });
});
it("restores preset quality, inherited search rules, scene names and disk usage in the summary", async () => {
  vi.mocked(api).mockImplementation(async (path) => {
    if (path === "config/consts")
      return { qualities: { values: [], presets: [{ value: 3, name: "SD", key: "sd" }] } };
    if (path === "config")
      return {
        search: { filters: { ignored: ["GLOBAL"], undesired: ["CAM"] } },
        subtitles: { enabled: false },
        main: { namingForceFolders: true },
      };
    return {};
  });
  renderLibrary(
    <ShowSummary
      show={{
        ...exampleShow,
        size: 0,
        language: "en",
        config: {
          ...exampleShow.config,
          seasonFolders: false,
          locationValid: true,
          aliases: [{ season: -1, title: "Scene Alias" }],
          airdateOffset: 12,
          qualities: { allowed: [1, 2], preferred: [] },
          release: { ignoredWords: ["LOCAL"], ignoredWordsExclude: true },
        },
      }}
    />,
  );
  expect(await screen.findByText("SD")).toHaveClass("summary-quality", "sd");
  expect(screen.queryByText("Allowed Qualities:")).not.toBeInTheDocument();
  const rule = await screen.findByRole("link", { name: "excluded from: GLOBAL" });
  expect(rule).toHaveAttribute("href", "/config/search/#searchfilters");
  expect(screen.getByRole("link", { name: "CAM" })).toBeInTheDocument();
  expect(screen.getByText("Scene Alias")).toBeInTheDocument();
  expect(screen.getByText("12 hours")).toBeInTheDocument();
  expect(screen.getByText("0.00 B")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Subtitles:/ })).not.toBeInTheDocument();
  expect(screen.getByRole("img", { name: "en" })).toHaveAttribute(
    "src",
    "/images/subtitles/flags/eng.png",
  );
  expect(screen.getByRole("img", { name: "yes" })).toBeInTheDocument();
});
it("shows quality names and retains unknown numeric qualities", async () => {
  renderLibrary(<ShowQuality values={[4, 999]} />);
  expect(await screen.findByText("HD TV, 999")).toBeInTheDocument();
});
it("normalizes network artwork names and falls back when the image fails", () => {
  renderLibrary(<ShowNetwork network="Česká TV" />);
  const image = screen.getByRole("img", { name: "Česká TV" });
  expect(image).toHaveAttribute("src", "/images/network/ceska-tv.png");
  expect(image).toHaveAttribute("width", "54");
  expect(image).toHaveAttribute("height", "27");
  fireEvent.error(image);
  expect(image).toHaveAttribute("src", "/images/network/nonetwork.png");
});
it("links primary and external metadata IDs and includes fanart and scene sources", () => {
  renderLibrary(
    <ShowExternalLinks
      show={{ ...exampleShow, externals: { tvdb: 123, imdb: "tt123" }, xemNumbering: [1] }}
    />,
  );
  expect(screen.getByRole("link", { name: "tvmaze" })).toHaveAttribute(
    "href",
    "https://www.tvmaze.com/shows/83",
  );
  expect(screen.getByRole("link", { name: "imdb" })).toHaveAttribute(
    "href",
    "https://www.imdb.com/title/tt123",
  );
  expect(screen.getByRole("link", { name: "fanart.tv" })).toHaveAttribute(
    "href",
    "https://fanart.tv/series/123",
  );
  expect(screen.getByRole("link", { name: "xem" })).toHaveAttribute(
    "href",
    "https://thexem.info/search?q=Example%20Show",
  );
});
it("renders accessible poster position, download totals and paused state", async () => {
  renderLibrary(
    <ShowCard
      show={{ ...exampleShow, config: { ...exampleShow.config, paused: true } }}
      stats={{
        epDownloaded: 4,
        epSnatched: 1,
        epTotal: 10,
        seriesSize: 0,
        indexerId: 3,
        seriesId: 83,
      }}
      index={3}
      total={1000}
    />,
  );
  expect(screen.getByRole("article")).toHaveAttribute("aria-posinset", "4");
  expect(screen.getByRole("article")).toHaveAttribute("aria-setsize", "1000");
  expect(screen.getByText("Paused")).toBeInTheDocument();
  expect(screen.getByText("4+1 / 10 ·")).toBeInTheDocument();
  expect(screen.getByRole("progressbar")).toHaveAttribute("value", "4");
  expect(await screen.findByText("HD TV")).toBeInTheDocument();
});
it("uses banner artwork while keeping the original show link and accessible title", () => {
  renderLibrary(<LibraryShowLink show={exampleShow} layout="banner" />);
  expect(screen.getByRole("link")).toHaveAttribute("href", "/home/displayShow?showslug=tvmaze83");
  expect(screen.getByText("Example Show")).toHaveClass("sr-only");
  expect(screen.getByRole("presentation")).toHaveAttribute("width", "350");
});
it("keeps a banner fallback identifiable without fetching fabricated artwork", () => {
  renderLibrary(<BannerPlaceholder title="Missing Banner Show" />);
  expect(screen.getByText("Missing Banner Show")).toBeInTheDocument();
  expect(screen.getByRole("presentation", { hidden: true })).toHaveAttribute(
    "src",
    "/images/banner.png",
  );
});
it("distinguishes loading, failed, empty-library and empty-filter results", () => {
  const props = {
    stats: {},
    shows: [],
    total: 0,
    failed: false,
    loading: true,
    layout: "poster",
    posterSize: 188,
  };
  const view = renderLibrary(<LibraryResults {...props} />);
  expect(screen.getByText("Loading shows…")).toBeInTheDocument();
  view.rerender(<LibraryResults {...props} loading={false} failed />);
  expect(screen.getByRole("alert")).toHaveTextContent("Could not load");
  view.rerender(<LibraryResults {...props} loading={false} />);
  expect(screen.getByRole("link", { name: "here" })).toHaveAttribute("href", "/addShows");
  view.rerender(<LibraryResults {...props} loading={false} total={2} />);
  expect(screen.getByText("No shows match your filter.")).toBeInTheDocument();
});
it("renders the complete small poster collection with stable ordering and configured poster size", async () => {
  const { container } = renderLibrary(
    <LibraryPosterGrid
      shows={[exampleShow, { ...exampleShow, id: { slug: "tvmaze84" }, title: "Second Show" }]}
      stats={{}}
      posterSize={250}
    />,
  );
  const grid = container.querySelector("[data-library-show-count]")!;
  expect(grid).toHaveAttribute("data-library-show-count", "2");
  expect(grid).toHaveStyle({ "--poster-size": "250px" });
  expect(
    screen
      .getAllByRole("article")
      .map((article) => within(article).getByRole("heading").textContent),
  ).toEqual(["Example Show", "Second Show"]);
  await waitFor(() => expect(api).toHaveBeenCalledWith("config/consts"));
});
it("supports keyboard reorder boundaries and drops without mutating the source array", async () => {
  const groups = ["Series", "Anime", "Other"];
  const reorder = vi.fn();
  const user = userEvent.setup();
  renderLibrary(<GroupReorder title="Series" groups={groups} onReorder={reorder} />);
  expect(screen.getByRole("button", { name: "Move Series up" })).toBeDisabled();
  await user.click(screen.getByRole("button", { name: "Move Series down" }));
  expect(reorder).toHaveBeenLastCalledWith(["Anime", "Series", "Other"]);
  fireEvent.drop(screen.getByRole("button", { name: "Drag Series to reorder" }), {
    dataTransfer: { getData: () => "Other" },
  });
  expect(reorder).toHaveBeenLastCalledWith(["Other", "Series", "Anime"]);
  expect(groups).toEqual(["Series", "Anime", "Other"]);
});
