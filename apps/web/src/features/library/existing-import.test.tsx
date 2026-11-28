import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api } from "../../lib/api";
import { ExistingImport } from "./ExistingImport";
import { renderLibrary } from "./library-test-utils";
import type { ExistingDirectory } from "./library-data";
vi.mock("../../lib/api", () => ({ api: vi.fn() }));
const folders: ExistingDirectory[] = [
  {
    path: "/tv/Known",
    alreadyAdded: false,
    metadata: { indexer: 3, seriesId: 83, seriesName: "Known" },
  },
  {
    path: "/tv/Other",
    alreadyAdded: false,
    metadata: { indexer: 1, seriesId: 84, seriesName: "Other" },
  },
  {
    path: "/tv/Unknown",
    alreadyAdded: false,
    metadata: { indexer: null, seriesId: null, seriesName: null },
  },
  {
    path: "/tv/Added",
    alreadyAdded: true,
    metadata: { indexer: 3, seriesId: 85, seriesName: "Added" },
  },
];
beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(api).mockImplementation(async (path) =>
    path === "config/main"
      ? {
          rootDirs: [0, "/tv", "/archive"],
          showDefaults: { status: 5, statusAfter: 5, quality: 4 },
        }
      : path.startsWith("internal/existingSeries")
        ? folders
        : path === "config/consts"
          ? { qualities: { values: [{ value: 4, name: "HD TV" }] } }
          : {},
  );
});
afterEach(cleanup);
it("scans selected root indexes and stops scanning when no root is selected", async () => {
  const user = userEvent.setup();
  renderLibrary(<ExistingImport onChoose={vi.fn()} />);
  await user.click(await screen.findByLabelText("/tv"));
  await waitFor(() => expect(api).toHaveBeenCalledWith("internal/existingSeries?rootDirs=1"));
  await user.click(screen.getByLabelText("/archive"));
  expect(screen.getByText("No folders selected.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Rescan folders" })).toBeDisabled();
  expect(vi.mocked(api).mock.calls.filter(([, options]) => options?.method)).toHaveLength(0);
});
it("imports selected metadata folders unattended with shared options and queues unknown folders for matching", async () => {
  const user = userEvent.setup();
  const onQueue = vi.fn();
  renderLibrary(<ExistingImport onChoose={vi.fn()} onQueue={onQueue} />);
  await screen.findByText("Known");
  await user.click(screen.getByLabelText("Select /tv/Other"));
  await user.click(screen.getByLabelText("Use the customized options for each show"));
  await user.selectOptions(screen.getByLabelText("Existing episode status"), "wanted");
  await user.click(screen.getByLabelText("Anime"));
  await user.click(screen.getByRole("button", { name: "Start" }));
  await screen.findByText("1 shows queued for addition.");
  const writes = vi.mocked(api).mock.calls.filter(([, options]) => options?.method === "POST");
  expect(writes).toHaveLength(1);
  expect(JSON.parse(String(writes[0]?.[1]?.body))).toMatchObject({
    id: { tvmaze: 83 },
    options: {
      showDir: "/tv/Known",
      status: 3,
      anime: true,
      quality: { allowed: [4], preferred: [] },
    },
  });
  expect(onQueue).toHaveBeenCalledWith(
    [folders[2]],
    expect.objectContaining({ status: "wanted", anime: true }),
  );
  expect(screen.getByRole("button", { name: "Queued" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Already added" })).toBeDisabled();
});
it("prompts for every selected folder when requested without queueing unattended additions", async () => {
  const user = userEvent.setup();
  const onQueue = vi.fn();
  renderLibrary(<ExistingImport onChoose={vi.fn()} onQueue={onQueue} />);
  await screen.findByText("Known");
  await user.click(screen.getByLabelText("Prompt me to set settings for each show"));
  await user.click(screen.getByRole("button", { name: "Start" }));
  await waitFor(() => expect(onQueue).toHaveBeenCalledWith(folders.slice(0, 3), undefined));
  expect(vi.mocked(api).mock.calls.filter(([, options]) => options?.method)).toHaveLength(0);
});
