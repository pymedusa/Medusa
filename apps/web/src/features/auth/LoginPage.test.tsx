import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { clearSession, sessionToken } from "../../lib/api";
import { LoginPage } from "./LoginPage";
vi.mock("../../lib/api", () => ({
  webRoot: "/medusa",
  clearSession: vi.fn(),
  sessionToken: vi.fn(),
}));
const fetchMock = vi.fn<typeof fetch>();
const assign = vi.fn();
const realWindow = window;
beforeEach(() => {
  vi.clearAllMocks();
  vi.stubGlobal("fetch", fetchMock);
  const location = {
    origin: realWindow.location.origin,
    search: "?next=%2Fmedusa%2Fhistory%2F",
    assign,
  };
  vi.stubGlobal(
    "window",
    new Proxy(realWindow, {
      get: (target, key) => (key === "location" ? location : Reflect.get(target, key, target)),
    }),
  );
  vi.mocked(sessionToken).mockResolvedValue("session-token");
  fetchMock.mockResolvedValue({ url: `${realWindow.location.origin}/medusa/history/` } as Response);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
async function credentials() {
  const user = userEvent.setup();
  render(<LoginPage />);
  await user.type(screen.getByRole("textbox", { name: "Username" }), "fixture-user");
  await user.type(screen.getByLabelText("Password"), "fixture-password");
  return user;
}
it("posts native login fields and redirects only after refreshing the authenticated session", async () => {
  const user = await credentials();
  await user.click(screen.getByRole("button", { name: "Login" }));
  await waitFor(() =>
    expect(assign).toHaveBeenCalledWith(`${realWindow.location.origin}/medusa/history/`),
  );
  const [url, request] = fetchMock.mock.calls[0]!;
  expect(url).toBe("/medusa/login");
  expect(request?.method).toBe("POST");
  expect(request?.credentials).toBe("same-origin");
  expect(Object.fromEntries(request?.body as URLSearchParams)).toEqual({
    next: "/medusa/history/",
    username: "fixture-user",
    password: "fixture-password",
    remember_me: "1",
  });
  expect(clearSession).toHaveBeenCalledOnce();
  expect(sessionToken).toHaveBeenCalledOnce();
});
it("omits remember-me when unchecked and disables duplicate submission while pending", async () => {
  let resolve!: (response: Response) => void;
  fetchMock.mockReturnValue(
    new Promise<Response>((done) => {
      resolve = done;
    }),
  );
  const user = await credentials();
  await user.click(screen.getByRole("checkbox", { name: "Remember me" }));
  await user.click(screen.getByRole("button", { name: "Login" }));
  expect(screen.getByRole("button", { name: "Signing in…" })).toBeDisabled();
  expect((fetchMock.mock.calls[0]![1]!.body as URLSearchParams).has("remember_me")).toBe(false);
  expect(assign).not.toHaveBeenCalled();
  resolve({ url: `${realWindow.location.origin}/medusa/home/` } as Response);
  await waitFor(() => expect(assign).toHaveBeenCalledOnce());
});
it.each(["https://external.invalid/redirect", `${realWindow.location.origin}/outside`])(
  "unsafe login redirects (%s) stay inside the configured web root",
  async (url) => {
    fetchMock.mockResolvedValue({ url } as Response);
    const user = await credentials();
    await user.click(screen.getByRole("button", { name: "Login" }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("/medusa/home/"));
  },
);
it("failed credentials stay on the form with an actionable error and allow retry", async () => {
  vi.mocked(sessionToken).mockRejectedValueOnce(new Error("Unauthorized"));
  const user = await credentials();
  await user.click(screen.getByRole("button", { name: "Login" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Check your username and password");
  expect(assign).not.toHaveBeenCalled();
  await user.click(screen.getByRole("button", { name: "Login" }));
  await waitFor(() => expect(assign).toHaveBeenCalledOnce());
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});
it("required fields block empty login requests and use password-manager autocomplete", async () => {
  render(<LoginPage />);
  expect(screen.getByLabelText("Password")).toHaveAttribute("autocomplete", "current-password");
  expect(screen.getByLabelText("Username")).toHaveAttribute("autocomplete", "username");
  await userEvent.setup().click(screen.getByRole("button", { name: "Login" }));
  expect(fetchMock).not.toHaveBeenCalled();
});
