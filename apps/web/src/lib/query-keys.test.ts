import { QueryClient } from "@tanstack/react-query";
import { describe, expect, it } from "vitest";
import { queryKeys } from "./query-keys";

describe("named query cache dimensions", () => {
  it("keeps history pages, modes and layouts isolated while ignoring object property order", () => {
    const client = new QueryClient();
    const first = queryKeys.history({ page: 1, downloads: false, layout: "detailed" });
    const second = queryKeys.history({ page: 2, downloads: false, layout: "detailed" });
    const downloads = queryKeys.history({ page: 1, downloads: true, layout: "detailed" });
    const compact = queryKeys.history({ page: 1, downloads: false, layout: "compact" });
    client.setQueryData(first, ["first page"]);
    client.setQueryData(second, ["second page"]);
    client.setQueryData(downloads, ["downloads only"]);
    client.setQueryData(compact, ["grouped history"]);

    expect(
      client.getQueryData(queryKeys.history({ layout: "detailed", downloads: false, page: 1 })),
    ).toEqual(["first page"]);
    expect(client.getQueryData(second)).toEqual(["second page"]);
    expect(client.getQueryData(downloads)).toEqual(["downloads only"]);
    expect(client.getQueryData(compact)).toEqual(["grouped history"]);
    expect(client.getQueryCache().getAll()).toHaveLength(4);
    expect(first).toEqual(["history", { page: 1, downloads: false, layout: "detailed" }]);
    const filtered = queryKeys.history({
      page: 1,
      downloads: false,
      layout: "detailed",
      sorting: [{ id: "actionDate", desc: true }],
      filters: { series: "Example" },
    });
    client.setQueryData(filtered, ["filtered history"]);
    expect(filtered).toHaveLength(2);
    expect(filtered[1]).toMatchObject({
      sorting: [{ id: "actionDate", desc: true }],
      filters: { series: "Example" },
    });
    expect(client.getQueryData(first)).toEqual(["first page"]);
    client.clear();
  });

  it("invalidates all release selections for one show without touching another show", async () => {
    const client = new QueryClient();
    const season = queryKeys.releaseResults({ slug: "tvdb123", selection: "s01" });
    const episode = queryKeys.releaseResults({ slug: "tvdb123", selection: "s01e02" });
    const other = queryKeys.releaseResults({ slug: "tvdb456", selection: "s01e02" });
    for (const key of [season, episode, other]) client.setQueryData(key, ["cached release"]);

    await client.invalidateQueries({
      queryKey: queryKeys.releaseResults({ slug: "tvdb123" }),
      refetchType: "none",
    });

    expect(client.getQueryState(season)?.isInvalidated).toBe(true);
    expect(client.getQueryState(episode)?.isInvalidated).toBe(true);
    expect(client.getQueryState(other)?.isInvalidated).toBe(false);
    client.clear();
  });

  it("preserves resource-prefix invalidation across every parameter variant", async () => {
    const client = new QueryClient();
    const history = queryKeys.history({ page: 1, downloads: false, layout: "compact" });
    const downloads = queryKeys.history({ page: 3, downloads: true, layout: "detailed" });
    const showHistory = queryKeys.showHistory({ slug: "tvdb123", season: 1, episode: 2 });
    for (const key of [history, downloads, showHistory]) client.setQueryData(key, []);

    await client.invalidateQueries({ queryKey: ["history"], refetchType: "none" });

    expect(client.getQueryState(history)?.isInvalidated).toBe(true);
    expect(client.getQueryState(downloads)?.isInvalidated).toBe(true);
    expect(client.getQueryState(showHistory)?.isInvalidated).toBe(false);
    client.clear();
  });

  it("keeps folder and subtitle selections scoped to their named parameters", () => {
    const client = new QueryClient();
    client.setQueryData(queryKeys.serverPaths({ path: "/tv", includeFiles: false }), ["folders"]);
    client.setQueryData(queryKeys.serverPaths({ path: "/tv", includeFiles: true }), [
      "folders",
      "files",
    ]);
    client.setQueryData(queryKeys.subtitleSearch({ slug: "tvdb123", episodeSlug: "s01e01" }), [
      "first episode subtitles",
    ]);
    client.setQueryData(queryKeys.subtitleSearch({ slug: "tvdb123", episodeSlug: "s01e02" }), [
      "second episode subtitles",
    ]);

    expect(
      client.getQueryData(queryKeys.serverPaths({ path: "/tv", includeFiles: false })),
    ).toEqual(["folders"]);
    expect(
      client.getQueryData(queryKeys.subtitleSearch({ slug: "tvdb123", episodeSlug: "s01e02" })),
    ).toEqual(["second episode subtitles"]);
    expect(
      client.getQueryData(queryKeys.subtitleSearch({ slug: "tvdb456", episodeSlug: "s01e02" })),
    ).toBeUndefined();
    client.clear();
  });
});
