import { afterEach, expect, it, vi } from "vitest";
import { apiPage, clearSession, webRequest } from "./api";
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

it("retains the API total for remote pagination and propagates failures", async () => {
  clearSession();
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(new Response('"fixture.signed.token"'))
    .mockResolvedValueOnce(new Response('[{"id":1}]', { headers: { "X-Pagination-Count": "341" } }))
    .mockResolvedValueOnce(new Response('{"error":"History unavailable"}', { status: 500 }));
  vi.stubGlobal("fetch", fetch);
  await expect(apiPage("history?page=1")).resolves.toEqual({ data: [{ id: 1 }], total: 341 });
  expect(fetch.mock.calls[1]![1].headers.Authorization).toBe("Bearer fixture.signed.token");
  await expect(apiPage("history?page=2")).rejects.toMatchObject({
    status: 500,
    message: "History unavailable",
  });
  clearSession();
});
