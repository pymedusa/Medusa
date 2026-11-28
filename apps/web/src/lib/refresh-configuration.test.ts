import { QueryClient } from "@tanstack/react-query";
import { expect, it } from "vitest";
import { refreshConfiguration } from "./refresh-configuration";

it("refreshes all settings consumers without refetching unrelated library data", async () => {
  const client = new QueryClient();
  for (const key of [
    "configuration",
    "library-layout",
    "layout-settings",
    "root-dirs",
    "subtitle-settings",
    "shows",
    "episodes",
  ])
    client.setQueryData([key], {});
  await refreshConfiguration(client, { layout: { fuzzyDating: true } });
  for (const key of [
    "configuration",
    "library-layout",
    "layout-settings",
    "root-dirs",
    "subtitle-settings",
  ])
    expect(client.getQueryState([key])?.isInvalidated).toBe(true);
  expect(client.getQueryState(["shows"])?.isInvalidated).toBe(false);
  expect(client.getQueryState(["episodes"])?.isInvalidated).toBe(false);
  await refreshConfiguration(client, { layout: { timezoneDisplay: "network" } });
  expect(client.getQueryState(["shows"])?.isInvalidated).toBe(true);
  expect(client.getQueryState(["episodes"])?.isInvalidated).toBe(true);
  client.clear();
});
