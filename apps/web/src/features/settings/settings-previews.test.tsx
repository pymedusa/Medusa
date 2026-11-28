import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createElement, type ReactElement, type ReactNode } from "react";
import { api, webRequest } from "../../lib/api";
import { GuessitTest } from "./GuessitTest";
import { NamingPreview } from "./NamingPreview";
import { ShowNotificationForm } from "./ShowNotificationForm";
import { ShowNotifications } from "./ShowNotifications";
import { TraktConnection } from "./TraktConnection";
import { SystemInformation } from "./SystemInformation";
vi.mock("../../lib/api", () => ({ api: vi.fn(), webRequest: vi.fn() }));
vi.mock("../../components/AppLink", () => ({
  AppLink: ({ href, children }: { href: string; children: ReactNode }) =>
    createElement("a", { href }, children),
}));
afterEach(cleanup);
beforeEach(() => vi.resetAllMocks());
function mount(element: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  client.setQueryData(["configuration"], {
    main: {
      git: { url: "https://example.org" },
      wikiUrl: "javascript:bad",
      sourceUrl: "https://example.org/source",
    },
  });
  render(<QueryClientProvider client={client}>{element}</QueryClientProvider>);
  return client;
}
it("Guessit encodes a release and links a matched show without scheduling a download", async () => {
  vi.mocked(api).mockResolvedValue({
    show: { title: "Fixture", id: { slug: "tvmaze42" } },
    parse: { season: 1 },
    vanillaGuessit: { episode: 2 },
  });
  mount(<GuessitTest />);
  expect(api).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText("Release Name"), {
    target: { value: "Fixture & S01E02" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Test Release Name" }));
  expect(await screen.findByRole("link", { name: "Fixture" })).toHaveAttribute(
    "href",
    "/home/displayShow?showslug=tvmaze42",
  );
  expect(api).toHaveBeenCalledExactlyOnceWith("guessit?release=Fixture+%26+S01E02");
  expect(screen.getByText(/"season": 1/)).toBeInTheDocument();
});
it("Guessit displays request failure and permits another attempt", async () => {
  vi.mocked(api).mockRejectedValue(new Error("Parse unavailable"));
  mount(<GuessitTest />);
  fireEvent.change(screen.getByLabelText("Release Name"), { target: { value: "Fixture" } });
  fireEvent.click(screen.getByRole("button", { name: "Test Release Name" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Parse unavailable");
  expect(screen.getByRole("button", { name: "Test Release Name" })).toBeEnabled();
});
it.each([
  ["anime", "anime_type", "2"],
  ["date", "abd", "1"],
  ["sports", "sports", "1"],
])(
  "previews %s naming with the original flags and season-folder warning",
  async (style, key, value) => {
    vi.mocked(webRequest).mockImplementation(async (path) =>
      path.includes("isNamingValid") ? "seasonfolders" : "Fixture - S01E02",
    );
    mount(
      <NamingPreview
        config={{
          postProcessing: {
            naming: {
              pattern: "%SN & %EN",
              patternAnime: "%SN & %EN",
              patternSports: "%SN & %EN",
              patternAirByDate: "%SN & %EN",
              animeNamingType: 2,
            },
          },
        }}
      />,
    );
    expect(webRequest).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Show type"), { target: { value: style } });
    fireEvent.click(screen.getByRole("button", { name: "Preview naming" }));
    expect(await screen.findByText("Valid; season folders required")).toBeInTheDocument();
    expect(webRequest).toHaveBeenCalledTimes(2);
    for (const [path] of vi.mocked(webRequest).mock.calls) {
      const url = new URL(path, "https://fixture.invalid/");
      expect(url.searchParams.get("pattern")).toBe("%SN & %EN");
      expect(url.searchParams.get(key!)).toBe(value);
    }
    expect(api).not.toHaveBeenCalled();
  },
);
it("saves notification recipients with URL-encoded form values and invalidates the list", async () => {
  vi.mocked(webRequest).mockResolvedValue("OK");
  const client = mount(
    <ShowNotificationForm
      show={{ slug: "tvmaze42", list: "first@example.org", prowl_notify_list: "kept-key" }}
    />,
  );
  client.setQueryData(["show-notifications"], {});
  fireEvent.change(screen.getByLabelText(/^Email recipients/), {
    target: { value: "a+b@example.org" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save show notifications" }));
  expect(await screen.findByText("Show notifications saved.")).toBeInTheDocument();
  const [path, options] = vi.mocked(webRequest).mock.calls[0]!;
  expect(path).toBe("home/saveShowNotifyList");
  expect(options?.method).toBe("POST");
  expect(Object.fromEntries(options?.body as URLSearchParams)).toEqual({
    show: "tvmaze42",
    emails: "a+b@example.org",
    prowlAPIs: "kept-key",
  });
  expect(client.getQueryState(["show-notifications"])?.isInvalidated).toBe(true);
  expect(screen.getByLabelText("Prowl API keys")).toHaveAttribute("type", "password");
});
it("selecting another notification show resets the form to that show's saved recipients", async () => {
  vi.mocked(webRequest).mockResolvedValue(
    JSON.stringify({
      _size: 2,
      tvmaze1: { name: "One", list: "one@example.org" },
      tvmaze2: { name: "Two", list: "two@example.org" },
    }),
  );
  mount(<ShowNotifications />);
  expect(screen.getByText("Loading shows…")).toBeInTheDocument();
  await screen.findByRole("option", { name: "One" });
  expect(screen.getAllByRole("option")).toHaveLength(3);
  fireEvent.change(screen.getByLabelText("Show"), { target: { value: "tvmaze1" } });
  fireEvent.change(screen.getByLabelText(/^Email recipients/), {
    target: { value: "draft@example.org" },
  });
  fireEvent.change(screen.getByLabelText("Show"), { target: { value: "tvmaze2" } });
  expect(screen.getByLabelText(/^Email recipients/)).toHaveValue("two@example.org");
  expect(webRequest).toHaveBeenCalledExactlyOnceWith("home/loadShowNotifyLists");
});
it("reports malformed show-notification responses instead of rendering incorrect entries", async () => {
  vi.mocked(webRequest).mockResolvedValue("invalid json");
  mount(<ShowNotifications />);
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(screen.getAllByRole("option")).toHaveLength(1);
});
it("Trakt acquires a code before checking authorization and only synchronizes on explicit request", async () => {
  vi.mocked(webRequest)
    .mockResolvedValueOnce(
      JSON.stringify({ user_code: "CODE", verification_url: "https://trakt.tv/activate" }),
    )
    .mockResolvedValueOnce({ result: "Authorized" })
    .mockResolvedValueOnce("Synchronized");
  const client = mount(<TraktConnection />);
  expect(screen.getByRole("button", { name: "Check authorization" })).toBeDisabled();
  expect(webRequest).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Request authorization code" }));
  expect(await screen.findByRole("link", { name: "Trakt authorization" })).toHaveAttribute(
    "href",
    "https://trakt.tv/activate",
  );
  fireEvent.click(screen.getByRole("button", { name: "Check authorization" }));
  expect(await screen.findByText("Authorized")).toBeInTheDocument();
  expect(client.getQueryState(["configuration"])?.isInvalidated).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Synchronize Trakt now" }));
  expect(await screen.findByText("Synchronized")).toBeInTheDocument();
  expect(vi.mocked(webRequest).mock.calls.map(([path]) => path)).toEqual([
    "home/requestTraktDeviceCodeOauth",
    "home/checkTrakTokenOauth",
    "home/forceTraktSync",
  ]);
});
it("Trakt rejects unsafe verification links", async () => {
  vi.mocked(webRequest).mockResolvedValue({
    user_code: "CODE",
    verification_url: "javascript:bad",
  });
  mount(<TraktConnection />);
  fireEvent.click(screen.getByRole("button", { name: "Request authorization code" }));
  await screen.findByText("CODE");
  expect(screen.queryByRole("link")).not.toBeInTheDocument();
});
it("system information displays API versions and allows only HTTP source links", async () => {
  vi.mocked(api).mockResolvedValue({
    branch: "main",
    release: "1.2.3",
    databaseVersion: { major: 44, minor: 2 },
    pythonVersion: "3.12",
    appArgs: ["--datadir", "/fixture"],
  });
  mount(<SystemInformation />);
  expect(screen.getByText("Loading system information…")).toBeInTheDocument();
  expect(await screen.findByText("3.12")).toBeInTheDocument();
  expect(screen.getByText(/Database: 44.2/)).toBeInTheDocument();
  expect(screen.getByText("--datadir /fixture")).toBeInTheDocument();
  expect(screen.getAllByRole("link")).toHaveLength(2);
  await waitFor(() => expect(api).toHaveBeenCalledExactlyOnceWith("config/system"));
});
it("system information renders its load failure", async () => {
  vi.mocked(api).mockRejectedValue(new Error("System unavailable"));
  mount(<SystemInformation />);
  expect(await screen.findByRole("alert")).toHaveTextContent("System unavailable");
  expect(screen.queryByRole("table")).not.toBeInTheDocument();
});
