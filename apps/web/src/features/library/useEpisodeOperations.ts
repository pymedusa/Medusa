import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { queryKeys } from "../../lib/query-keys";
import { json } from "./library-data";
export type EpisodeOperation =
  | {
      action: "patch";
      episodes: string[];
      patch: { status?: number; quality?: number; watched?: boolean };
    }
  | { action: "search" | "failed" | "delete"; episodes: string[] };
export function useEpisodeOperations(slug: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (operation: EpisodeOperation) => {
      if (operation.action === "search" || operation.action === "failed")
        return api(
          `search/${operation.action === "failed" ? "failed" : "backlog"}`,
          json("PUT", { showSlug: slug, episodes: operation.episodes }),
        );
      if (operation.action === "delete")
        return Promise.all(
          operation.episodes.map((episode) =>
            api(`series/${slug}/episodes/${episode}`, { method: "DELETE" }),
          ),
        );
      if (operation.action !== "patch") return;
      const patch = operation.patch;
      const result = await api<Record<string, { status?: number }> | undefined>(
        `series/${slug}/episodes`,
        json("PATCH", Object.fromEntries(operation.episodes.map((episode) => [episode, patch]))),
      );
      const failures = Object.entries(result ?? {})
        .filter(([, value]) => value.status && value.status >= 400)
        .map(([episode]) => episode);
      if (failures.length) throw new Error(`Could not update: ${failures.join(", ")}`);
      return result;
    },
    onSuccess: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: queryKeys.episodes({ slug }) }),
        client.invalidateQueries({ queryKey: queryKeys.show({ slug }) }),
        client.invalidateQueries({ queryKey: ["shows"] }),
        client.invalidateQueries({ queryKey: ["stats"] }),
        client.invalidateQueries({ queryKey: ["show-statistics"] }),
      ]),
  });
}
