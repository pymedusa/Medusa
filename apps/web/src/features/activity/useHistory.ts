import { queryKeys } from "../../lib/query-keys";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, webRequest } from "../../lib/api";
import { refreshConfiguration } from "../../lib/refresh-configuration";
import { jsonBody, record, rows } from "./data";
import type { Row } from "./data";
export function useHistory(downloads: boolean) {
  const client = useQueryClient();
  const [page, setPage] = useState(1);
  const [confirm, setConfirm] = useState("");
  const [selectedLayout, setLayout] = useState<string | null>(null);
  const settings = useQuery({
    queryKey: ["layout-settings"],
    queryFn: () => api<Row>("config/layout"),
  });
  const layout = downloads
    ? "detailed"
    : (selectedLayout ?? String(settings.data?.history ?? "detailed"));
  const configuredLimit = Number(settings.data?.historyLimit ?? 100);
  const limit = Number.isFinite(configuredLimit)
    ? Math.max(1, Math.min(1000, Math.trunc(configuredLimit)))
    : 100;
  const saveLayout = useMutation({
    mutationFn: (value: string) =>
      api("config/main", { ...jsonBody({ layout: { history: value } }), method: "PATCH" }),
    onSuccess: (_result, history) => refreshConfiguration(client, { layout: { history } }),
  });
  const title = downloads ? "Downloads" : "History";
  const query = useQuery({
    queryKey: queryKeys.history({ page, downloads, layout, limit }),
    queryFn: () =>
      api<unknown>(
        `history?page=${page}&limit=${limit}${layout === "compact" ? "&compact=true" : ""}${downloads ? `&filter=${encodeURIComponent(JSON.stringify({ columnFilters: { statusName: 2 } }))}` : ""}`,
      ),
    refetchInterval: downloads ? 15000 : false,
  });
  const mutation = useMutation({
    mutationFn: (action: string) => webRequest(`history/${action}History`, { method: "POST" }),
    onSuccess: () => {
      setConfirm("");
      void client.invalidateQueries({ queryKey: ["history"] });
    },
  });
  const data =
    layout === "compact"
      ? rows(query.data).map((group) => ({ ...record(rows(group.rows)[0]), ...group }))
      : rows(query.data);
  return {
    page,
    limit,
    setPage,
    confirm,
    setConfirm,
    layout,
    setLayout,
    saveLayout,
    title,
    query,
    mutation,
    data,
  };
}
