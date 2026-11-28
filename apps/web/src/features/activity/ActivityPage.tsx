import { SchedulePage } from "./SchedulePage";
import { HistoryPage } from "./HistoryPage";
import { LogsPage } from "./LogsPage";
import { StatusPage } from "./StatusPage";
export function ActivityPage({ section }: { section: string }) {
  if (section === "schedule") return <SchedulePage />;
  if (section === "logs") return <LogsPage />;
  if (section === "status") return <StatusPage />;
  return <HistoryPage downloads={section === "downloads"} />;
}
