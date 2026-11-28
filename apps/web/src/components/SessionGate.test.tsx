import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ApiError, sessionToken } from "../lib/api";
import { SessionGate } from "./SessionGate";
vi.mock("../lib/api", async (original) => ({
  ...(await original<typeof import("../lib/api")>()),
  sessionToken: vi.fn(),
}));
const clients: QueryClient[] = [];
function setup() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  clients.push(client);
  return render(
    <QueryClientProvider client={client}>
      <SessionGate>
        <h1>Private library</h1>
      </SessionGate>
    </QueryClientProvider>,
  );
}
beforeEach(() => vi.clearAllMocks());
afterEach(() => {
  cleanup();
  clients.forEach((client) => client.clear());
  clients.length = 0;
});
it("does not render protected content until the session has been authenticated", async () => {
  let resolve!: (value: string) => void;
  vi.mocked(sessionToken).mockReturnValue(
    new Promise<string>((done) => {
      resolve = done;
    }),
  );
  setup();
  expect(screen.getByText("Connecting to Medusa…")).toBeVisible();
  expect(screen.queryByText("Private library")).not.toBeInTheDocument();
  resolve("signed-token");
  expect(await screen.findByRole("heading", { name: "Private library" })).toBeVisible();
});
it("an unauthorized session displays the real login form", async () => {
  vi.mocked(sessionToken).mockRejectedValue(new ApiError("Sign in", 401));
  setup();
  expect(await screen.findByRole("textbox", { name: "Username" })).toBeVisible();
  expect(screen.getByLabelText("Password")).toHaveAttribute("type", "password");
  expect(screen.queryByText("Private library")).not.toBeInTheDocument();
});
it("connection errors can be retried without pretending authentication failed", async () => {
  vi.mocked(sessionToken)
    .mockRejectedValueOnce(new Error("Offline"))
    .mockResolvedValueOnce("signed-token");
  setup();
  expect(await screen.findByRole("alert")).toHaveTextContent("Offline");
  expect(screen.queryByRole("textbox", { name: "Username" })).not.toBeInTheDocument();
  await userEvent.setup().click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("heading", { name: "Private library" })).toBeVisible();
  expect(sessionToken).toHaveBeenCalledTimes(2);
});
