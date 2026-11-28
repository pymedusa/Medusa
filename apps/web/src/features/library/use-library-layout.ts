import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { api } from "../../lib/api";
import { refreshConfiguration } from "../../lib/refresh-configuration";
import { json, indexerNames, type ShowStats } from "./library-data";

interface LayoutPreferences {
  home: string;
  posterSortdir: number;
  posterSortby: string;
  selectedRootIndex: number;
  splitHomeInTabs?: boolean;
  sortArticle?: boolean;
  show?: { showListOrder?: string[] };
}
const emptyGroups: string[] = [];
export function useLibraryLayout() {
  const client = useQueryClient();
  const settings = useQuery({
    queryKey: ["library-layout"],
    queryFn: () => api<LayoutPreferences>("config/layout"),
  });
  const roots = useQuery({
    queryKey: ["root-dirs"],
    queryFn: () => api<{ rootDirs: (string | number)[] }>("config/main"),
  });
  const statistics = useQuery({
    queryKey: ["show-statistics"],
    queryFn: () => api<{ stats: ShowStats[] }>("stats/show"),
    refetchInterval: 30000,
  });
  const stats = useMemo(
    () =>
      Object.fromEntries(
        (statistics.data?.stats ?? []).map((item) => [
          `${indexerNames[item.indexerId]}${item.seriesId}`,
          item,
        ]),
      ),
    [statistics.data],
  );
  const rootDirs = useMemo(() => roots.data?.rootDirs.slice(1).map(String) ?? [], [roots.data]);
  const [overrides, setOverrides] = useState<Partial<LayoutPreferences>>({});
  const [posterSize, setSize] = useState(() => {
    const stored = Number(localStorage.getItem("posterSize") ?? "188");
    return Number.isFinite(stored) ? Math.max(75, Math.min(250, stored)) : 188;
  });
  const save = useMutation({
    mutationFn: (layout: Partial<LayoutPreferences>) =>
      api("config/main", json("PATCH", { layout })),
    onSuccess: (_result, layout) => refreshConfiguration(client, { layout }),
  });
  function update(values: Partial<LayoutPreferences>) {
    setOverrides((current) => ({ ...current, ...values }));
    save.mutate(values);
  }
  return {
    stats,
    layout: overrides.home ?? settings.data?.home ?? "poster",
    direction:
      (overrides.posterSortdir ?? settings.data?.posterSortdir ?? 1) === 1
        ? "ascending"
        : "descending",
    sort: overrides.posterSortby ?? settings.data?.posterSortby ?? "name",
    selectedRoot: overrides.selectedRootIndex ?? settings.data?.selectedRootIndex ?? -1,
    rootDirs,
    groups: overrides.show?.showListOrder ?? settings.data?.show?.showListOrder ?? emptyGroups,
    splitInTabs: settings.data?.splitHomeInTabs ?? false,
    sortArticle: settings.data?.sortArticle ?? false,
    posterSize,
    error: save.error,
    setLayout: (home: string) => update({ home }),
    setDirection: (value: string) => update({ posterSortdir: value === "ascending" ? 1 : 0 }),
    setSort: (posterSortby: string) => update({ posterSortby }),
    setGroups: (showListOrder: string[]) =>
      update({ show: { ...settings.data?.show, showListOrder } }),
    setRoot: (selectedRootIndex: number) => update({ selectedRootIndex }),
    setPosterSize: (size: number) => {
      setSize(size);
      localStorage.setItem("posterSize", String(size));
    },
  };
}
