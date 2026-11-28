import { api, ApiError } from "../../lib/api";
export interface SearchResult {
  identifier: string;
  release: string;
  provider: { id: string; name: string; imageName?: string };
  quality: number;
  size: number;
  seeders: number;
  leechers?: number;
  pubdate?: string;
  dateAdded?: string;
  time?: string;
  releaseGroup?: string;
}
export async function getSearchResults(
  slug: string,
  season: number,
  episode?: number,
): Promise<SearchResult[]> {
  const providers = await api<{ id: string; name: string; enabled?: boolean }[]>("providers");
  const batches = await Promise.all(
    providers
      .filter((provider) => provider.enabled !== false)
      .map(async (provider) => {
        const results: SearchResult[] = [];
        for (let page = 1; ; page += 1) {
          const params = new URLSearchParams({
            showslug: slug,
            season: String(season),
            limit: "1000",
            page: String(page),
          });
          if (episode !== undefined) params.set("episode", String(episode));
          try {
            const rows = await api<SearchResult[]>(`providers/${provider.id}/results?${params}`);
            results.push(...rows);
            if (rows.length < 1000) break;
          } catch (error) {
            if (error instanceof ApiError && error.status === 404) break;
            throw error;
          }
        }
        return results;
      }),
  );
  return batches.flat();
}
