import { useStatsHandlerGet0 } from "../generated/api";
import { useSystemInfo } from "../lib/use-system-info";
import { useClock } from "../lib/use-clock";
function duration(seconds: number | null | undefined) {
  if (seconds === null) return "Disabled";
  if (seconds === undefined) return "??:??:??";
  return `${Math.floor(seconds / 3600)}:${String(Math.floor((seconds % 3600) / 60)).padStart(2, "0")}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;
}
export function AppFooter() {
  const now = useClock();
  const stats = useStatsHandlerGet0({ query: { queryKey: ["stats"] } });
  const system = useSystemInfo();
  return (
    <footer className="app-footer">
      <div>
        <span>{stats.data?.shows.total ?? 0}</span> Shows (
        <span>{stats.data?.shows.active ?? 0}</span> Active) |{" "}
        <span>{stats.data?.episodes.downloaded ?? 0}</span> /{" "}
        <span>{stats.data?.episodes.total ?? 0}</span> Episodes Downloaded | Daily Search:{" "}
        <span>
          {duration(system.data?.schedulers.find((s) => s.key === "dailySearch")?.nextRun)}
        </span>{" "}
        | Backlog Search:{" "}
        <span>{duration(system.data?.schedulers.find((s) => s.key === "backlog")?.nextRun)}</span>
      </div>
      <div>
        {system.data?.memoryUsage && (
          <>
            Memory used: <span>{system.data.memoryUsage}</span> |{" "}
          </>
        )}
        Branch: <span>{system.data?.branch || "Unknown"}</span> | Now: <span>{now}</span>
      </div>
    </footer>
  );
}
