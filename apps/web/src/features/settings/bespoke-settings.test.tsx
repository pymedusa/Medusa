import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
import { api } from "../../lib/api";
import { ConfigurationForm } from "./ConfigurationForm";
import { BackupRestore } from "./BackupRestore";
import { ProviderPriorities } from "./ProviderPriorities";
import { ProviderEditor } from "./ProviderEditor";
import { AddProvider } from "./AddProvider";
import { ServiceOrder } from "./ServiceOrder";
import { fields } from "./configuration";

vi.mock("../../lib/api", () => ({ api: vi.fn(), webRequest: vi.fn() }));
afterEach(cleanup);
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api).mockResolvedValue({ result: "Fixture operation completed" });
});
function mount(element: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(<QueryClientProvider client={client}>{element}</QueryClientProvider>);
  return client;
}
async function expectPayload(path: string, body: unknown, method = "PATCH") {
  await waitFor(() => expect(api).toHaveBeenCalledWith(path, expect.objectContaining({ method })));
  const options = vi
    .mocked(api)
    .mock.calls.find(
      ([calledPath, options]) => calledPath === path && options?.method === method,
    )?.[1];
  expect(JSON.parse(String(options?.body))).toEqual(body);
}

it("removing the earlier root retains the selected default directory and numeric default index", async () => {
  const root = fields.find((field) => field.path === "rootDirs")!;
  mount(<ConfigurationForm specs={[root]} data={{ rootDirs: [1, "/tv/first", "/tv/default"] }} />);
  fireEvent.click(screen.getAllByRole("button", { name: "Delete" })[0]!);
  expect(screen.getByRole("radio", { name: "/tv/default" })).toBeChecked();
  fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));
  await expectPayload("config/main", { rootDirs: [0, "/tv/default"] });
});

it("custom log overrides preserve every identifier and serialize the API's row-array format", async () => {
  const logs = fields.find((field) => field.path === "logs.custom")!;
  mount(
    <ConfigurationForm
      specs={[logs]}
      data={{ logs: { custom: { "provider.example": 20, "subliminal.example": 30 } } }}
    />,
  );
  fireEvent.change(screen.getByLabelText("provider.example"), { target: { value: "10" } });
  fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));
  await expectPayload("config/main", {
    logs: {
      custom: [
        { identifier: "provider.example", level: 10 },
        { identifier: "subliminal.example", level: 30 },
      ],
    },
  });
});

it("custom quality bitmasks keep allowed and preferred qualities independent", async () => {
  vi.mocked(api).mockImplementation(async (path) =>
    path === "config/consts"
      ? {
          qualities: {
            values: [
              { value: 1, name: "SD" },
              { value: 4, name: "HD" },
            ],
            presets: [],
          },
        }
      : {},
  );
  const quality = {
    path: "showDefaults.quality",
    section: "general",
    type: "integer",
    label: "Default quality",
    hint: "",
    group: "Show defaults",
  };
  mount(<ConfigurationForm specs={[quality]} data={{ showDefaults: { quality: 1 } }} />);
  await screen.findAllByRole("checkbox", { name: "SD", hidden: true });
  fireEvent.click(screen.getByText("Custom quality"));
  fireEvent.click(
    within(screen.getByRole("group", { name: "Preferred" })).getByRole("checkbox", { name: "HD" }),
  );
  fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));
  await expectPayload("config/main", { showDefaults: { quality: 1 + 4 * 65536 } });
});

it("subtitle priority and enablement preserve provider metadata", async () => {
  const first = { name: "First", id: "first", enabled: true, languages: ["en"] };
  const second = { name: "Second", id: "second", enabled: false, languages: ["nl"] };
  mount(<ServiceOrder services={[first, second]} />);
  fireEvent.click(screen.getByRole("checkbox", { name: "Second" }));
  fireEvent.click(screen.getByRole("button", { name: "Move Second earlier" }));
  fireEvent.click(screen.getByRole("button", { name: "Save provider order" }));
  await expectPayload("config/main", {
    subtitles: { services: [{ ...second, enabled: true }, first] },
  });
});

it("provider priorities save order and enablement together while retaining credentials", async () => {
  const first = { id: "first", name: "First", config: { enabled: true, apikey: "untouched" } };
  const second = { id: "second", name: "Second", config: { enabled: false, apikey: "kept" } };
  mount(<ProviderPriorities providers={[first, second]} />);
  fireEvent.click(screen.getByRole("checkbox", { name: "Second" }));
  fireEvent.click(screen.getByRole("button", { name: "Move Second earlier" }));
  fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));
  await expectPayload(
    "providers",
    { providers: [{ ...second, config: { ...second.config, enabled: true } }, first] },
    "POST",
  );
});

it("provider editor preserves the full provider contract when editing a nested search field", async () => {
  mount(
    <ProviderEditor
      provider={{
        id: "fixture",
        name: "Fixture",
        config: {
          apikey: "unchanged",
          search: { daily: { enabled: true }, backlog: { enabled: false } },
          readOnlyInfo: "not writable",
        },
      }}
    />,
  );
  fireEvent.click(screen.getAllByRole("checkbox")[1]!);
  fireEvent.click(screen.getAllByRole("button", { name: "Save Changes" })[0]!);
  await expectPayload("providers/fixture", {
    apikey: "unchanged",
    search: { daily: { enabled: true }, backlog: { enabled: true } },
    readOnlyInfo: "not writable",
  });
});

it.each(["newznab", "torznab", "torrentrss"])(
  "adding %s uses its native provider endpoint without contacting it",
  async (kind) => {
    mount(<AddProvider kind={kind} />);
    fireEvent.change(screen.getByLabelText("Provider name"), {
      target: { value: "Fixture provider" },
    });
    fireEvent.change(screen.getByLabelText("Provider URL"), {
      target: { value: "https://fixture.invalid/" },
    });
    fireEvent.change(screen.getByLabelText("API key (Newznab / Torznab)"), {
      target: { value: "fixture-key" },
    });
    fireEvent.change(screen.getByLabelText("Cookies (RSS)"), { target: { value: "auth=fixture" } });
    fireEvent.click(screen.getByRole("button", { name: "Add provider" }));
    await expectPayload(
      `providers/${kind}`,
      {
        name: "Fixture provider",
        url: "https://fixture.invalid/",
        apikey: "fixture-key",
        cookies: { values: "auth=fixture" },
        titleTag: "title",
      },
      "POST",
    );
  },
);

it.each(["backup", "restore"])(
  "%s submits only the matching operation and server path",
  async (mode) => {
    mount(<BackupRestore mode={mode} />);
    const restoring = mode === "restore";
    const path = restoring ? "/backups/medusa.zip" : "/backups";
    fireEvent.change(screen.getByLabelText(restoring ? "Backup file" : "Backup directory"), {
      target: { value: path },
    });
    expect(api).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: restoring ? "Restore" : "Backup" }));
    await expectPayload(
      "system/operation",
      restoring
        ? { type: "RESTOREFROMZIP", backupFile: path }
        : { type: "BACKUPTOZIP", backupDir: path },
      "POST",
    );
    expect(await screen.findByText("Fixture operation completed")).toBeInTheDocument();
  },
);
