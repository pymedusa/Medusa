import type { QueryClient } from "@tanstack/react-query";

/** Configuration is also read by page-specific queries, outside the settings editor. */
export async function refreshConfiguration(
  client: QueryClient,
  patch: Record<string, unknown> = {},
) {
  const resources = new Set([
    "configuration",
    "library-layout",
    "layout-settings",
    "general-settings",
    "root-dirs",
    "subtitle-settings",
    "system",
    "system-status",
    "providers",
  ]);
  const layout = patch.layout as Record<string, unknown> | undefined;
  if (layout?.timezoneDisplay !== undefined) {
    for (const key of ["shows", "show", "episodes", "schedule", "history", "show-history"])
      resources.add(key);
  }
  if (layout?.comingEps !== undefined) resources.add("schedule");
  if (layout?.historyLimit !== undefined) resources.add("history");
  if (patch.subtitles !== undefined) resources.add("managed-episodes");
  await client.invalidateQueries({
    predicate: (query) => resources.has(String(query.queryKey[0])),
  });
}
