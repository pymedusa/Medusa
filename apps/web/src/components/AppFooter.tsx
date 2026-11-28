import { formatDuration } from "../lib/display-time";
import { AppLink } from "./AppLink";
import { useStatsHandlerGet0 } from "../generated/api";
import { useSystemInfo } from "../lib/use-system-info";
import { useClock } from "../lib/use-clock";
export function AppFooter() {
  const now = useClock();
  const stats = useStatsHandlerGet0({ query: { queryKey: ["stats"] } });
  const system = useSystemInfo();
  return (
    <footer className="app-footer">
      <div>
        <span>{stats.data?.shows.total ?? 0}</span> Shows (
        <span>{stats.data?.shows.active ?? 0}</span> Active) |{" "}
        <span>{stats.data?.episodes.downloaded ?? 0}</span>
        {!!stats.data?.episodes.snatched && (
          <>
            {" "}
            <AppLink href="/manage/episodeStatuses?status=2">
              +{stats.data.episodes.snatched}
            </AppLink>
          </>
        )}{" "}
        / <span>{stats.data?.episodes.total ?? 0}</span> Episodes Downloaded{" "}
        {!!stats.data?.episodes.total && (
          <span>
            ({((stats.data.episodes.downloaded / stats.data.episodes.total) * 100).toFixed(1)}%)
          </span>
        )}{" "}
        | Daily Search:{" "}
        <span>
          {formatDuration(system.data?.schedulers.find((s) => s.key === "dailySearch")?.nextRun)}
        </span>{" "}
        | Backlog Search:{" "}
        <span>
          {formatDuration(system.data?.schedulers.find((s) => s.key === "backlog")?.nextRun)}
        </span>
      </div>
      <div>
        {system.data?.memoryUsage && (
          <>
            Backend RAM:{" "}
            <span title="Current resident memory, refreshed every minute">
              {system.data.memoryUsage}
            </span>{" "}
            |{" "}
          </>
        )}
        {system.data?.memoryPeak && (
          <>
            Peak since startup: <span>{system.data.memoryPeak}</span> |{" "}
          </>
        )}
        Branch: <span>{system.data?.branch || "Unknown"}</span> | Now: <span>{now}</span>
      </div>
    </footer>
  );
}
