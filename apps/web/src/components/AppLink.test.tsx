import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
  RouterProvider,
} from "@tanstack/react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AppLink } from "./AppLink";
beforeEach(() => {
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
async function setup(onClick?: React.MouseEventHandler<HTMLAnchorElement>) {
  const history = createMemoryHistory({ initialEntries: ["/home/"] });
  const root = createRootRoute({
    component: () => (
      <AppLink
        href="/home/displayShow?showslug=tvmaze83#season-2"
        className="show-link"
        title="Show details"
        onClick={onClick}
      >
        The Simpsons
      </AppLink>
    ),
  });
  const routes = ["/home", "/home/displayShow"].map((path) =>
    createRoute({
      getParentRoute: () => root,
      path,
      validateSearch: (value: Record<string, unknown>) => value,
    }),
  );
  const router = createRouter({ routeTree: root.addChildren(routes), history });
  await router.load();
  render(<RouterProvider router={router} />);
  return router;
}
it("preserves the original pathname, named search parameter and season hash through client navigation", async () => {
  const router = await setup();
  const link = await screen.findByRole("link", { name: "The Simpsons" });
  expect(link).toHaveAttribute("href", "/home/displayShow?showslug=tvmaze83#season-2");
  expect(link).toHaveClass("show-link");
  expect(link).toHaveAttribute("title", "Show details");
  await userEvent.setup().click(link);
  await waitFor(() => expect(router.state.location.pathname).toBe("/home/displayShow"));
  expect(router.state.location.search).toEqual({ showslug: "tvmaze83" });
  expect(router.state.location.hash).toBe("season-2");
});
it("forwards click cancellation without navigating", async () => {
  const click = vi.fn((event: React.MouseEvent<HTMLAnchorElement>) => event.preventDefault());
  const router = await setup(click);
  await userEvent.setup().click(await screen.findByRole("link", { name: "The Simpsons" }));
  expect(click).toHaveBeenCalledOnce();
  expect(router.state.location.pathname).toBe("/home/");
});
