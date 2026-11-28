import { afterEach, expect, it, vi } from "vitest";
import { webRequest } from "./api";
afterEach(() => vi.unstubAllGlobals());
it.each([404, 500])(
  "preserves an empty HTTP%s as an error rather than successful undefined data",
  async (status) => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(null, { status, headers: { "Content-Length": "0" } })),
    );
    await expect(webRequest("api/v2/series/tvmaze83")).rejects.toMatchObject({
      name: "ApiError",
      status,
    });
  },
);
