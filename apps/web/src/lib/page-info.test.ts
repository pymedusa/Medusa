import { describe, it, expect } from "vitest";
import { pageInfo } from "./page-info";
describe("original Medusa URLs", () => {
  it.each([
    ["/home/", "", "library", ""],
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
    "/vue",
    "/vue/home/displayShow",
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
  it.each(["displayShow", "editShow", "snatchSelection", "testRename"])(
    "rejects an invalid show reference for %s",
    (page) => {
      for (const query of [
        "",
        "?showslug=",
        "?showslug=wrong",
        "?showslug=tvdb1/extra",
        "?showslug=tvdb1&showslug=tvdb2",
      ]) {
        expect(pageInfo(`/home/${page}`, query).feature).toBe("notFound");
      }
    },
  );
});
