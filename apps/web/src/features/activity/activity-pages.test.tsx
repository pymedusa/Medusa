import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  createMemoryHistory,
  createRootRoute,
  createRouter,
  RouterProvider,
} from "@tanstack/react-router";
import type { ReactElement } from "react";
import { api, apiPage, webRequest } from "../../lib/api";
import { ActivityPage } from "./ActivityPage";
import { ErrorLogsPage } from "./ErrorLogsPage";
import { HistoryPage } from "./HistoryPage";
import { LogsPage } from "./LogsPage";
import { PostProcessPage } from "./PostProcessPage";
import { SchedulePage } from "./SchedulePage";
import { StatusPage } from "./StatusPage";
import { SystemPage } from "./SystemPage";

vi.mock("../../lib/api", () => ({
  api: vi.fn(),
  apiPage: vi.fn(),
  webRequest: vi.fn(),
  webRoot: "",
}));
const layout = {
  history: "detailed",
  historyLimit: 25,
  schedule: "list",
  dateStyle: "%Y-%m-%d",
  timeStyle: "%H:%M:%S",
  comingEps: { displayPaused: false },
};
const episode = {
  showSlug: "tvdb123",
  showName: "Fixture show",
  episodeSlug: "s01e01",
  epName: "Fixture episode",
  localAirTime: "2026-01-02T03:04:05Z",
  network: "BBC",
  runtime: 45,
};
const system = {
  pid: 42,
  branch: "fixture-branch",
  memoryUsage: "98 MB",
  memoryPeak: "600 MB",
  schedulers: [
    {
      key: "dailySearch",
      name: "Daily Search",
      isAlive: true,
      isEnabled: true,
      isActive: false,
      nextRun: 120001,
    },
  ],
  showQueue: [{ showSlug: "tvdb123", name: "Update show", priority: 1 }],
  postProcessQueue: [],
  diskSpace: {
    tvDownloadDir: { location: "/downloads", free: "10 GB" },
    rootDir: [{ location: "/tv", free: "20 GB" }],
  },
};
afterEach(() => {
  cleanup();
  for (const category of ["today", "soon", "later", "missed"])
    document.cookie = `schedule-${category}=; max-age=0; path=/`;
  vi.restoreAllMocks();
});
beforeEach(() => {
  vi.clearAllMocks();
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  window.history.replaceState({}, "", "/");
  vi.mocked(webRequest).mockResolvedValue({
    status: "success",
    message: "Fixture operation accepted",
  });
  vi.mocked(apiPage).mockImplementation(async (path) => ({
    data: (await api(path)) as never[],
    total: 1,
  }));
  vi.mocked(api).mockImplementation(async (path, options) => {
    if (options?.method) return { message: "Fixture operation accepted" };
    if (path === "config/consts") return { qualities: { values: [] } };
    if (path === "config/layout") return layout;
    if (path === "config/postprocessing")
      return {
        showDownloadDir: "/configured/downloads",
        processMethod: "move",
        ignoreSubs: true,
        reflinkAvailable: true,
      };
    if (path === "config/search") return { general: { failedDownloads: { enabled: true } } };
    if (path === "config/system") return system;
    if (path.startsWith("schedule?")) return { today: [episode] };
    if (path.startsWith("history?"))
      return [
        {
          id: 1,
          actionDate: "2026-01-02T03:04:05Z",
          episodeTitle: "Fixture history",
          statusName: "Downloaded",
          resource: "Release",
        },
      ];
    if (path.startsWith("log/reporter")) return ["Fixture logged error"];
    if (path.startsWith("log?"))
      return [
        {
          id: 1,
          level: "INFO",
          thread: "MAIN",
          message: "Fixture log line",
          timestamp: "2026-01-02T03:04:05Z",
        },
      ];
    if (path === "postprocess")
      return [
        {
          name: "Import fixture",
          config: { path: "/downloads/fixture" },
          inProgress: false,
          output: ["Line one", "Line two"],
        },
      ];
    throw new Error(`Unexpected fixture endpoint ${path}`);
  });
});
function mount(element: ReactElement, path = "/") {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  client.setQueryData(["library-layout"], layout);
  client.setQueryData(["layout-settings"], layout);
  const router = createRouter({
    routeTree: createRootRoute({ component: () => element }),
    history: createMemoryHistory({ initialEntries: [path] }),
  });
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return client;
}

