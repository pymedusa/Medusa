import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { addShowDefaults, statusValues, type AddShowSettings } from "./add-show-defaults";
import type { ExistingShowOptions } from "./ExistingImportOptions";
import { indexerNames, json, type ExistingDirectory } from "./library-data";

export function useExistingImport(
  onChoose: (directory: ExistingDirectory) => void,
  onQueue?: (directories: ExistingDirectory[], options?: ExistingShowOptions) => void,
) {
  const client = useQueryClient();
  const [rootSelection, setRootSelection] = useState<number[] | null>(null);
  const [excluded, setExcluded] = useState<string[]>([]);
  const [queued, setQueued] = useState<string[]>([]);
  const [prompt, setPrompt] = useState(false);
  const [customize, setCustomize] = useState(false);
  const [draft, setDraft] = useState<Partial<ExistingShowOptions>>({});
  const roots = useQuery({
    queryKey: ["root-dirs"],
    queryFn: () => api<AddShowSettings>("config/main"),
  });
  const paths = roots.data?.rootDirs?.slice(1).map(String) ?? [];
  const selectedRoots = rootSelection ?? paths.map((_, index) => index);
  const directories = useQuery({
    queryKey: ["existing-series", { rootDirs: rootSelection }],
    queryFn: () =>
      api<ExistingDirectory[]>(
        `internal/existingSeries${rootSelection ? `?${new URLSearchParams({ rootDirs: rootSelection.join(",") })}` : ""}`,
      ),
    enabled: rootSelection === null || rootSelection.length > 0,
  });
  const options = { ...addShowDefaults(roots.data), ...draft };
  const folders = directories.data ?? [];
  const selected = folders.filter(
    (directory) =>
      !directory.alreadyAdded &&
      !queued.includes(directory.path) &&
      !excluded.includes(directory.path),
  );
  const batch = useMutation({
    mutationFn: async () => {
      const manual: ExistingDirectory[] = [];
      // Keep additions ordered and stop at the first rejected queue request.
      for (const directory of selected) {
        const metadata = directory.metadata;
        if (prompt || !metadata.seriesId || !metadata.indexer || !indexerNames[metadata.indexer]) {
          manual.push(directory);
          continue;
        }
        // oxlint-disable-next-line react-doctor/async-await-in-loop
        await api(
          "series",
          json("POST", {
            id: { [indexerNames[metadata.indexer]!]: metadata.seriesId },
            options: {
              showDir: directory.path,
              ...(customize
                ? {
                    language: options.language,
                    status: statusValues[options.status],
                    statusAfter: statusValues[options.statusAfter],
                    showLists: options.showLists
                      .split("\n")
                      .map((value) => value.trim())
                      .filter(Boolean),
                    anime: options.anime,
                    scene: options.scene,
                    seasonFolders: options.seasonFolders,
                    subtitles: options.subtitles,
                    quality: { allowed: options.allowed, preferred: options.preferred },
                  }
                : {}),
            },
          }),
        );
        setQueued((values) => [...values, directory.path]);
      }
      if (manual.length) {
        if (onQueue) onQueue(manual, customize ? options : undefined);
        else onChoose(manual[0]!);
      }
    },
    onSuccess: () => client.invalidateQueries({ queryKey: ["shows"] }),
  });
  return {
    rootSelection,
    setRootSelection,
    excluded,
    setExcluded,
    queued,
    prompt,
    setPrompt,
    customize,
    setCustomize,
    draft,
    setDraft,
    roots,
    paths,
    selectedRoots,
    directories,
    options,
    folders,
    selected,
    batch,
  };
}
