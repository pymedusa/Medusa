import { describe, it, expect } from "vitest";
import { pageInfo } from "./page-info";
describe("original Medusa URLs", () => {
  it.each([
    ["/home/", "", "library", ""],
    ["/vue", "", "library", ""],
    ["/vue/home/displayShow", "?showslug=tvdb123", "show", "tvdb123"],
    ["/home/displayShow", "?showslug=tvdb123", "show", "tvdb123"],
    ["/home/editShow", "?showslug=tvdb123", "show", "tvdb123"],
    ["/home/snatchSelection", "?showslug=tvdb123&season=1&episode=2", "search", "tvdb123"],
    ["/home/testRename", "?showslug=tvdb123", "rename", "tvdb123"],
    ["/config/postProcessing/", "", "settings", ""],
    ["/manage/changeIndexer/", "", "management", ""],
    ["/addShows/newShow", "?showName=Example", "add", ""],
  ])("%s remains available", (path, query, feature, slug) => {
    expect(pageInfo(path, query)).toMatchObject({ feature, slug });
  });
  it.each([
    "/library",
    "/shows/tvdb123",
    "/add-shows",
    "/recommended",
    "/logs",
    "/status",
    "/system/restart",
  ])("does not invent %s", (path) => {
    expect(pageInfo(path, "").feature).toBe("notFound");
  });
});
