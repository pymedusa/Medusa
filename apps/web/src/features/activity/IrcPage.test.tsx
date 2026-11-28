import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { InfoPage } from "./InfoPage";
import { pageInfo } from "../../lib/page-info";
import { IrcPage } from "./IrcPage";
vi.mock("../../lib/api", () => ({ api: vi.fn() }));
afterEach(cleanup);
beforeEach(() => vi.clearAllMocks());
function mount() {
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <IrcPage />
    </QueryClientProvider>,
  );
}
it("loads the native main configuration and encodes the IRC nickname in a sandboxed frame", async () => {
  vi.mocked(api).mockResolvedValue({ git: { username: "fixture & friend" } });
  mount();
  const frame = await screen.findByTitle("Medusa IRC channel");
  expect(api).toHaveBeenCalledWith("config/main");
  expect(new URL(frame.getAttribute("src")!).searchParams.get("nick")).toBe("fixture & friend");
  expect(frame).toHaveAttribute("sandbox", "allow-scripts allow-forms allow-popups");
});
it("shows a configuration failure without embedding an external chat frame", async () => {
  vi.mocked(api).mockRejectedValue(new Error("Configuration unavailable"));
  mount();
  expect(await screen.findByRole("alert")).toHaveTextContent("Configuration unavailable");
  expect(screen.queryByTitle("Medusa IRC channel")).not.toBeInTheDocument();
});

it.each(["/IRC", "/IRC/"])("renders IRC from the original public route %s", async (path) => {
  vi.mocked(api).mockResolvedValue({ git: { username: "viewer" } });
  const page = pageInfo(path, "");
  render(
    <QueryClientProvider client={new QueryClient()}>
      <InfoPage section={page.section} />
    </QueryClientProvider>,
  );
  expect(await screen.findByTitle("Medusa IRC channel")).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Changelog" })).not.toBeInTheDocument();
  expect(api).toHaveBeenCalledExactlyOnceWith("config/main");
});
