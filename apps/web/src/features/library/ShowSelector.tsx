import { ShowCombobox } from "./ShowCombobox";
import { useLiveQuery } from "@tanstack/react-db";
import { useQuery } from "@tanstack/react-query";
import { useNavigate, useRouterState } from "@tanstack/react-router";
import { api } from "../../lib/api";
import { showsCollection } from "../../lib/collections";
import { showPath } from "./library-data";
import { showSelectorOptions, type ShowSelectorLayout } from "./show-selector-options";

export function ShowSelector({ slug }: { slug: string }) {
  const navigate = useNavigate();
  const pathname = useRouterState({ select: (state) => state.location.pathname });
  const shows = useLiveQuery({ query: (query) => query.from({ shows: showsCollection }) });
  const layout = useQuery({
    queryKey: ["library-layout"],
    queryFn: () => api<ShowSelectorLayout>("config/layout"),
  });
  const roots = useQuery({
    queryKey: ["root-dirs"],
    queryFn: () => api<{ rootDirs: (string | number)[] }>("config/main"),
  });
  const groups = showSelectorOptions(
    shows.data ?? [],
    layout.data,
    roots.data?.rootDirs?.slice(1).map(String) ?? [],
  );
  const status = shows.isLoadingError
    ? "error"
    : shows.isLoading
      ? "loading"
      : groups.length
        ? "ready"
        : "empty";
  return (
    <div className="show-selector">
      <ShowCombobox
        key={status}
        groups={groups.map((group) => ({
          title: group.title,
          options: group.shows.map((show) => ({ value: show.id.slug, label: show.title })),
        }))}
        value={slug}
        disabled={status !== "ready"}
        placeholder={
          status === "error"
            ? "Unable to load shows"
            : status === "loading"
              ? "Loading..."
              : status === "empty"
                ? "No shows"
                : "Select show"
        }
        onChange={(value) => {
          void navigate({
            to: showPath(value, /\/editShow\/?$/.test(pathname) ? "editShow" : "displayShow"),
          });
        }}
      />
    </div>
  );
}
