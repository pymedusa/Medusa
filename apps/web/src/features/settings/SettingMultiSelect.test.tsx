import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { SettingMultiSelect } from "./SettingMultiSelect";
import { ConfigurationForm } from "./ConfigurationForm";
import { fields, setPath } from "./configuration";
vi.mock("../../lib/api", () => ({ api: vi.fn() }));
afterEach(cleanup);
beforeEach(() => vi.resetAllMocks());
const configuration = {
  subtitles: {
    codeFilter: [
      { id: "eng", name: "English" },
      { id: "nld", name: "Dutch" },
    ],
  },
  main: { recommended: { trakt: { availableLists: ["popular", "trending"] } } },
  layout: { show: { showListOrder: ["Anime", "Family"] } },
};
it.each([
  ["subtitles.languages", "eng", "Dutch", "nld"],
  ["recommended.trakt.selectedLists", "popular", "trending", "trending"],
  ["anime.showlistDefaultAnime", "Anime", "Family", "Family"],
])("saves only selected server-provided values for %s", async (path, original, label, added) => {
  const spec = fields.find((field) => field.path === path)!;
  const client = new QueryClient();
  client.setQueryData(["configuration"], configuration);
  const data = {
    subtitles: { enabled: true },
    recommended: { cache: { shows: true, trakt: true } },
    anime: { autoAnimeToList: true },
  };
  setPath(data, path!, [original]);
  const save = vi.fn(async () => ({}));
  render(
    <QueryClientProvider client={client}>
      <ConfigurationForm specs={[spec]} data={data} onSave={save} />
    </QueryClientProvider>,
  );
  expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  await userEvent.selectOptions(
    screen.getByRole("listbox"),
    screen.getByRole("option", { name: label }),
  );
  fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));
  const patch = {};
  setPath(patch, path!, [original, added]);
  await waitFor(() => expect(save).toHaveBeenCalledWith(patch));
});
it("preserves an existing unavailable value without offering arbitrary new entries", () => {
  const client = new QueryClient();
  client.setQueryData(["configuration"], configuration);
  const change = vi.fn();
  const spec = fields.find((field) => field.path === "subtitles.languages")!;
  render(
    <QueryClientProvider client={client}>
      <SettingMultiSelect
        id="languages"
        spec={spec}
        value="old-code"
        onChange={change}
        onBlur={vi.fn()}
      />
    </QueryClientProvider>,
  );
  expect(screen.getByRole("listbox")).toHaveValue(["old-code"]);
  expect(screen.getByRole("option", { name: "old-code (currently saved)" })).toBeInTheDocument();
  expect(change).not.toHaveBeenCalled();
});
