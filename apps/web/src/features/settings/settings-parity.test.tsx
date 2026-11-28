import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fields, initialValues, changedPatch } from "./configuration";
import { ConfigurationForm } from "./ConfigurationForm";
afterEach(cleanup);
it("keeps internal runtime state out of configuration screens", () => {
  const paths = fields.map((field) => field.path);
  for (const path of [
    "developer",
    "git.org",
    "git.url",
    "namingForceFolders",
    "layout.selectedRootIndex",
    "layout.posterSortby",
    "layout.historyLimit",
    "layout.backlogOverview.period",
    "search.general.minDailySearchFrequency",
    "postProcessing.downloadHandler.minFrequency",
  ])
    expect(paths).not.toContain(path);
  expect(fields.some((field) => field.label.includes("clientsConfig"))).toBe(false);
});
it("distinguishes destructive trash settings and explains seconds versus hours", () => {
  const paths = ["trashRemoveShow", "trashRotateLogs", "indexerTimeout", "plexFallBack.timeout"];
  const specs = fields.filter((field) => paths.includes(field.path));
  const client = new QueryClient();
  render(
    <QueryClientProvider client={client}>
      <ConfigurationForm specs={specs} data={{}} onSave={vi.fn()} />
    </QueryClientProvider>,
  );
  expect(screen.getByLabelText("Send show removals to trash")).toHaveAccessibleDescription(
    /removing a show and its files/,
  );
  expect(screen.getByLabelText("Send rotated logs to trash")).toHaveAccessibleDescription(
    /oldest log files/,
  );
  expect(screen.getByLabelText("Timeout show indexer at")).toHaveAccessibleDescription(/Seconds/);
  expect(screen.getByLabelText("Plex fallback duration")).toHaveAccessibleDescription(/Hours/);
});
it("shows the selected torrent client's label and units immediately", () => {
  const specs = fields.filter((field) =>
    ["clients.torrents.method", "clients.torrents.host", "clients.torrents.seedTime"].includes(
      field.path,
    ),
  );
  const client = new QueryClient();
  render(
    <QueryClientProvider client={client}>
      <ConfigurationForm
        specs={specs}
        data={{
          clients: {
            torrents: {
              enabled: true,
              method: "transmission",
              host: "http://fixture",
              seedTime: 0,
            },
          },
        }}
      />
    </QueryClientProvider>,
  );
  expect(screen.getByLabelText("Transmission host:port")).toHaveAccessibleDescription(
    /localhost:9091/,
  );
  expect(screen.getByLabelText("Stop seeding when inactive for")).toHaveAccessibleDescription(
    /Hours/,
  );
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "utorrent" } });
  expect(screen.getByLabelText("uTorrent host:port")).toHaveAccessibleDescription(/localhost:8000/);
  expect(screen.getByLabelText("Minimum seeding time is")).toBeVisible();
});
it("keeps the existing API key read-only outside the explicit key-generation flow", () => {
  const spec = fields.find((field) => field.path === "webInterface.apiKey")!;
  expect(spec.readOnly).toBe(true);
  const data = { webInterface: { apiKey: "fixture" } };
  expect(
    changedPatch(
      [spec],
      { fields: { webInterface__apiKey: "other" } },
      initialValues([spec], data),
      data,
    ),
  ).toEqual({});
});
