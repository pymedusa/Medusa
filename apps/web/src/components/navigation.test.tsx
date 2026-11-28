import { createElement, type AnchorHTMLAttributes } from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { HeaderMenu } from "./HeaderMenu";
import { HeaderMenuItem } from "./HeaderMenuItem";
import { HeaderActionDialog } from "./HeaderActionDialog";
import { AppHeader } from "./AppHeader";
import { SubMenu } from "./SubMenu";
const state = vi.hoisted(() => ({
  path: "/home/",
  search: "",
  desktop: true,
  configuration: {} as Record<string, unknown>,
  actions: {
    run: vi.fn(),
    confirmation: null as "logout" | "checkUpdates" | null,
    dismiss: vi.fn(),
    notice: "",
  },
}));
vi.mock("@tanstack/react-router", () => ({
  useRouterState: ({ select }: { select: (value: unknown) => unknown }) =>
    select({ location: { pathname: state.path, searchStr: state.search } }),
  Link: ({ to, onClick, ...props }: AnchorHTMLAttributes<HTMLAnchorElement> & { to: string }) =>
    createElement("a", {
      ...props,
      href: to,
      onClick: (event: React.MouseEvent<HTMLAnchorElement>) => {
        onClick?.(event);
        event.preventDefault();
      },
    }),
}));
vi.mock("../features/settings/useConfiguration", () => ({
  useConfiguration: () => ({ data: state.configuration }),
}));
vi.mock("./useHeaderActions", () => ({ useHeaderActions: () => state.actions }));
beforeEach(() => {
  vi.clearAllMocks();
  state.path = "/home/";
  state.search = "";
  state.configuration = {};
  state.desktop = true;
  state.actions.confirmation = null;
  state.actions.notice = "";
  vi.stubGlobal("matchMedia", () => ({ matches: state.desktop }));
  HTMLDialogElement.prototype.showModal = vi.fn(function (this: HTMLDialogElement) {
    this.setAttribute("open", "");
  });
  HTMLDialogElement.prototype.close = vi.fn(function (this: HTMLDialogElement) {
    this.removeAttribute("open");
  });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
it("menu items route actions separately from navigation and close the open menu", async () => {
  const onAction = vi.fn();
  const onNavigate = vi.fn();
  render(
    <details open>
      <summary>Tools</summary>
      <ul>
        <HeaderMenuItem
          item={{
            href: "/home/update",
            label: "Check",
            icon: "update",
            action: "checkUpdates",
            badge: 2,
            tone: "warning",
          }}
          onAction={onAction}
          onNavigate={onNavigate}
        />
      </ul>
    </details>,
  );
  const link = screen.getByRole("link", { name: "Check2" });
  expect(link.querySelector("i")).toHaveClass("menu-icon-update");
  await userEvent.setup().click(link);
  expect(onAction).toHaveBeenCalledWith("checkUpdates");
  expect(onNavigate).toHaveBeenCalledOnce();
  expect(link.closest("details")).not.toHaveAttribute("open");
});
it("native menu links retain target and opener protection", () => {
  render(
    <ul>
      <HeaderMenuItem
        item={{
          href: "/manage/manageTorrents/",
          label: "Torrents",
          icon: "bittorrent",
          native: true,
          target: "_blank",
        }}
        onAction={vi.fn()}
        onNavigate={vi.fn()}
      />
    </ul>,
  );
  const link = screen.getByRole("link", { name: "Torrents" });
  expect(link).toHaveAttribute("href", "/manage/manageTorrents/");
  expect(link).toHaveAttribute("target", "_blank");
  expect(link).toHaveAttribute("rel", "noopener noreferrer");
});
it("desktop hover opens a single menu, leaves it closed on exit, and renders icon badges", async () => {
  const { container } = render(
    <nav>
      <HeaderMenu
        label="Shows"
        items={[{ href: "/home/", label: "All shows", icon: "home" }, { separator: "end" }]}
        onAction={vi.fn()}
        onNavigate={vi.fn()}
      />
      <HeaderMenu
        label="Config"
        icon="system18.png"
        badge={3}
        badgeTone="danger"
        active
        items={[]}
        onAction={vi.fn()}
        onNavigate={vi.fn()}
      />
    </nav>,
  );
  const menus = container.querySelectorAll("details");
  fireEvent.mouseEnter(menus[0]!);
  expect(menus[0]).toHaveAttribute("open");
  fireEvent(menus[0]!, new Event("toggle"));
  fireEvent.mouseEnter(menus[1]!);
  fireEvent(menus[1]!, new Event("toggle"));
  await waitFor(() => expect(menus[0]).not.toHaveAttribute("open"));
  expect(menus[1]).toHaveClass("active");
  expect(menus[1]?.querySelector("img")).toHaveAttribute("src", "/images/menu/system18.png");
  expect(screen.getByText("3")).toHaveClass("danger");
  fireEvent.mouseLeave(menus[1]!);
  expect(menus[1]).not.toHaveAttribute("open");
});
it("touch navigation toggles on click without hover behavior", async () => {
  state.desktop = false;
  const { container } = render(
    <HeaderMenu label="Shows" items={[]} onAction={vi.fn()} onNavigate={vi.fn()} />,
  );
  const menu = container.querySelector("details")!;
  fireEvent.mouseEnter(menu);
  expect(menu).not.toHaveAttribute("open");
  await userEvent.setup().click(screen.getByLabelText("Shows"));
  expect(menu).toHaveAttribute("open");
});
it.each([
  ["logout", "Logout", "/logout"],
  ["checkUpdates", "New version", "/home/update"],
] as const)(
  "%s confirmation has explicit confirmation and cancellable dialog lifecycle",
  async (action, title, href) => {
    const close = vi.fn();
    const { unmount } = render(<HeaderActionDialog action={action} onClose={close} />);
    const dialog = screen.getByRole("dialog", { name: title });
    expect(screen.getByRole("link", { name: "Yes" })).toHaveAttribute("href", href);
    await userEvent.setup().click(screen.getByRole("button", { name: "Cancel" }));
    expect(close).toHaveBeenCalledOnce();
    const cancel = new Event("cancel", { cancelable: true });
    fireEvent(dialog, cancel);
    expect(cancel.defaultPrevented).toBe(true);
    expect(close).toHaveBeenCalledTimes(2);
    unmount();
    expect(HTMLDialogElement.prototype.close).toHaveBeenCalled();
  },
);
it("the header preserves routes, recent-show exclusion and responsive menu dismissal", async () => {
  state.path = "/home/displayShow";
  state.search = "?showslug=tvmaze83";
  state.configuration = {
    main: {
      recentShows: [
        { name: "Current", showSlug: "tvmaze83" },
        { name: "Other", showSlug: "tvdb12" },
      ],
    },
  };
  const { container } = render(<AppHeader connected={false} />);
  expect(screen.getByRole("img", { name: "Disconnected" })).toBeVisible();
  const toggle = screen.getByRole("button", { name: "Toggle navigation" });
  await userEvent.setup().click(toggle);
  expect(toggle).toHaveAttribute("aria-expanded", "true");
  fireEvent.mouseEnter(container.querySelector("details")!);
  expect(screen.queryByRole("link", { name: "Current" })).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Other" })).toHaveAttribute(
    "href",
    "/home/displayShow?showslug=tvdb12",
  );
  await userEvent.setup().click(screen.getByRole("link", { name: "Schedule" }));
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  await userEvent.setup().click(toggle);
  fireEvent.keyDown(document, { key: "Escape" });
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  expect(container.querySelector("details[open]")).toBeNull();
  fireEvent.mouseEnter(container.querySelector("details")!);
  fireEvent.pointerDown(document.body);
  expect(container.querySelector("details[open]")).toBeNull();
});
it("header action state shows notices and a real logout confirmation", () => {
  state.actions.confirmation = "logout";
  state.actions.notice = "Ready";
  render(<AppHeader />);
  expect(screen.getByRole("dialog", { name: "Logout" })).toBeVisible();
  expect(screen.getByText("Ready")).toBeVisible();
});
it("configuration submenu uses the original paths and is absent on library pages", () => {
  const { rerender } = render(<SubMenu />);
  expect(screen.queryByRole("navigation")).not.toBeInTheDocument();
  state.path = "/config/general/";
  rerender(<SubMenu />);
  expect(screen.getByRole("navigation", { name: "Configuration sections" })).toBeVisible();
  expect(screen.getByRole("link", { name: "Post-Processing" })).toHaveAttribute(
    "href",
    "/config/postProcessing/",
  );
  expect(screen.getAllByRole("link")).toHaveLength(8);
});
