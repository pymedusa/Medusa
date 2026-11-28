import { PageSubmenuContext } from "../../components/page-submenu-context";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createElement, type ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { ShowActions } from "./ShowActions";
vi.mock("./ShowSelector", () => ({ ShowSelector: () => null }));
vi.mock("../../components/AppLink", () => ({
  AppLink: ({ children, ...props }: { children: ReactNode; href: string }) =>
    createElement("a", props, children),
}));
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
const show = {
  id: { slug: "tvdb123" },
  title: "Example Show",
  indexer: "tvdb",
  config: { paused: false },
};
it("starts with the original Edit link, retains action icons and requires removal confirmation", async () => {
  const action = vi.fn();
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  const user = userEvent.setup();
  render(<ShowActions show={show} pending={false} onAction={action} />);
  expect(screen.getAllByRole("link")[0]).toHaveAttribute("href", "/home/editShow?showslug=tvdb123");
  expect(screen.queryByRole("link", { name: "Show" })).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Preview Rename" })).toHaveAttribute(
    "href",
    "/home/testRename?showslug=tvdb123",
  );
  expect(
    screen.getByRole("button", { name: "Pause" }).querySelector(".icon-pause"),
  ).toHaveAttribute("aria-hidden", "true");
  await user.click(screen.getByRole("button", { name: "Remove" }));
  expect(action).not.toHaveBeenCalled();
  confirm.mockReturnValue(true);
  await user.click(screen.getByRole("button", { name: "Remove" }));
  expect(action).toHaveBeenCalledWith("remove");
  await user.click(screen.getByRole("button", { name: "Rescan files" }));
  expect(action).toHaveBeenCalledWith("rescan");
  await user.click(screen.getByRole("button", { name: "Force Full Update" }));
  expect(action).toHaveBeenCalledWith("update");
});
it("uses the original Resume icon and disables mutations while pending", () => {
  render(<ShowActions show={{ ...show, config: { paused: true } }} pending onAction={vi.fn()} />);
  expect(screen.getByRole("button", { name: "Resume" })).toBeDisabled();
  expect(
    screen.getByRole("button", { name: "Resume" }).querySelector(".icon-play"),
  ).toBeInTheDocument();
  expect(screen.getAllByRole("button")).toHaveLength(4);
  for (const button of screen.getAllByRole("button")) expect(button).toBeDisabled();
});

it("renders in the shell submenu slot when provided", () => {
  const host = document.createElement("div");
  document.body.append(host);
  const view = render(
    <PageSubmenuContext.Provider value={host}>
      <ShowActions show={show} pending={false} onAction={vi.fn()} />
    </PageSubmenuContext.Provider>,
  );
  expect(host.querySelector('[aria-label="Show actions"]')).not.toBeNull();
  expect(view.container.querySelector('[aria-label="Show actions"]')).toBeNull();
  view.unmount();
  expect(host.childElementCount).toBe(0);
  host.remove();
});
