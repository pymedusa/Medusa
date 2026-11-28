import { createElement, Suspense } from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FeaturePage } from "./FeaturePage";
const location = vi.hoisted(() => ({ pathname: "/home", searchStr: "" }));
vi.mock("@tanstack/react-router", () => ({
  useRouterState: ({ select }: { select: (state: unknown) => unknown }) => select({ location }),
  Link: ({ to, children }: { to: string; children: React.ReactNode }) =>
    createElement("a", { href: to }, children),
}));
function boundary(name: string, props: object = {}) {
  return createElement("output", { "aria-label": name }, JSON.stringify(props));
}
vi.mock("../features/library/LibraryPage", () => ({ LibraryPage: () => boundary("library") }));
vi.mock("../features/library/ShowPage", () => ({
  ShowPage: (props: object) => boundary("show", props),
}));
vi.mock("../features/library/AddShowPage", () => ({
  AddShowPage: (props: object) => boundary("add", props),
}));
vi.mock("../features/library/RecommendationsPage", () => ({
  RecommendationsPage: () => boundary("recommended"),
}));
vi.mock("../features/library/SearchPage", () => ({
  SearchPage: (props: object) => boundary("search", props),
}));
vi.mock("../features/library/RenamePage", () => ({
  RenamePage: (props: object) => boundary("rename", props),
}));
vi.mock("../features/settings/SettingsPage", () => ({
  SettingsPage: (props: object) => boundary("settings", props),
}));
vi.mock("../features/activity/ActivityPage", () => ({
  ActivityPage: (props: object) => boundary("activity", props),
}));
vi.mock("../features/management/ManagementPage", () => ({
  ManagementPage: (props: object) => boundary("management", props),
}));
vi.mock("../features/activity/PostProcessPage", () => ({
  PostProcessPage: () => boundary("postprocess"),
}));
vi.mock("../features/activity/SystemPage", () => ({
  SystemPage: (props: object) => boundary("system", props),
}));
vi.mock("../features/activity/InfoPage", () => ({
  InfoPage: (props: object) => boundary("info", props),
}));
afterEach(cleanup);
it.each([
  ["/home/", "", "library", {}],
  ["/home/displayShow", "?showslug=tvmaze83", "show", { slug: "tvmaze83" }],
  ["/home/editShow", "?showslug=tvdb12", "show", { slug: "tvdb12", mode: "edit" }],
  ["/home/snatchSelection", "?showslug=tvdb12", "search", { slug: "tvdb12" }],
  ["/home/testRename", "?showslug=tvdb12", "rename", { slug: "tvdb12" }],
  ["/addShows", "", "add", {}],
  ["/addShows/existingShows", "", "add", { mode: "existing" }],
  ["/addRecommended", "", "recommended", {}],
  ["/config/general", "", "settings", { section: "general" }],
  ["/manage/backlogOverview", "", "management", { section: "backlog" }],
  ["/schedule", "", "activity", { section: "schedule" }],
  ["/home/postprocess", "", "postprocess", {}],
  ["/home/restart", "", "system", { action: "restart" }],
  ["/changes", "", "info", { section: "changelog" }],
] as const)(
  "loads the correct feature and props for %s%s",
  async (pathname, searchStr, name, props) => {
    Object.assign(location, { pathname, searchStr });
    render(
      <Suspense fallback={<output>Loading feature…</output>}>
        <FeaturePage />
      </Suspense>,
    );
    const output = await screen.findByRole("status", { name });
    expect(JSON.parse(output.textContent!)).toEqual(props);
  },
);
it.each([
  ["/missing", ""],
  ["/home/displayShow", "?showslug="],
])("invalid pages %s render a real not-found recovery", async (pathname, searchStr) => {
  Object.assign(location, { pathname, searchStr });
  render(
    <Suspense>
      <FeaturePage />
    </Suspense>,
  );
  expect(await screen.findByRole("heading", { name: "Page not found" })).toBeVisible();
  expect(screen.getByRole("link", { name: "Return to library" })).toHaveAttribute("href", "/home/");
});
