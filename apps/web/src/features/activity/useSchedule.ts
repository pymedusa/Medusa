import { queryKeys } from "../../lib/query-keys";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, webRoot } from "../../lib/api";
import { refreshConfiguration } from "../../lib/refresh-configuration";
import { jsonBody, record, rows } from "./data";
import type { Row } from "./data";
export const scheduleCategories = ["missed", "today", "soon", "later"];
export function useSchedule() {
  const client = useQueryClient();
  const [categories, updateCategories] = useState(() =>
    scheduleCategories.filter((category) => {
      const cookie = document.cookie
        .split("; ")
        .find((value) => value.startsWith(`schedule-${category}=`))
        ?.split("=")
        .slice(1)
        .join("=");
      return cookie === undefined
        ? ["today", "soon"].includes(category)
        : decodeURIComponent(cookie) === "true";
    }),
  );
  function setCategories(updater: (current: string[]) => string[]) {
    const next = updater(categories);
    for (const category of scheduleCategories)
      document.cookie = `schedule-${category}=${next.includes(category)}; path=${webRoot || "/"}; max-age=31536000; SameSite=Lax`;
    updateCategories(next);
  }

  const [selectedSort, setSort] = useState<string | null>(null);
  const [selectedLayout, setLayout] = useState<string | null>(null);
  const [selectedPaused, setPaused] = useState<boolean | null>(null);
  const config = useQuery({
    queryKey: ["layout-settings"],
    queryFn: () => api<Row>("config/layout"),
  });
  const layout = selectedLayout ?? String(config.data?.schedule ?? "poster");
  const paused = selectedPaused ?? Boolean(record(config.data?.comingEps).displayPaused);
  const sort = selectedSort ?? String(record(config.data?.comingEps).sort ?? "date");
  const queryString = new URLSearchParams({ sort: layout === "calendar" ? "date" : sort });
  categories.forEach((category) => queryString.append("category[]", category));
  if (paused) queryString.set("paused", "1");
  const query = useQuery({
    queryKey: queryKeys.schedule({
      categories,
      paused,
      sort: layout === "calendar" ? "date" : sort,
    }),
    queryFn: () => api<Row>(`schedule?${queryString}`),
    enabled: categories.length > 0,
  });
  const data = categories.length ? Object.values(query.data ?? {}).flatMap(rows) : [];
  const save = useMutation({
    mutationFn: (value: Row) =>
      api("config/main", { ...jsonBody({ layout: value }), method: "PATCH" }),
    onSuccess: (_result, layout) => refreshConfiguration(client, { layout }),
  });
  function changeLayout(value: string) {
    setLayout(value);
    save.mutate({ schedule: value });
  }
  function changePaused(value: boolean) {
    setPaused(value);
    save.mutate({ comingEps: { displayPaused: value } });
  }
  function changeSort(value: string) {
    setSort(value);
    save.mutate({ comingEps: { sort: value } });
  }
  return {
    sort,
    changeSort,
    categories,
    setCategories,
    layout,
    paused,
    query,
    data,
    save,
    changeLayout,
    changePaused,
  };
}
