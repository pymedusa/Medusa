import { createRootRoute, createRoute, createRouter } from "@tanstack/react-router";
import { RootLayout } from "./components/RootLayout";
import { FeaturePage } from "./components/FeaturePage";
import { NotFoundPage } from "./components/NotFoundPage";
import { RouteError } from "./components/RouteError";
import { webRoot } from "./lib/api";
import { queryClient } from "./lib/query-client";
import { loadDefaultPage } from "./lib/load-default-page";
import { loadShowDocument } from "./lib/load-show-document";
const root = createRootRoute({
  component: RootLayout,
  notFoundComponent: NotFoundPage,
  errorComponent: RouteError,
});
const paths = [
  "/",
  "/home",
  "/home/$section",
  "/addShows",
  "/addShows/$section",
  "/addRecommended",
  "/schedule",
  "/history",
  "/downloads",
  "/config",
  "/config/$section",
  "/manage",
  "/manage/$section",
  "/login",
  "/news",
  "/changes",
  "/IRC",
  "/errorlogs",
  "/errorlogs/viewlog",
] as const;
const routes = paths.map((path) =>
  createRoute({
    getParentRoute: () => root,
    path,
    component: FeaturePage,
    beforeLoad: async ({ location }) => {
      await loadDefaultPage(location.pathname, queryClient);
      await loadShowDocument(location, queryClient);
    },
  }),
);
export const router = createRouter({
  routeTree: root.addChildren(routes),
  basepath: webRoot || "/",
  defaultPreload: "intent",
  scrollRestoration: true,
  trailingSlash: "preserve",
});
