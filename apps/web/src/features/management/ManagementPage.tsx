import { BulkPage } from "./BulkPage";
import { ChangeIndexerPage } from "./ChangeIndexerPage";
import { BacklogPage } from "./BacklogPage";
import { EpisodeManagementPage } from "./EpisodeManagementPage";
import { FailedDownloadsPage } from "./FailedDownloadsPage";
import { SearchesPage } from "./SearchesPage";
export function ManagementPage({ section }: { section: string }) {
  if (section === "bulk-edit") return <BulkPage edit />;
  if (section === "change-indexer") return <ChangeIndexerPage />;
  if (section === "backlog") return <BacklogPage />;
  if (section === "episode-status") return <EpisodeManagementPage />;
  if (section === "missing-subtitles") return <EpisodeManagementPage subtitles />;
  if (section === "failed-downloads") return <FailedDownloadsPage />;
  if (section === "searches") return <SearchesPage />;
  return <BulkPage />;
}