it.each([
  ["schedule", "Schedule", "Fixture episode"],
  ["logs", "Logs", "Fixture log line"],
  ["errors", "Error Logs", "Fixture logged error"],
  ["status", "Status", "fixture-branch"],
  ["history", "History", "Fixture history"],
  ["downloads", "Downloads", "Fixture history"],
])(
  "ActivityPage %s selects its actual feature and loads data",
  async (section, heading, content) => {
    mount(<ActivityPage section={section!} />);
    expect(await screen.findByRole("heading", { name: heading })).toBeInTheDocument();
    expect(await screen.findByText(content!)).toBeInTheDocument();
    if (section === "downloads") {
      const request = vi.mocked(api).mock.calls.find(([path]) => path.startsWith("history?"))?.[0];
      expect(
        JSON.parse(new URL(String(request), "http://fixture/").searchParams.get("filter")!),
      ).toEqual({ columnFilters: { statusName: 2 } });
    }
  },
);
it("warning logs respect route parameters and allow pausing and resuming polling", async () => {
  mount(<ErrorLogsPage />, "/?level=30");
  expect(await screen.findByRole("heading", { name: "Warning Logs" })).toBeInTheDocument();
  await screen.findByText("Fixture logged error");
  expect(api).toHaveBeenCalledWith("log/reporter?level=WARNING");
  fireEvent.click(screen.getByRole("button", { name: "Pause" }));
  fireEvent.click(screen.getByRole("button", { name: "Resume" }));
  expect(screen.getByRole("button", { name: "Pause" })).toBeInTheDocument();
});
it("history clearing requires a confirmation and uses the legacy POST without deleting media", async () => {
  mount(<HistoryPage />);
  await screen.findByText("Fixture history");
  fireEvent.click(screen.getByRole("button", { name: "Clear history" }));
  expect(webRequest).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("button", { name: "Confirm clear" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Clear history" }));
  expect(
    screen.getByText("Delete every history record? Media files will be kept."),
  ).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Confirm clear" }));
  await waitFor(() =>
    expect(webRequest).toHaveBeenCalledWith("history/clearHistory", { method: "POST" }),
  );
});
it("log filters update both the request and bookmarkable query values", async () => {
  mount(<LogsPage />);
  await screen.findByText("Fixture log line");
  fireEvent.change(screen.getByLabelText("Minimum level"), { target: { value: "WARNING" } });
  fireEvent.change(screen.getByLabelText("Thread"), { target: { value: "SHOWQUEUE" } });
  fireEvent.change(screen.getByLabelText("Message search"), {
    target: { value: "failed & queued" },
  });
  await waitFor(() =>
    expect(
      vi
        .mocked(api)
        .mock.calls.some(
          ([path]) =>
            path.startsWith("log?") &&
            new URL(path, "http://fixture/").searchParams.get("query") === "failed & queued",
        ),
    ).toBe(true),
  );
  const params = new URLSearchParams(window.location.search);
  expect(params.get("minLevel")).toBe("WARNING");
  expect(params.get("threadFilter")).toBe("SHOWQUEUE");
  expect(params.get("searchQuery")).toBe("failed & queued");
});
it("manual processing submits explicit flags and displays queue output without processing files", async () => {
  mount(<PostProcessPage />);
  await screen.findByText("Import fixture");
  fireEvent.click(screen.getByText("Output: /downloads/fixture"));
  expect(screen.getByText(/Line one Line two/)).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Source folder"), {
    target: { value: "/downloads/fixture" },
  });
  fireEvent.change(screen.getByLabelText("Process method"), { target: { value: "hardlink" } });
  fireEvent.click(screen.getByLabelText("Skip associated subtitles check"));
  fireEvent.click(screen.getByRole("button", { name: "Process Async" }));
  await waitFor(() =>
    expect(webRequest).toHaveBeenCalledWith(
      "home/postprocess/processEpisode",
      expect.objectContaining({ method: "POST" }),
    ),
  );
  const body = vi
    .mocked(webRequest)
    .mock.calls.find(([path]) => path === "home/postprocess/processEpisode")?.[1]?.body;
  expect(Object.fromEntries(new URLSearchParams(String(body)))).toEqual({
    proc_dir: "/downloads/fixture",
    process_method: "hardlink",
    force: "false",
    is_priority: "false",
    delete_on: "false",
    failed: "false",
    ignore_subs: "true",
    proc_type: "manual",
    run_async: "true",
  });
  expect(await screen.findByText("Fixture operation accepted")).toBeInTheDocument();
});
it("schedule persists layout and paused choices while retaining the episode selection", async () => {
  mount(<SchedulePage />);
  await screen.findByText("Fixture episode");
  fireEvent.change(screen.getByLabelText("Layout"), { target: { value: "banner" } });
  await waitFor(() => expect(document.querySelector(".schedule-banner")).not.toBeNull());
  fireEvent.click(screen.getByLabelText("Show Paused"));
  await waitFor(() =>
    expect(
      vi
        .mocked(api)
        .mock.calls.some(
          ([, options]) =>
            options?.body === JSON.stringify({ layout: { comingEps: { displayPaused: true } } }),
        ),
    ).toBe(true),
  );
  expect(
    vi
      .mocked(api)
      .mock.calls.some(
        ([, options]) => options?.body === JSON.stringify({ layout: { schedule: "banner" } }),
      ),
  ).toBe(true);
  fireEvent.click(screen.getByLabelText("today"));
  fireEvent.click(screen.getByLabelText("soon"));
  expect(screen.queryByRole("link", { name: "Fixture show" })).not.toBeInTheDocument();
});
it("status displays scheduler timing and storage details and refreshes on demand", async () => {
  mount(<StatusPage />);
  await screen.findByText("fixture-branch");
  expect(screen.getByText("Backend RAM (current)").nextElementSibling).toHaveTextContent("98 MB");
  expect(screen.getByText("Backend RAM (peak since startup)").nextElementSibling).toHaveTextContent(
    "600 MB",
  );
  expect(
    within(screen.getByRole("table", { name: "Schedulers" })).getByText("3 min"),
  ).toBeInTheDocument();
  expect(
    within(screen.getByRole("table", { name: "Storage locations" })).getByText("/tv"),
  ).toBeInTheDocument();
  const before = vi.mocked(api).mock.calls.length;
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  await waitFor(() => expect(vi.mocked(api).mock.calls.length).toBeGreaterThan(before));
});
it("system operations send nothing until confirmed and retain the server PID", async () => {
  mount(<SystemPage />);
  await waitFor(() => expect(screen.getByRole("button", { name: "Restart Medusa" })).toBeEnabled());
  fireEvent.click(screen.getByRole("button", { name: "Restart Medusa" }));
  expect(vi.mocked(api).mock.calls.filter(([, options]) => options?.method)).toHaveLength(0);
  fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
  await waitFor(() =>
    expect(api).toHaveBeenCalledWith(
      "system/operation",
      expect.objectContaining({ method: "POST" }),
    ),
  );
  expect(
    JSON.parse(
      String(vi.mocked(api).mock.calls.find(([path]) => path === "system/operation")?.[1]?.body),
    ),
  ).toMatchObject({ type: "RESTART", pid: 42 });
});
it.each([HistoryPage, LogsPage, StatusPage, ErrorLogsPage])(
  "%s exposes API failures instead of silently showing empty data",
  async (Component) => {
    vi.mocked(api).mockRejectedValue(new Error("Fixture service unavailable"));
    mount(<Component />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Fixture service unavailable");
  },
);

it("shows processing paths from queue config objects on both status and manual processing screens", async () => {
  vi.mocked(api).mockResolvedValue({
    ...system,
    postProcessQueue: [
      {
        identifier: "fixture-job",
        name: "Post Process",
        config: { path: "/downloads/nested" },
        inProgress: true,
      },
    ],
  });
  mount(<StatusPage />);
  expect(await screen.findByText("/downloads/nested")).toBeInTheDocument();
  cleanup();
  vi.mocked(api).mockResolvedValue([
    {
      identifier: "fixture-job",
      name: "Post Process",
      config: { path: "/downloads/nested" },
      output: ["Complete"],
    },
  ]);
  mount(<PostProcessPage />);
  expect(await screen.findByText("/downloads/nested")).toBeInTheDocument();
  expect(screen.getByText("Output: /downloads/nested")).toBeInTheDocument();
});

it("history uses one server paginator, global sort and remote filters", async () => {
  vi.mocked(apiPage).mockResolvedValue({
    data: [{ episodeTitle: "Remote page", actionDate: "2026-01-02" }],
    total: 70,
  });
  mount(<HistoryPage />);
  await screen.findByText("Remote page");
  expect(screen.getAllByRole("button", { name: "Next" })).toHaveLength(1);
  expect(screen.getByText("Page 1 of 3")).toBeInTheDocument();
  expect(
    new URL(vi.mocked(apiPage).mock.calls.at(-1)![0], "http://fixture/").searchParams.get("sort"),
  ).toBe('[{"field":"actionDate","type":"desc"}]');
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  await waitFor(() => expect(vi.mocked(apiPage).mock.calls.at(-1)![0]).toContain("page=2"));
  fireEvent.change(screen.getByLabelText("Filter Release"), {
    target: { value: "outside first batch" },
  });
  await waitFor(() => {
    const params = new URL(vi.mocked(apiPage).mock.calls.at(-1)![0], "http://fixture/")
      .searchParams;
    expect(params.get("page")).toBe("1");
    expect(JSON.parse(params.get("filter")!)).toEqual({
      columnFilters: { resource: "outside first batch" },
    });
  });
  fireEvent.click(screen.getByRole("button", { name: /Date ↓/ }));
  await waitFor(() =>
    expect(
      new URL(vi.mocked(apiPage).mock.calls.at(-1)![0], "http://fixture/").searchParams.get("sort"),
    ).not.toBe('[{"field":"actionDate","type":"desc"}]'),
  );
});

it("manual processing restores configured defaults, available methods and synchronous output", async () => {
  vi.mocked(webRequest).mockResolvedValue({
    status: "success",
    output: ["Processed fixture safely", "Finished"],
  });
  mount(<PostProcessPage />);
  await waitFor(() =>
    expect(screen.getByLabelText("Source folder")).toHaveValue("/configured/downloads"),
  );
  expect(screen.getByLabelText("Process method")).toHaveValue("move");
  expect(screen.getByRole("button", { name: "Browse" })).toBeInTheDocument();
  expect(screen.getByRole("option", { name: "keeplink" })).toBeInTheDocument();
  expect(screen.getByRole("option", { name: "reflink" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Process" }));
  await screen.findByText(/Processed fixture safely/);
  const request = vi
    .mocked(webRequest)
    .mock.calls.find(([path]) => path === "home/postprocess/processEpisode")!;
  expect(request[1]?.method).toBe("POST");
  expect(new URLSearchParams(String(request[1]?.body)).get("run_sync")).toBe("true");
  expect(new URLSearchParams(String(request[1]?.body)).get("proc_dir")).toBe(
    "/configured/downloads",
  );
  expect(
    vi
      .mocked(api)
      .mock.calls.some(([path, options]) => path === "postprocess" && options?.method === "POST"),
  ).toBe(false);
});

it("schedule restores category cookies and persists sorting without limiting list rows", async () => {
  document.cookie = "schedule-today=false; path=/";
  document.cookie = "schedule-missed=true; path=/";
  mount(<SchedulePage />);
  await screen.findByText("Fixture episode");
  expect(screen.getByLabelText("today")).not.toBeChecked();
  expect(screen.getByLabelText("missed")).toBeChecked();
  expect(screen.queryByRole("button", { name: "Next" })).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Manual search s01e01" })).toHaveAttribute(
    "href",
    "/home/snatchSelection?showslug=tvdb123&season=1&episode=1&manual_search_type=episode",
  );
  fireEvent.click(screen.getByLabelText("later"));
  expect(document.cookie).toContain("schedule-later=true");
  fireEvent.change(screen.getByLabelText("Layout"), { target: { value: "poster" } });
  fireEvent.change(await screen.findByLabelText("Sort By"), { target: { value: "network" } });
  await waitFor(() =>
    expect(api).toHaveBeenCalledWith(
      "config/main",
      expect.objectContaining({
        body: JSON.stringify({ layout: { comingEps: { sort: "network" } } }),
        method: "PATCH",
      }),
    ),
  );
  await waitFor(() =>
    expect(
      vi.mocked(api).mock.calls.some(([path]) => path.startsWith("schedule?sort=network")),
    ).toBe(true),
  );
});

it("history keeps show links, readable quality, file sizes and server filter choices", async () => {
  const fallback = vi.mocked(api).getMockImplementation()!;
  vi.mocked(api).mockImplementation(async (path, options) =>
    path === "config/consts"
      ? {
          qualities: { values: [{ value: 4, name: "HDTV" }] },
          clientStatuses: [{ value: 2, name: "Downloading" }],
        }
      : fallback(path, options),
  );
  vi.mocked(apiPage).mockResolvedValue({
    data: [{ showSlug: "tvdb123", episodeTitle: "Linked episode", quality: 4, size: 1073741824 }],
    total: 1,
  });
  mount(<HistoryPage />);
  expect(await screen.findByRole("link", { name: "Linked episode" })).toHaveAttribute(
    "href",
    "/home/displayShow?showslug=tvdb123",
  );
  expect(await screen.findByText("1.00 GiB")).toBeInTheDocument();
  expect(screen.getByRole("cell", { name: "HDTV" })).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Filter Quality"), { target: { value: "4" } });
  await waitFor(() =>
    expect(
      JSON.parse(
        new URL(vi.mocked(apiPage).mock.calls.at(-1)![0], "http://fixture/").searchParams.get(
          "filter",
        )!,
      ),
    ).toEqual({ columnFilters: { quality: "4" } }),
  );
  expect(screen.getByRole("option", { name: "Downloading" })).toBeInTheDocument();
});
it("status tables retain all rows without pagination or filtering controls", async () => {
  mount(<StatusPage />);
  await screen.findByText("fixture-branch");
  expect(screen.queryByRole("button", { name: "Next" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Previous" })).not.toBeInTheDocument();
  expect(screen.queryByRole("searchbox")).not.toBeInTheDocument();
});
it("raw logs use the same filters and safely render text in a separate document", async () => {
  const popup = {
    document: document.implementation.createHTMLDocument(),
    opener: window,
    close: vi.fn(),
  };
  vi.spyOn(window, "open").mockReturnValue(popup as unknown as Window);
  const fallback = vi.mocked(api).getMockImplementation()!;
  vi.mocked(api).mockImplementation(async (path, options) =>
    path.includes("raw=true")
      ? "<script>not executable</script>\nRaw line"
      : fallback(path, options),
  );
  mount(<LogsPage />);
  await screen.findByText("Fixture log line");
  expect(screen.getByRole("option", { name: "FINDPROPERS" })).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Thread"), { target: { value: "SEARCHQUEUE-MANUAL" } });
  fireEvent.click(screen.getByRole("button", { name: "View raw log" }));
  await waitFor(() => expect(popup.document.body.textContent).toContain("Raw line"));
  expect(popup.document.querySelector("script")).toBeNull();
  expect(popup.opener).toBeNull();
  expect(vi.mocked(api).mock.calls.find(([path]) => path.includes("raw=true"))?.[0]).toContain(
    "thread=SEARCHQUEUE-MANUAL",
  );
  expect(screen.queryByRole("button", { name: "Next" })).not.toBeInTheDocument();
});

it("history waits for a valid size comparison and resets the server page when layouts change", async () => {
  vi.mocked(apiPage).mockResolvedValue({ data: [{ episodeTitle: "Size fixture" }], total: 100 });
  mount(<HistoryPage />);
  await screen.findByText("Size fixture");
  const before = vi.mocked(apiPage).mock.calls.length;
  fireEvent.change(screen.getByLabelText("Filter Size (MB, e.g. > 100)"), {
    target: { value: ">" },
  });
  expect(screen.getByText("Use < or > followed by a size in MB.")).toBeInTheDocument();
  expect(vi.mocked(apiPage).mock.calls).toHaveLength(before);
  fireEvent.change(screen.getByLabelText(/Filter Size/), { target: { value: ">100" } });
  await waitFor(() =>
    expect(
      JSON.parse(
        new URL(vi.mocked(apiPage).mock.calls.at(-1)![0], "http://fixture/").searchParams.get(
          "filter",
        )!,
      ),
    ).toEqual({ columnFilters: { size: "> 100" } }),
  );
  fireEvent.click(await screen.findByRole("button", { name: "Next" }));
  await waitFor(() => expect(vi.mocked(apiPage).mock.calls.at(-1)![0]).toContain("page=2"));
  fireEvent.change(screen.getByLabelText("Layout"), { target: { value: "compact" } });
  await waitFor(() => expect(vi.mocked(apiPage).mock.calls.at(-1)![0]).toContain("page=1"));
  expect(vi.mocked(apiPage).mock.calls.at(-1)![0]).toContain("compact=true");
});

it("manual processing reports legacy failed responses as errors rather than success", async () => {
  vi.mocked(webRequest).mockResolvedValue({
    status: "failed",
    message: "Fixture folder cannot be processed",
  });
  mount(<PostProcessPage />);
  await waitFor(() =>
    expect(screen.getByLabelText("Source folder")).toHaveValue("/configured/downloads"),
  );
  fireEvent.click(screen.getByRole("button", { name: "Process" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Fixture folder cannot be processed");
  expect(document.querySelector("output.success")).toBeNull();
});
