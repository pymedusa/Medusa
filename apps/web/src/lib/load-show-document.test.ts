import { QueryClient } from "@tanstack/react-query";
import { beforeEach, expect, it, vi } from "vitest";
import { api, ApiError } from "./api";
import { loadShowDocument } from "./load-show-document";
import { queryKeys } from "./query-keys";
vi.mock("./api", async (original) => ({
  ...(await original<typeof import("./api")>()),
  api: vi.fn(),
}));
beforeEach(() => vi.resetAllMocks());
function client() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}
it.each([
  "",
  "?showslug=",
  "?showslug=undefined",
  "?showslug=tvmaze0",
  "?showslug=tvmaze83suffix",
  "?showslug=unknown83",
  "?showslug=tvmaze83&showslug=tvmaze84",
])(
  "rejects malformed show references without requesting the series collection: %s",
  async (searchStr) => {
    await expect(
      loadShowDocument({ pathname: "/home/displayShow", searchStr }, client()),
    ).rejects.toMatchObject({ isNotFound: true });
    expect(api).not.toHaveBeenCalled();
  },
);
it("shares successful show data with the page and handles configured web prefixes", async () => {
  const cache = client();
  const show = { id: { slug: "tvmaze83" }, title: "Known show", config: {} };
  vi.mocked(api).mockResolvedValue(show);
  const location = { pathname: "/medusa/home/editShow/", searchStr: "?showslug=tvmaze83" };
  await loadShowDocument(location, cache);
  await loadShowDocument(location, cache);
  expect(api).toHaveBeenCalledExactlyOnceWith("series/tvmaze83?detailed=true");
  expect(cache.getQueryData(queryKeys.show({ slug: "tvmaze83" }))).toEqual(show);
});
it("converts only a resource 404 into router not-found", async () => {
  const location = { pathname: "/home/testRename", searchStr: "?showslug=tvmaze83" };
  vi.mocked(api).mockRejectedValue(new ApiError("Series not found", 404));
  await expect(loadShowDocument(location, client())).rejects.toMatchObject({ isNotFound: true });
  const error = new ApiError("Database unavailable", 500);
  vi.mocked(api).mockRejectedValue(error);
  await expect(loadShowDocument(location, client())).rejects.toBe(error);
});
