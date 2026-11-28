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
  return (
    <div className="show-selector">
      <select
        className="select-show"
        aria-label="Select show"
        value={slug}
        disabled={shows.isLoading || shows.isLoadingError || !groups.length}
        onChange={(event) => {
          void navigate({
            to: showPath(
              event.target.value,
              /\/editShow\/?$/.test(pathname) ? "editShow" : "displayShow",
            ),
          });
        }}
      >
        {!groups.length && (
          <option value={slug}>
            {shows.isLoadingError
              ? "Unable to load shows"
              : shows.isLoading
                ? "Loading..."
                : "No shows"}
          </option>
        )}
        {groups.length > 1
          ? groups.map((group) => (
              <optgroup key={group.title} label={group.title}>
                {group.shows.map((show) => (
                  <option key={show.id.slug} value={show.id.slug}>
                    {show.title}
                  </option>
                ))}
              </optgroup>
            ))
          : groups[0]?.shows.map((show) => (
              <option key={show.id.slug} value={show.id.slug}>
                {show.title}
              </option>
            ))}
      </select>
    </div>
  );
}
