import { lazy } from "react";
import { useRouterState } from "@tanstack/react-router";
const LibraryPage = lazy(() =>
  import("../features/library/LibraryPage").then((module) => ({ default: module.LibraryPage })),
);
const ShowPage = lazy(() =>
  import("../features/library/ShowPage").then((module) => ({ default: module.ShowPage })),
);
const AddShowPage = lazy(() =>
  import("../features/library/AddShowPage").then((module) => ({ default: module.AddShowPage })),
);
const RecommendationsPage = lazy(() =>
  import("../features/library/RecommendationsPage").then((module) => ({
    default: module.RecommendationsPage,
  })),
);
const SearchPage = lazy(() =>
  import("../features/library/SearchPage").then((module) => ({ default: module.SearchPage })),
);
const RenamePage = lazy(() =>
  import("../features/library/RenamePage").then((module) => ({ default: module.RenamePage })),
);
const SettingsPage = lazy(() =>
  import("../features/settings/SettingsPage").then((module) => ({ default: module.SettingsPage })),
);
const ActivityPage = lazy(() =>
  import("../features/activity/ActivityPage").then((module) => ({ default: module.ActivityPage })),
);
const ManagementPage = lazy(() =>
  import("../features/management/ManagementPage").then((module) => ({
    default: module.ManagementPage,
  })),
);
const PostProcessPage = lazy(() =>
  import("../features/activity/PostProcessPage").then((module) => ({
    default: module.PostProcessPage,
  })),
);
const SystemPage = lazy(() =>
  import("../features/activity/SystemPage").then((module) => ({ default: module.SystemPage })),
);
const InfoPage = lazy(() =>
  import("../features/activity/InfoPage").then((module) => ({ default: module.InfoPage })),
);
import { NotFoundPage } from "./NotFoundPage";
import { pageInfo } from "../lib/page-info";
export function FeaturePage() {
  const location = useRouterState({ select: (state) => state.location });
  const path = location.pathname;
  const page = pageInfo(path, location.searchStr);
  const pages = {
    library: <LibraryPage />,
    show: <ShowPage slug={page.slug} mode={page.mode === "edit" ? "edit" : undefined} />,
    search: <SearchPage slug={page.slug} />,
    rename: <RenamePage slug={page.slug} />,
    add: <AddShowPage mode={page.mode === "existing" ? "existing" : undefined} />,
    recommended: <RecommendationsPage />,
    settings: <SettingsPage section={page.section} />,
    management: <ManagementPage section={page.section} />,
    activity: <ActivityPage section={page.section} />,
    postprocess: <PostProcessPage />,
    system: <SystemPage action={page.action} />,
    info: <InfoPage section={page.section} />,
    notFound: <NotFoundPage />,
  };
  return pages[page.feature];
}
