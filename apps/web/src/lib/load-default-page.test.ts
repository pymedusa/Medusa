import { QueryClient } from "@tanstack/react-query";
import { beforeEach, expect, it, vi } from "vitest";
import { api, ApiError } from "./api";
import { loadDefaultPage } from "./load-default-page";
vi.mock("./api", async (original) => ({
  ...(await original<typeof import("./api")>()),
  api: vi.fn(),
}));
beforeEach(() => vi.resetAllMocks());
const client = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });
it.each(["home", "schedule", "history", "news", "IRC"])(
  "opens configured %s only at the root",
  async (defaultPage) => {
    vi.mocked(api).mockResolvedValue({ defaultPage });
    await expect(loadDefaultPage("/", client())).rejects.toMatchObject({
      options: { to: `/${defaultPage}`, replace: true },
    });
    await loadDefaultPage("/home", client());
    expect(api).toHaveBeenCalledExactlyOnceWith("config/main");
  },
);
it("preserves configuration errors rather than disguising them as a missing page", async () => {
  const error = new ApiError("Configuration unavailable", 500);
  vi.mocked(api).mockRejectedValue(error);
  await expect(loadDefaultPage("/", client())).rejects.toBe(error);
});
