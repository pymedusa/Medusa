import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { webRequest } from "../lib/api";
import { ServerPathInput } from "./ServerPathInput";

vi.mock("../lib/api", () => ({ webRequest: vi.fn() }));
afterEach(cleanup);
beforeEach(() => {
  vi.clearAllMocks();
  HTMLDialogElement.prototype.showModal = function () {
    this.setAttribute("open", "");
  };
  HTMLDialogElement.prototype.close = function () {
    this.removeAttribute("open");
  };
});

it("browses server directories without changing the setting until Ok", async () => {
  const user = userEvent.setup();
  const onChange = vi.fn();
  vi.mocked(webRequest).mockImplementation(async (path) => {
    const requested = new URL(String(path), "http://localhost").searchParams;
    expect(requested.get("includeFiles")).toBe("0");
    return requested.get("path") === "/media/shows"
      ? [{ currentPath: "/media/shows" }]
      : [{ currentPath: "/media" }, { name: "shows", path: "/media/shows", isFile: false }];
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ServerPathInput id="folder" label="Folder" value="/media" onChange={onChange} />
    </QueryClientProvider>,
  );
  await user.click(screen.getByRole("button", { name: "Browse" }));
  await user.click(await screen.findByRole("button", { name: "shows" }));
  await waitFor(() => expect(screen.getByText("/media/shows")).toBeInTheDocument());
  expect(onChange).not.toHaveBeenCalled();
  await user.click(screen.getByRole("button", { name: "Ok" }));
  expect(onChange).toHaveBeenCalledWith("/media/shows");
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("requests files for restore and selecting an archive returns its full server path", async () => {
  const user = userEvent.setup();
  const onChange = vi.fn();
  vi.mocked(webRequest).mockResolvedValue([
    { currentPath: "/backups" },
    { name: "medusa.zip", path: "/backups/medusa.zip", isFile: true },
  ]);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ServerPathInput
        id="backup"
        label="Backup file"
        value="/backups"
        onChange={onChange}
        includeFiles
      />
    </QueryClientProvider>,
  );
  await user.click(screen.getByRole("button", { name: "Browse" }));
  await user.click(await screen.findByRole("button", { name: "medusa.zip" }));
  expect(webRequest).toHaveBeenCalledWith("/browser/?path=%2Fbackups&includeFiles=1");
  expect(onChange).toHaveBeenCalledWith("/backups/medusa.zip");
});
