import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ConfigurationForm } from "./ConfigurationForm";
import { fields, getPath, type ConfigObject } from "./configuration";
import { isSettingVisible } from "./setting-visibility";
afterEach(cleanup);
function mount(paths: string[], data: ConfigObject) {
  const save = vi.fn(async () => ({}));
  const client = new QueryClient();
  const specs = paths.map((path) => fields.find((field) => field.path === path)!);
  render(
    <QueryClientProvider client={client}>
      <ConfigurationForm specs={specs} data={data} onSave={save} />
    </QueryClientProvider>,
  );
  return save;
}
it("client selection reveals only supported controls and retains drafts across switches", async () => {
  const save = mount(
    [
      "clients.torrents.enabled",
      "clients.torrents.method",
      "clients.torrents.dir",
      "clients.torrents.host",
      "clients.torrents.seedTime",
      "clients.torrents.verifySSL",
    ],
    {
      clients: {
        torrents: {
          enabled: true,
          method: "blackhole",
          dir: "/drop",
          host: "http://saved",
          seedTime: 0,
          verifySSL: true,
        },
      },
    },
  );
  const host = screen.getByDisplayValue("http://saved");
  expect(host).not.toBeVisible();
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "transmission" } });
  expect(host).toBeVisible();
  expect(screen.getByLabelText("Stop seeding when inactive for")).toBeVisible();
  expect(screen.getByLabelText("Verify certificate")).not.toBeVisible();
  fireEvent.change(host, { target: { value: "http://draft" } });
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "blackhole" } });
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "transmission" } });
  expect(host).toHaveValue("http://draft");
  fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));
  await waitFor(() =>
    expect(save).toHaveBeenCalledWith({
      clients: { torrents: { method: "transmission", host: "http://draft" } },
    }),
  );
});
it.each([
  ["anime.anidb.password", "anime.anidb.enabled"],
  ["subtitles.languages", "subtitles.enabled"],
  ["layout.fanartBackgroundOpacity", "layout.fanartBackground"],
  ["logs.dbDebug", "developer"],
  ["notifiers.kodi.password", "notifiers.kodi.enabled"],
])("%s follows its prerequisite without erasing saved values", (path, prerequisite) => {
  const spec = fields.find((field) => field.path === path)!;
  expect(isSettingVisible(spec, (key) => (key === prerequisite ? false : "saved"))).toBe(false);
  expect(isSettingVisible(spec, (key) => (key === prerequisite ? true : "saved"))).toBe(true);
});
it("rTorrent SCGI hides credentials and HTTP auth while HTTPS exposes them", () => {
  const config = {
    clients: { torrents: { enabled: true, method: "rtorrent", host: "scgi://localhost:5000" } },
  };
  for (const key of ["username", "password", "authType"]) {
    const spec = fields.find((field) => field.path === `clients.torrents.${key}`)!;
    expect(isSettingVisible(spec, (path) => getPath(config, path))).toBe(false);
    config.clients.torrents.host = "https://localhost/rutorrent";
    expect(isSettingVisible(spec, (path) => getPath(config, path))).toBe(true);
    config.clients.torrents.host = "scgi://localhost:5000";
  }
});
it("dependent controls follow unsaved toggles and keep their draft when hidden", () => {
  mount(["layout.fanartBackground", "layout.fanartBackgroundOpacity"], {
    layout: { fanartBackground: false, fanartBackgroundOpacity: 0.5 },
  });
  const opacity = screen.getByLabelText("Fanart transparency");
  expect(opacity).not.toBeVisible();
  fireEvent.click(screen.getByRole("checkbox"));
  expect(opacity).toBeVisible();
  fireEvent.change(opacity, { target: { value: "0.7" } });
  fireEvent.click(screen.getByRole("checkbox"));
  expect(opacity).not.toBeVisible();
  fireEvent.click(screen.getByRole("checkbox"));
  expect(opacity).toHaveValue(0.7);
});
