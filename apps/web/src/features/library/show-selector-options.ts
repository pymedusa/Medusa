import type { Show } from "../../lib/types";

export interface ShowSelectorLayout {
  sortArticle?: boolean;
  selectedRootIndex?: number;
  show?: { showListOrder?: string[] };
}

/** Match the original show's list order, uncategorized fallback, and article sorting. */
export function showSelectorOptions(
  shows: Show[],
  layout: ShowSelectorLayout | undefined,
  rootDirs: string[],
) {
  const rootIndex = layout?.selectedRootIndex ?? -1;
  const root = rootIndex < 0 ? undefined : rootDirs[rootIndex];
  const titleKey = (title: string) =>
    (layout?.sortArticle ? title : title.replace(/^((?:the|a|an)\s)/i, "")).toLowerCase();
  const sorted = shows
    .filter((show) => root === undefined || String(show.config?.location ?? "").includes(root))
    .sort((a, b) => {
      const first = titleKey(a.title);
      const second = titleKey(b.title);
      return first < second ? -1 : first > second ? 1 : 0;
    });
  const groups = layout?.show?.showListOrder ?? [];
  const memberships = (show: Show) =>
    Array.isArray(show.config?.showLists)
      ? show.config.showLists.map((value: unknown) => String(value).toLowerCase())
      : [];
  const options = groups
    .map((title) => ({
      title,
      shows: sorted.filter((show) => memberships(show).includes(title.toLowerCase())),
    }))
    .filter((group) => group.shows.length > 0);
  const knownGroups = groups.map((title) => title.toLowerCase());
  const uncategorized = sorted.filter(
    (show) => !memberships(show).some((title) => knownGroups.includes(title)),
  );
  if (uncategorized.length) options.push({ title: "uncategorized", shows: uncategorized });
  return options;
}
