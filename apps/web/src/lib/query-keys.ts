/** Cache dimensions are named so query devtools and partial invalidations stay readable.
 * Keep resource-only prefixes (for example ["history"]) for invalidating all variants.
 */
export const queryKeys = {
  aliases: (params: { slug: string }) => ["aliases", params] as const,
  backlog: (params: { period: string; status: string }) => ["backlog", params] as const,
  configuration: (params: { section: string }) => ["configuration", params] as const,
  episodes: (params: { slug: string }) => ["episodes", params] as const,
  failedDownloads: (params: { limit: string }) => ["failed-downloads", params] as const,
  history: (params: {
    page: number;
    downloads: boolean;
    layout: string;
    limit?: number;
    sorting?: { id: string; desc: boolean }[];
    filters?: Record<string, string>;
  }) => ["history", params] as const,
  indexerSearch: (params: { query?: string; indexer?: string; language?: string }) =>
    ["indexer-search", params] as const,
  information: (params: { section: string }) => ["information", params] as const,
  logs: (params: { level: string; period: string; search: string; thread: string }) =>
    ["logs", params] as const,
  managedEpisodes: (params: { subtitles: boolean; filter: string }) =>
    ["managed-episodes", params] as const,
  prowlarrIndexers: (params: { url: unknown }) => ["prowlarr-indexers", params] as const,
  recommended: (params: { source: string; page: number }) => ["recommended", params] as const,
  // Omitting selection intentionally matches every cached selection for this show.
  releaseResults: (params: { slug: string; selection?: string }) =>
    ["release-results", params] as const,
  renamePreview: (params: { slug: string }) => ["rename-preview", params] as const,
  reportedLogs: (params: { level: string }) => ["reported-logs", params] as const,
  schedule: (params: { categories: string[]; paused: boolean; sort?: string }) =>
    ["schedule", params] as const,
  serverPaths: (params: { path: string; includeFiles: boolean }) =>
    ["server-paths", params] as const,
  show: (params: { slug: string }) => ["show", params] as const,
  showHistory: (params: { slug: string; season: number; episode?: number }) =>
    ["show-history", params] as const,
  subtitleSearch: (params: { slug: string; episodeSlug: string }) =>
    ["subtitle-search", params] as const,
};
