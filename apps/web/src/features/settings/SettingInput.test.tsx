import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createElement, type ReactNode } from "react";
import { api } from "../../lib/api";
import { SettingInput } from "./SettingInput";
import { ConfigurationForm } from "./ConfigurationForm";
import type { FieldSpec } from "./configuration";

vi.mock("../../lib/api", () => ({ api: vi.fn() }));
vi.mock("../../components/ServerPathInput", () => ({
  ServerPathInput: ({
    label,
    includeFiles,
    value,
  }: {
    label: string;
    includeFiles: boolean;
    value: string;
  }) =>
    createElement("input", {
      "aria-label": label,
      "data-include-files": String(includeFiles),
      value,
      readOnly: true,
    }),
}));
afterEach(cleanup);
beforeEach(() => vi.resetAllMocks());
const config = {
  main: { skipRemovedFiles: false },
  consts: {
    statuses: [
      { key: "skipped", value: 5, name: "Skipped" },
      { key: "ignored", value: 7, name: "Ignored" },
      { key: "archived", value: 6, name: "Archived" },
    ],
  },
  indexers: {
    indexers: { tvdb: { id: 1, name: "TVDBv2" }, tvmaze: { id: 3, name: "TVmaze" } },
    main: { validLanguages: ["en", "de"] },
  },
  clients: { torrents: { method: "transmission" } },
};
function field(path: string, type = "string"): FieldSpec {
  return { path, type, section: "general", label: path, hint: "", group: "Options" };
}
function mount(component: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["configuration"], config);
  return render(<QueryClientProvider client={client}>{component}</QueryClientProvider>);
}
it("keeps an unknown persisted dropdown value without changing it on mount", async () => {
  const change = vi.fn();
  const user = userEvent.setup();
  mount(
    <SettingInput
      id="indexer"
      spec={field("indexerDefault", "integer")}
      value="999"
      onChange={change}
      onBlur={vi.fn()}
    />,
  );
  expect(screen.getByRole("combobox")).toHaveValue("999");
  expect(screen.getByRole("option", { name: "999" })).toBeInTheDocument();
  expect(change).not.toHaveBeenCalled();
  await user.selectOptions(screen.getByRole("combobox"), "3");
  expect(change).toHaveBeenCalledWith("3");
  expect(api).not.toHaveBeenCalled();
});
it("updates deleted-status options immediately when an unsaved dependency changes", async () => {
  const user = userEvent.setup();
  mount(
    <ConfigurationForm
      specs={[field("skipRemovedFiles", "boolean"), field("epDefaultDeletedStatus", "integer")]}
      data={{ skipRemovedFiles: false, epDefaultDeletedStatus: 5 }}
    />,
  );
  const select = screen.getByLabelText("epDefaultDeletedStatus");
  expect(within(select).getByRole("option", { name: "Archived" })).toBeInTheDocument();
  await user.click(screen.getByLabelText("skipRemovedFiles"));
  expect(within(select).queryByRole("option", { name: "Archived" })).not.toBeInTheDocument();
  expect(select).toHaveValue("5");
  expect(api).not.toHaveBeenCalled();
});
it("updates seed actions from the selected torrent client before saving", async () => {
  const user = userEvent.setup();
  mount(
    <ConfigurationForm
      specs={[
        field("clients.torrents.method"),
        field("postProcessing.downloadHandler.torrentSeedAction"),
      ]}
      data={{
        clients: { torrents: { method: "transmission" } },
        postProcessing: { downloadHandler: { torrentSeedAction: "" } },
      }}
    />,
  );
  const actions = screen.getByLabelText("postProcessing.downloadHandler.torrentSeedAction");
  expect(
    within(actions).getByRole("option", { name: "Remove torrent with data" }),
  ).toBeInTheDocument();
  await user.selectOptions(screen.getByLabelText("clients.torrents.method"), "rtorrent");
  expect(
    within(actions).queryByRole("option", { name: "Remove torrent with data" }),
  ).not.toBeInTheDocument();
  expect(actions).toHaveValue("");
  expect(api).not.toHaveBeenCalled();
});
it.each(["webInterface.httpsCert", "webInterface.httpsKey", "sslCaBundle", "git.path"])(
  "allows selecting files for %s",
  (path) => {
    mount(
      <SettingInput
        id="path"
        spec={field(path)}
        value="/example/file"
        onChange={vi.fn()}
        onBlur={vi.fn()}
      />,
    );
    expect(screen.getByLabelText(path)).toHaveAttribute("data-include-files", "true");
  },
);
it.each(["postProcessing.showDownloadDir", "postProcessing.ffmpeg.path"])(
  "retains directory-only browsing for %s",
  (path) => {
    mount(
      <SettingInput
        id="path"
        spec={field(path)}
        value="/downloads"
        onChange={vi.fn()}
        onBlur={vi.fn()}
      />,
    );
    expect(screen.getByLabelText(path)).toHaveAttribute("data-include-files", "false");
  },
);
it("uses the custom log controls instead of exposing a JSON textbox", () => {
  mount(
    <SettingInput
      id="logs"
      spec={field("logs.custom", "object")}
      value={JSON.stringify({ SEARCH: 20 })}
      onChange={vi.fn()}
      onBlur={vi.fn()}
    />,
  );
  expect(screen.getByRole("group", { name: "Custom log levels" })).toBeInTheDocument();
  expect(screen.getByLabelText("SEARCH")).toHaveValue("20");
  expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
});

it("submits selected numeric priorities as numbers without changing other settings", async () => {
  const user = userEvent.setup();
  const save = vi.fn().mockResolvedValue({});
  mount(
    <ConfigurationForm
      specs={[field("clients.nzb.nzbget.priority", "integer"), field("logs.privacyLevel")]}
      data={{ clients: { nzb: { nzbget: { priority: 0 } } }, logs: { privacyLevel: "normal" } }}
      onSave={save}
    />,
  );
  await user.selectOptions(screen.getByLabelText("clients.nzb.nzbget.priority"), "-100");
  await user.click(screen.getByRole("button", { name: "Save Changes" }));
  await screen.findByText("Settings saved.");
  expect(save).toHaveBeenCalledExactlyOnceWith({
    clients: { nzb: { nzbget: { priority: -100 } } },
  });
  expect(api).not.toHaveBeenCalled();
});
