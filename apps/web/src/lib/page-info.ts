/** Original Medusa route names and query parameters remain public contracts. */
import { isShowDocument, showDocumentSlug } from "./show-document";
type Feature =
  | "library"
  | "show"
  | "search"
  | "rename"
  | "add"
  | "recommended"
  | "settings"
  | "management"
  | "activity"
  | "postprocess"
  | "system"
  | "info"
  | "notFound";
interface PageInfo {
  feature: Feature;
  slug: string;
  section: string;
  mode?: "edit" | "existing";
  action?: string;
}
const management: Record<string, string> = {
  changeIndexer: "change-indexer",
  backlogOverview: "backlog",
  episodeStatuses: "episode-status",
  failedDownloads: "failed-downloads",
  manageSearches: "searches",
  massEdit: "bulk-edit",
  subtitleMissed: "missing-subtitles",
};
export function pageInfo(path: string, search: string): PageInfo {
  const parts = path.replace(/\/$/, "").split("/").filter(Boolean);
  const query = new URLSearchParams(search);
  const result: PageInfo = { feature: "notFound", slug: query.get("showslug") ?? "", section: "" };
  if (isShowDocument(path) && !showDocumentSlug(search)) return result;
  const simple: Record<string, Feature> = {
    "": "library",
    home: "library",
    addRecommended: "recommended",
    schedule: "activity",
    history: "activity",
    downloads: "activity",
    news: "info",
    changes: "info",
    IRC: "info",
    errorlogs: "activity",
  };
  if (
    parts.length <= 1 &&
    parts[0] !== "config" &&
    parts[0] !== "manage" &&
    parts[0] !== "addShows"
  )
    return {
      ...result,
      feature: simple[parts[0] ?? ""] ?? "notFound",
      section:
        parts[0] === "changes"
          ? "changelog"
          : parts[0] === "errorlogs"
            ? "errors"
            : (parts[0] ?? ""),
    };
  if (parts[0] === "config") return { ...result, feature: "settings", section: parts[1] ?? "info" };
  if (parts[0] === "manage")
    return { ...result, feature: "management", section: management[parts[1]] ?? "bulk-update" };
  if (parts[0] === "addShows")
    return {
      ...result,
      feature: "add",
      mode: parts[1] === "existingShows" ? "existing" : undefined,
    };
  if (parts[0] === "errorlogs" && parts[1] === "viewlog")
    return { ...result, feature: "activity", section: "logs" };
  if (parts[0] === "home") {
    const features: Record<string, Feature> = {
      displayShow: "show",
      editShow: "show",
      snatchSelection: "search",
      testRename: "rename",
      status: "activity",
      postprocess: "postprocess",
      restart: "system",
      shutdown: "system",
      update: "system",
    };
    return {
      ...result,
      feature: features[parts[1]] ?? "notFound",
      section: parts[1],
      mode: parts[1] === "editShow" ? "edit" : undefined,
      action: parts[1],
    };
  }
  return result;
}
